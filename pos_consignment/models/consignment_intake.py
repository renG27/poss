from odoo import api, fields, models, _
from odoo.exceptions import UserError

class ConsignmentIntake(models.Model):
    _name = 'consignment.intake'
    _description = 'Master Penerimaan Barang'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string='No. Dokumen', required=True, copy=False, readonly=True, default=lambda self: _('New'))
    intake_type = fields.Selection([
        ('internal', 'Belanja Toko (Internal)'),
        ('consignment', 'Titipan (Konsinyasi)')
    ], string='Tipe Penerimaan', default='consignment', required=True)
    
    partner_id = fields.Many2one('res.partner', string='Vendor / Penitip', required=True)
    date_intake = fields.Date(string='Tanggal Masuk', default=fields.Date.today())
    line_ids = fields.One2many('consignment.intake.line', 'intake_id', string='Daftar Barang')
    picking_id = fields.Many2one('stock.picking', string='Dokumen Gudang', readonly=True)
    
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Diterima & Master Dibuat'),
        ('cancel', 'Dibatalkan')
    ], string='Status', default='draft', tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('consignment.intake.seq') or _('New')
        return super().create(vals_list)

    def action_confirm_all(self):
        """ Tombol Sakti: Buat Master Produk, Varian, dan 1 DO Masuk untuk Semua Baris """
        for record in self:
            if not record.line_ids:
                raise UserError("Tambahkan barang dulu Mas!")

            # 1. Siapkan Dokumen Gudang (1 DO untuk semua barang di list ini)
            picking_type = self.env['stock.picking.type'].search([('code', '=', 'incoming')], limit=1)
            dest_location = self.env['stock.location'].search([('usage', '=', 'internal')], limit=1)
            supplier_location = self.env.ref('stock.stock_location_suppliers')
            
            picking = self.env['stock.picking'].create({
                'partner_id': record.partner_id.id,
                'picking_type_id': picking_type.id,
                'location_id': supplier_location.id,
                'location_dest_id': dest_location.id,
                'origin': record.name,
            })

            for line in record.line_ids:
                # 2. Buat SKU Unik
                seq = self.env['ir.sequence'].next_by_code('consignment.product.seq') or '000'
                sku = f"{'INT' if record.intake_type == 'internal' else 'KNS'}-{seq}"

                # 3. Buat Master Product Template
                tmpl_vals = {
                    'name': line.product_name,
                    'default_code': sku,
                    'detailed_type': 'product',
                    'available_in_pos': True, # Otomatis checklist POS
                    'categ_id': line.categ_id.id,
                    'pos_categ_ids': [(6, 0, line.pos_categ_ids.ids)],
                    'list_price': line.selling_price,
                    'standard_price': line.cost_price,
                    'image_1920': line.image,
                    'is_consignment': True if record.intake_type == 'consignment' else False,
                    
                    # --- TAMBAHAN UNTUK PAYOUT & SINKRONISASI HARGA ---
                    'consignor_id': record.partner_id.id if record.intake_type == 'consignment' else False,
                    'intake_line_id': line.id,
                }
                tmpl = self.env['product.template'].create(tmpl_vals)
                line.product_tmpl_id = tmpl.id

                # 4. Buat Varian (Warna/Ukuran)
                for attr in line.attribute_line_ids:
                    self.env['product.template.attribute.line'].create({
                        'product_tmpl_id': tmpl.id,
                        'attribute_id': attr.attribute_id.id,
                        'value_ids': [(6, 0, attr.value_ids.ids)]
                    })

                # 5. Tambahkan ke Baris DO Masuk
                self.env['stock.move'].create({
                    'name': line.product_name,
                    'product_id': tmpl.product_variant_id.id, # Ambil varian pertama sebagai sampel
                    'product_uom_qty': line.qty,
                    'product_uom': tmpl.uom_id.id,
                    'picking_id': picking.id,
                    'location_id': supplier_location.id,
                    'location_dest_id': dest_location.id,
                })

            record.picking_id = picking.id
            record.state = 'done'

    # --- TAMBAHAN: FUNGSI UNTUK BUKA SMART BUTTON GUDANG ---
    def action_view_picking(self):
        self.ensure_one()
        return {
            'name': 'Penerimaan Stok Gudang',
            'type': 'ir.actions.act_window',
            'res_model': 'stock.picking',
            'res_id': self.picking_id.id,
            'view_mode': 'form',
        }

class ConsignmentIntakeLine(models.Model):
    _name = 'consignment.intake.line'
    _description = 'Baris Penerimaan Barang'

    intake_id = fields.Many2one('consignment.intake')
    product_name = fields.Char(string='Nama Barang', required=True)
    image = fields.Image(string='Foto')
    categ_id = fields.Many2one('product.category', string='Kategori', required=True)
    pos_categ_ids = fields.Many2many('pos.category', string='Kategori POS')
    qty = fields.Float(string='Jumlah Datang', default=1.0)
    cost_price = fields.Float(string='Harga Modal')
    selling_price = fields.Float(string='Harga Jual')
    
    attribute_line_ids = fields.One2many('consignment.intake.line.attribute', 'line_id', string='Varian')
    product_tmpl_id = fields.Many2one('product.template', string='Master Dibuat', readonly=True)

class ConsignmentIntakeLineAttribute(models.Model):
    _name = 'consignment.intake.line.attribute'
    _description = 'Atribut Varian Baris'

    line_id = fields.Many2one('consignment.intake.line')
    attribute_id = fields.Many2one('product.attribute', string='Atribut (Cth: Ukuran)', required=True)
    value_ids = fields.Many2many('product.attribute.value', string='Nilai (Cth: S, M, L)', domain="[('attribute_id', '=', attribute_id)]")