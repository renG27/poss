from odoo import api, fields, models
from datetime import datetime

class ConsignmentDashboardAPI(models.AbstractModel):
    _name = 'consignment.dashboard.api'
    _description = 'API Khusus untuk Dashboard Konsinyasi & Logistik'

    @api.model
    def get_dashboard_data(self, date_from=False, date_to=False):
        """ Menarik semua data Omzet (Toko + Konsinyasi) dan Logistik berdasarkan rentang waktu """
        
        # 1. Siapkan domain filter waktu
        domain_pos = [('state', 'in', ['paid', 'done', 'invoiced'])]
        domain_sale = [('state', 'in', ['sale', 'done'])]
        
        if date_from and date_to:
            time_filter = [('date_order', '>=', date_from), ('date_order', '<=', date_to)]
            domain_pos += time_filter
            domain_sale += time_filter

        # 2. Tarik Data Transaksi
        pos_orders = self.env['pos.order'].search(domain_pos)
        sale_orders = self.env['sale.order'].search(domain_sale)

        # 3. Hitung Omzet (Pemisahan Reguler vs Konsinyasi)
        total_omzet_pos = sum(pos_orders.mapped('amount_total'))
        total_omzet_web = 0
        total_omzet_live = 0 # Asumsi Live menggunakan Sale Order dengan tag/sumber tertentu
        omzet_konsinyasi = 0
        
        # Analisis per baris order untuk mencari barang konsinyasi di POS
        for order in pos_orders:
            for line in order.lines:
                if line.product_id.is_consignment:
                    omzet_konsinyasi += line.price_subtotal_incl

        # Analisis per baris order untuk mencari barang konsinyasi di Web/Live
        for order in sale_orders:
            total_omzet_web += order.amount_total
            for line in order.order_line:
                if line.product_id.is_consignment:
                    omzet_konsinyasi += line.price_total

        # 4. Tarik Data Logistik (Delivery Order yang belum dikirim)
        pickings_pending = self.env['stock.picking'].search([
            ('picking_type_code', '=', 'outgoing'),
            ('state', 'in', ['confirmed', 'assigned'])
        ])
        
        pending_shipping_list = []
        for pick in pickings_pending:
            pending_shipping_list.append({
                'id': pick.id,
                'name': pick.name,
                'customer': pick.partner_id.name or 'Pelanggan',
                'origin': pick.origin or '-',
            })

        # Tarik Data Logistik Sukses (Done) untuk Timeline Bawah
        domain_done = [('picking_type_code', '=', 'outgoing'), ('state', '=', 'done')]
        if date_from and date_to:
            # Gunakan date_done agar sesuai dengan timeline kapan dikirimnya
            domain_done += [('date_done', '>=', date_from), ('date_done', '<=', date_to)]
            
        pickings_done = self.env['stock.picking'].search(domain_done, order='date_done desc', limit=50)
        
        completed_shipping_list = []
        for pick in pickings_done:
            completed_shipping_list.append({
                'id': pick.id,
                'name': pick.name,
                'customer': pick.partner_id.name or 'Pelanggan',
                'origin': pick.origin or '-',
                'tracking_ref': pick.carrier_tracking_ref or 'Tanpa Resi',
                'date_done': pick.date_done.strftime('%d %b %Y %H:%M') if pick.date_done else '-',
            })

        # 5. LOGIKA BARU: Tarik Data Payout (Hutang Penitip) langsung dari POS
        # Cari POS Lines yang terjual, merupakan barang konsinyasi, dan belum di-payout
        pos_lines = self.env['pos.order.line'].search([
            ('product_id.is_consignment', '=', True),
            ('is_payout_paid', '=', False),
            ('order_id.state', 'in', ['paid', 'done', 'invoiced'])
        ])
        
        pending_payout = 0
        payout_alerts_dict = {}
        
        for line in pos_lines:
            consignor = line.product_id.consignor_id
            if consignor:
                p_name = consignor.name
                # Hak penitip = Harga modal dikali jumlah laku
                amount = line.product_id.standard_price * line.qty
                pending_payout += amount
                
                if p_name not in payout_alerts_dict:
                    payout_alerts_dict[p_name] = {'name': p_name, 'amount': 0, 'items': 0}
                payout_alerts_dict[p_name]['amount'] += amount
                payout_alerts_dict[p_name]['items'] += line.qty
        
        payout_alerts_list = list(payout_alerts_dict.values())

        return {
            'omzet_total': total_omzet_pos + total_omzet_web + total_omzet_live,
            'omzet_konsinyasi': omzet_konsinyasi,
            'omzet_toko_sendiri': (total_omzet_pos + total_omzet_web) - omzet_konsinyasi,
            'channel_pos': total_omzet_pos,
            'channel_web': total_omzet_web,
            'channel_live': total_omzet_live,
            'pending_payout': pending_payout,
            'payout_alerts': payout_alerts_list, 
            'pending_shipping_count': len(pickings_pending),
            'pending_shipping_list': pending_shipping_list,
            'completed_shipping_list': completed_shipping_list,
        }
    
    @api.model
    def process_fast_delivery(self, picking_id, tracking_ref):
        """ Sihir Auto-DO: Validasi Super Agresif (Bypass Odoo 18 Strict Rules) """
        picking = self.env['stock.picking'].browse(picking_id)
        if not picking.exists() or picking.state not in ['confirmed', 'assigned']:
            return {'success': False, 'message': f'Dokumen tidak valid atau sudah dikirim. Status saat ini: {picking.state}'}

        try:
            # 1. Pastikan barang sudah di-reserve (Check Availability)
            picking.action_assign()
            
            # 2. Isi nomor resi
            picking.carrier_tracking_ref = tracking_ref

            # 3. Paksa isi kuantitas di level Move (Baris Produk)
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
                if hasattr(move, 'picked'):
                    move.picked = True

            # 4. Paksa isi kuantitas di level Move Line (Detail Stok Aktual)
            for line in picking.move_line_ids:
                if hasattr(line, 'quantity_product_uom'):
                    line.quantity = line.quantity_product_uom
                elif hasattr(line, 'qty_done'):
                    line.qty_done = line.product_uom_qty

            # 5. Panggil Validasi dengan Context "Tutup Mata"
            ctx = dict(self.env.context)
            ctx.update({
                'skip_sms': True,
                'skip_backorder': True,
                'picking_ids_not_to_backorder': picking.ids,
            })
            action_result = picking.with_context(ctx).button_validate()
            
            # 6. BYPASS WIZARD: Jika Odoo masih ngeyel lempar pop-up Immediate Transfer
            if isinstance(action_result, dict) and action_result.get('res_model') == 'stock.immediate.transfer':
                wizard_context = action_result.get('context', {})
                wizard = self.env['stock.immediate.transfer'].with_context(wizard_context).create({})
                wizard.process()

            # Pastikan sekali lagi kalau masih assigned
            if picking.state != 'done':
                picking.button_validate()

            return {'success': True, 'message': f'Sukses! Resi {tracking_ref} tersimpan. Status akhir: {picking.state}'}
            
        except Exception as e:
            return {'success': False, 'message': f'Gagal memproses: {str(e)}'}