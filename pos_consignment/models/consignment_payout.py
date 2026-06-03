from odoo import api, fields, models, _

# 1. INHERIT POS LINE: Kita titipkan penanda agar tidak terjadi dobel bayar ke penitip
class PosOrderLine(models.Model):
    _inherit = 'pos.order.line'
    
    is_payout_paid = fields.Boolean(string='Sudah Dibayar ke Penitip', default=False)
    payout_id = fields.Many2one('consignment.payout', string='Dokumen Payout')

# 2. MODEL UTAMA PAYOUT
class ConsignmentPayout(models.Model):
    _name = 'consignment.payout'
    _description = 'Consignment Payout'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    
    name = fields.Char(string='No. Payout', readonly=True, default=lambda self: _('New'))
    partner_id = fields.Many2one('res.partner', string='Penitip', required=True, tracking=True)
    date_payout = fields.Date(string='Tanggal', default=fields.Date.context_today, tracking=True)
    
    line_ids = fields.One2many('consignment.payout.line', 'payout_id', string='Detail Penjualan')
    total_amount = fields.Float(string='Total Bayar', compute='_compute_total', store=True, tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('paid', 'Lunas Dibayar')], default='draft', tracking=True)

    @api.depends('line_ids.price_subtotal')
    def _compute_total(self):
        for record in self:
            record.total_amount = sum(record.line_ids.mapped('price_subtotal'))

    def action_get_sold_items(self):
        """ Tarik otomatis semua barang penitip ini yang laku di POS tapi belum di-payout """
        self.ensure_one()
        
        # Bersihkan tabel detail terlebih dahulu (mencegah data dobel kalau diklik berkali-kali)
        self.line_ids = [(5, 0, 0)]
        
        # Cari riwayat kasir (POS)
        pos_lines = self.env['pos.order.line'].search([
            ('product_id.is_consignment', '=', True),               # Pastikan itu barang konsinyasi
            ('product_id.consignor_id', '=', self.partner_id.id),   # Milik penitip yang dipilih
            ('is_payout_paid', '=', False),                         # Belum pernah di-payout
            ('order_id.state', 'in', ['paid', 'done', 'invoiced'])  # Transaksi POS-nya sudah sah dibayar customer
        ])
        
        lines = []
        for line in pos_lines:
            lines.append((0, 0, {
                'pos_line_id': line.id,
                'product_id': line.product_id.id,
                'qty': line.qty,
                # Nominal Hak Penitip = Harga Modal (Standard Price) x Jumlah Terjual
                'amount': line.product_id.standard_price * line.qty,
            }))
            
        self.line_ids = lines

    def action_confirm_payout(self):
        """ Eksekusi Pembayaran: Kunci dokumen dan tandai POS Line sudah dibayar """
        for record in self:
            if not record.line_ids:
                return
                
            # Tandai riwayat kasir bahwa barang ini sudah cair ke penitip
            for line in record.line_ids:
                if line.pos_line_id:
                    line.pos_line_id.is_payout_paid = True
                    line.pos_line_id.payout_id = record.id
            
            # Buat nomor urut dokumen otomatis
            if record.name == _('New'):
                record.name = self.env['ir.sequence'].next_by_code('consignment.payout.seq') or _('New')
                
            record.state = 'paid'

# 3. MODEL DETAIL PAYOUT
class ConsignmentPayoutLine(models.Model):
    _name = 'consignment.payout.line'
    _description = 'Detail Baris Payout'
    
    payout_id = fields.Many2one('consignment.payout')
    pos_line_id = fields.Many2one('pos.order.line', string='Referensi Penjualan POS')
    product_id = fields.Many2one('product.product', string='Nama Barang Terjual')
    qty = fields.Float(string='Jumlah Laku')
    amount = fields.Float(string='Nominal Hak Penitip')
    price_subtotal = fields.Float(string='Subtotal', compute='_compute_subtotal', store=True)

    @api.depends('amount')
    def _compute_subtotal(self):
        for record in self:
            record.price_subtotal = record.amount