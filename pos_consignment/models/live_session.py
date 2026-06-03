from odoo import api, fields, models, _
from odoo.exceptions import UserError

class LiveSession(models.Model):
    _name = 'live.session'
    _description = 'Live Sales Session'
    _inherit = ['mail.thread']

    name = fields.Char(string='Nama Sesi', required=True, tracking=True)
    start_date = fields.Datetime(string='Waktu Mulai', default=fields.Datetime.now)
    location_id = fields.Many2one(
        'stock.location', 
        string='Lokasi Virtual Live', 
        required=True, 
        domain=[('usage', '=', 'transit')]
    )
    
    line_ids = fields.One2many('live.session.line', 'session_id', string='Daftar Barang')
    
    # TAMBAHAN BARU: Relasi ke Pesanan yang Terjual
    order_ids = fields.One2many('live.session.order', 'session_id', string='Pesanan Terjual')
    
    state = fields.Selection([
        ('draft', 'Persiapan'), 
        ('live', 'On Live'), 
        ('done', 'Selesai')
    ], default='draft', tracking=True)

    def action_start_live(self):
        """ Memindahkan barang dari Gudang Utama ke Gudang Live (Virtual) """
        for record in self:
            if not record.line_ids:
                raise UserError("Pilih minimal satu barang untuk dibawa Live!")

            picking_type = self.env['stock.picking.type'].search([
                ('code', '=', 'internal'),
                ('company_id', 'in', [self.env.company.id, False])
            ], limit=1)
            
            if not picking_type:
                raise UserError("Tipe Operasi 'Internal Transfer' tidak ditemukan. Pastikan modul Inventory Anda sudah memiliki setingan Gudang yang benar!")

            source_loc = picking_type.default_location_src_id
            if not source_loc:
                source_loc = self.env['stock.location'].search([
                    ('usage', '=', 'internal'),
                    ('company_id', 'in', [self.env.company.id, False])
                ], limit=1)

            if not source_loc:
                raise UserError("Lokasi Sumber (Gudang Utama) tidak ditemukan di database.")

            picking = self.env['stock.picking'].create({
                'picking_type_id': picking_type.id,
                'location_id': source_loc.id,
                'location_dest_id': record.location_id.id,
                'origin': record.name,
            })

            for line in record.line_ids:
                if line.qty <= 0:
                    continue
                    
                self.env['stock.move'].create({
                    'name': f'Lock for Live: {line.product_id.name}',
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.qty,
                    'product_uom': line.product_id.uom_id.id,
                    'picking_id': picking.id,
                    'location_id': source_loc.id,
                    'location_dest_id': record.location_id.id,
                })

            picking.action_confirm()
            picking.action_assign()
            
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
                if hasattr(move, 'picked'):
                    move.picked = True
                    
            for line in picking.move_line_ids:
                if hasattr(line, 'quantity_product_uom'):
                    line.quantity = line.quantity_product_uom
                elif hasattr(line, 'qty_done'):
                    line.qty_done = line.product_uom_qty

            ctx = dict(self.env.context)
            ctx.update({'skip_sms': True, 'skip_backorder': True})
            action_result = picking.with_context(ctx).button_validate()
            
            if isinstance(action_result, dict) and action_result.get('res_model') == 'stock.immediate.transfer':
                wizard = self.env['stock.immediate.transfer'].with_context(action_result.get('context', {})).create({})
                wizard.process()
                
            if picking.state != 'done':
                picking.button_validate()

            record.state = 'live'

    def action_end_live(self):
        """ Mengakhiri sesi live """
        for record in self:
            record.state = 'done'


class LiveSessionLine(models.Model):
    _name = 'live.session.line'
    _description = 'Live Session Detail'
    
    session_id = fields.Many2one('live.session')
    product_id = fields.Many2one(
        'product.product', 
        string='Barang', 
        domain=[('type', '=', 'consu'), ('is_storable', '=', True)]
    )
    qty = fields.Float(string='Jumlah Dibawa', default=1.0)
    
    available_qty = fields.Float(
        related='product_id.qty_available', 
        string='Stok di Gudang', 
        readonly=True
    )

    # --- TAMBAHKAN FUNGSI INI DI SINI ---
    def action_create_order_from_line(self):
        """ Buka form pesanan dengan barang yang otomatis terpilih dari baris ini """
        self.ensure_one()
        return {
            'name': f'Jual: {self.product_id.name}',
            'type': 'ir.actions.act_window',
            'res_model': 'live.session.order',
            'view_mode': 'form',
            'target': 'current', # Bisa diganti 'new' kalau mau bentuknya Pop-up melayang
            'context': {
                'default_session_id': self.session_id.id,
                # Sihir Otomatisasi: Langsung isi baris pesanan dengan barang yang diklik!
                'default_order_line_ids': [(0, 0, {
                    'product_id': self.product_id.id,
                    'qty': 1.0,
                    'price_unit': self.product_id.list_price
                })]
            }
        }


# ==========================================
# MODEL BARU: MINI-POS UNTUK PESANAN LIVE
# ==========================================

class LiveSessionOrder(models.Model):
    _name = 'live.session.order'
    _description = 'Pesanan Penjualan Live'
    _order = 'id desc'

    name = fields.Char(string='No. Pesanan', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    session_id = fields.Many2one('live.session', string='Sesi Live', required=True, readonly=True)
    
    # Data Pelanggan Cepat
    partner_id = fields.Many2one('res.partner', string='Nama Pembeli', required=True)
    phone = fields.Char(related='partner_id.phone', readonly=False, string='No. WhatsApp/HP')
    street = fields.Char(related='partner_id.street', readonly=False, string='Alamat Pengiriman')
    
    order_line_ids = fields.One2many('live.session.order.line', 'order_id', string='Barang Dibeli')
    picking_id = fields.Many2one('stock.picking', string='DO Pengiriman', readonly=True)
    
    total_amount = fields.Float(string='Total Belanja', compute='_compute_total', store=True)
    state = fields.Selection([
        ('draft', 'Draft (Pilih Barang)'),
        ('done', 'Diproses & Dikirim')
    ], string='Status', default='draft')

    picking_id = fields.Many2one('stock.picking', string='DO Pengiriman', readonly=True)
    
    # TAMBAHAN BARU: Mengintip status langsung dari dokumen gudang
    delivery_status = fields.Selection(
        related='picking_id.state', 
        string='Status Kirim', 
        readonly=True,
        store=True # Kita simpan agar bisa difilter/search nantinya
    )
    
    @api.depends('order_line_ids.price_subtotal')
    def _compute_total(self):
        for record in self:
            record.total_amount = sum(record.order_line_ids.mapped('price_subtotal'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('live.session.order.seq') or _('New')
        return super().create(vals_list)

    def action_confirm_order(self):
        """ Buat Delivery Order (DO) dari Lokasi Live ke Alamat Customer """
        for record in self:
            if not record.order_line_ids:
                raise UserError("Pilih minimal satu barang yang dibeli!")

            # Cari lokasi pelanggan dan tipe operasi pengiriman (Outgoing)
            customer_loc = self.env.ref('stock.stock_location_customers')
            picking_type = self.env['stock.picking.type'].search([
                ('code', '=', 'outgoing'),
                ('company_id', 'in', [self.env.company.id, False])
            ], limit=1)

            # Buat Surat Jalan
            picking = self.env['stock.picking'].create({
                'partner_id': record.partner_id.id,
                'picking_type_id': picking_type.id,
                # PENTING: Ambil barangnya dari Gudang Sesi Live, bukan Gudang Utama!
                'location_id': record.session_id.location_id.id, 
                'location_dest_id': customer_loc.id,
                'origin': f"Live: {record.session_id.name} - {record.name}",
            })

            # Masukkan detail barang
            for line in record.order_line_ids:
                self.env['stock.move'].create({
                    'name': line.product_id.name,
                    'product_id': line.product_id.id,
                    'product_uom_qty': line.qty,
                    'product_uom': line.product_id.uom_id.id,
                    'picking_id': picking.id,
                    'location_id': record.session_id.location_id.id,
                    'location_dest_id': customer_loc.id,
                })

            # Otomatis Confirm DO-nya
            picking.action_confirm()
            
            record.picking_id = picking.id
            record.state = 'done'
    def action_view_delivery(self):
        self.ensure_one()
        return {
            'name': 'Detail Pengiriman',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': self.picking_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

class LiveSessionOrderLine(models.Model):
    _name = 'live.session.order.line'
    _description = 'Detail Pesanan Live'

    order_id = fields.Many2one('live.session.order')
    product_id = fields.Many2one('product.product', string='Barang', required=True)
    qty = fields.Float(string='Jumlah', default=1.0)
    price_unit = fields.Float(string='Harga Satuan', related='product_id.list_price', readonly=False)
    price_subtotal = fields.Float(string='Subtotal', compute='_compute_subtotal', store=True)

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for record in self:
            record.price_subtotal = record.qty * record.price_unit