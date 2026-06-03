/** @odoo-module **/
import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class ConsignmentDashboard extends Component {
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            omzetTotal: 0,
            omzetKonsinyasi: 0,
            omzetToko: 0,
            channelPos: 0,
            channelWeb: 0,
            channelLive: 0,
            pendingPayout: 0,
            pendingShippingList: [],
            completedShippingList: [],
            payoutAlerts: [],
            selectedWeek: 'all',
            selectedMonth: new Date().getMonth() + 1,
            selectedYear: new Date().getFullYear(),
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    async loadData() {
        const year = parseInt(this.state.selectedYear);
        const month = parseInt(this.state.selectedMonth);
        const week = this.state.selectedWeek;
        const lastDayOfMonth = new Date(year, month, 0).getDate();

        let startDay = 1;
        let endDay = lastDayOfMonth;

        // Logika pembagian filter minggu
        if (week !== 'all') {
            if (week === '1') { startDay = 1; endDay = 7; }
            else if (week === '2') { startDay = 8; endDay = 14; }
            else if (week === '3') { startDay = 15; endDay = 21; }
            else if (week === '4') { startDay = 22; endDay = 28; }
            else if (week === '5') { startDay = 29; endDay = lastDayOfMonth; }
            
            // Cegah error tanggal jebol jika bulan hanya 28 atau 30 hari
            if (endDay > lastDayOfMonth) endDay = lastDayOfMonth;
            if (startDay > lastDayOfMonth) startDay = lastDayOfMonth; 
        }

        const firstDay = `${year}-${String(month).padStart(2, '0')}-${String(startDay).padStart(2, '0')} 00:00:00`;
        const lastDay = `${year}-${String(month).padStart(2, '0')}-${String(endDay).padStart(2, '0')} 23:59:59`;

        const data = await this.orm.call(
            "consignment.dashboard.api",
            "get_dashboard_data",
            [],
            { date_from: firstDay, date_to: lastDay }
        );

        this.state.omzetTotal = data.omzet_total;
        this.state.omzetKonsinyasi = data.omzet_konsinyasi;
        this.state.omzetToko = data.omzet_toko_sendiri;
        this.state.channelPos = data.channel_pos;
        this.state.channelWeb = data.channel_web;
        this.state.channelLive = data.channel_live;
        this.state.pendingPayout = data.pending_payout;
        
        // PENTING: Memasukkan data ke tabel
        this.state.pendingShippingList = data.pending_shipping_list || [];
        this.state.completedShippingList = data.completed_shipping_list || [];
        this.state.payoutAlerts = data.payout_alerts || [];
    }

    async onFilterChange() {
        await this.loadData();
    }

    openPayout() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Buat Payout",
            res_model: "consignment.payout",
            views: [[false, "list"], [false, "form"]],
            target: "current",
        });
    }

    // FUNGSI BARU: Buka detail DO (Delivery Order)
    openDelivery(pickingId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Detail Pengiriman",
            res_model: "stock.picking",
            res_id: pickingId, // Menembak langsung ke ID dokumen yang diklik
            views: [[false, "form"]],
            target: "current",
        });
    }

    async validateShipping(pickingId) {
        const inputElement = document.getElementById(`resi_input_${pickingId}`);
        const resi = inputElement.value;

        if (!resi) {
            this.notification.add("Masukkan nomor resi terlebih dahulu!", { type: "danger" });
            return;
        }

        const result = await this.orm.call(
            "consignment.dashboard.api",
            "process_fast_delivery",
            [pickingId, resi]
        );

        if (result.success) {
            this.notification.add(result.message, { type: "success" });
            await this.loadData(); // Refresh list otomatis setelah resi masuk
        } else {
            this.notification.add(result.message, { type: "danger" });
        }
    }

    formatCurrency(value) {
        return "Rp " + (value || 0).toLocaleString('id-ID');
    }
}

ConsignmentDashboard.template = "pos_consignment.Dashboard";
registry.category("actions").add("pos_consignment_dashboard_action", ConsignmentDashboard);