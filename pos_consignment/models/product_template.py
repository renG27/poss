from odoo import api, fields, models

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_consignment = fields.Boolean(string='Barang Konsinyasi', default=False)
    consignor_id = fields.Many2one('res.partner', string='Penitip / Owner')
    
    # Kunci Relasi ke Baris Penerimaan Borongan
    intake_line_id = fields.Many2one('consignment.intake.line', string='Ref Baris Penerimaan', readonly=True)

    def write(self, vals):
        res = super().write(vals)
        for record in self:
            # Jika ada update harga/nama, pantulkan kembali ke tabel penerimaan!
            if record.intake_line_id:
                sync_vals = {}
                if 'list_price' in vals:
                    sync_vals['selling_price'] = vals['list_price']
                if 'standard_price' in vals:
                    sync_vals['cost_price'] = vals['standard_price']
                if 'name' in vals:
                    sync_vals['product_name'] = vals['name']
                
                if sync_vals:
                    record.intake_line_id.write(sync_vals)
        return res