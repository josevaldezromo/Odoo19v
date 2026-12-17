/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class GemSoldCatalogAction extends Component {
    static template = "corpdiam_gem_vault.GemSoldCatalogAction";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            loading: false,
            submitting: false,
            viewMode: "cards", // cards | table
            showMetrics: true,
            kpis: {
                sold_count: 0,
                total_carats: 0,
                total_revenue_mxn: 0,
                total_cost_mxn: 0,
                total_margin_mxn: 0,
                margin_pct: 0,
            },
            rankings: {
                by_kind: [],
                top_specs: [],
                by_salesperson: [],
                by_origin: [],
            },
            items: [],
            filters: {
                kind: "all",
                search: "",
                date_from: "",
                date_to: "",
            },
            detailItem: null,
            selectedLotIds: [],
            batchRestockModal: null,
            restockModal: null,
            restockVendorQuery: "",
            restockVendorResults: [],
            selectedRestockVendor: null,
        });

        onWillStart(async () => {
            await this.loadData();
        });
    }

    async loadData() {
        this.state.loading = true;
        try {
            const res = await this.orm.call("stock.lot", "get_sold_catalog_data", [this.state.filters]);
            this.state.kpis = res.kpis || this.state.kpis;
            this.state.rankings = res.rankings || this.state.rankings;
            this.state.items = res.items || [];
        } finally {
            this.state.loading = false;
        }
    }

    async setKindFilter(kind) {
        this.state.filters.kind = kind;
        await this.loadData();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadData(), 300);
    }

    async onDateChange() {
        await this.loadData();
    }

    async clearFilters() {
        this.state.filters.kind = "all";
        this.state.filters.search = "";
        this.state.filters.date_from = "";
        this.state.filters.date_to = "";
        await this.loadData();
    }

    openDetail(item) {
        this.state.detailItem = item;
    }

    closeDetail() {
        this.state.detailItem = null;
    }

    openSaleOrder(orderId) {
        if (!orderId) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sale.order",
            res_id: orderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openLotForm(lotId) {
        if (!lotId) return;
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "stock.lot",
            res_id: lotId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openPivotAnalytics() {
        this.action.doAction("corpdiam_gem_vault.action_gem_vault_sold_analytics");
    }


    toggleSelectSold(lotId) {
        const idx = this.state.selectedLotIds.indexOf(lotId);
        if (idx >= 0) this.state.selectedLotIds.splice(idx, 1);
        else this.state.selectedLotIds.push(lotId);
    }

    isSoldSelected(lotId) {
        return this.state.selectedLotIds.includes(lotId);
    }

    exportSoldToExcel() {
        const list = this.state.selectedLotIds.length > 0
            ? this.state.items.filter((i) => this.state.selectedLotIds.includes(i.id))
            : this.state.items;
        const headers = ["Folio", "Tipo", "Forma", "Quilates", "Color", "Claridad", "Certificado", "Lab", "Precio Venta", "Costo", "Cliente", "Vendedora", "Fecha Venta"];
        const rows = (list || []).map((i) => [
            i.name || "",
            i.kind_label || "",
            i.shape || i.subfamily || "",
            i.carat || "",
            i.color || "",
            i.clarity || "",
            i.cert_number || "",
            i.lab || "",
            i.sold_price || i.price_display || 0,
            i.cost_unit || 0,
            i.sold_partner_name || "",
            i.sold_salesperson_name || "",
            i.sold_date || "",
        ]);
        const esc = (v) => '"' + String(v ?? "").replace(/"/g, '""') + '"';
        const csv = "\uFEFF" + [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
        const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "prelista_vendidos_resurtido.csv";
        a.click();
        URL.revokeObjectURL(url);
    }

    async openBatchRestockModal() {
        if (this.state.selectedLotIds.length === 0) return;
        this.state.batchRestockModal = {
            lot_ids: [...this.state.selectedLotIds],
            vendor_id: false,
            vendor_name: "",
            note: "",
        };
        this.state.restockVendorQuery = "";
        await this.searchRestockVendors("");
    }

    pickBatchVendor(v) {
        if (!this.state.batchRestockModal) return;
        this.state.batchRestockModal.vendor_id = v.id;
        this.state.batchRestockModal.vendor_name = v.name;
        this.state.restockVendorQuery = v.name;
        this.state.restockVendorResults = [];
    }

    async submitBatchRestock() {
        const m = this.state.batchRestockModal;
        if (!m || this.state.submitting) return;
        if (!m.vendor_id) {
            this.notification.add(_t("Selecciona un proveedor para el resurtido."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_request_restock_batch", [m.lot_ids, m.vendor_id, m.note || ""]);
            this.notification.add(_t("OC de Resurtido %s creada con %s pieza(s).", res.po_name, res.line_count), { type: "success" });
            this.state.batchRestockModal = null;
            this.state.selectedLotIds = [];
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async openRestockModal(item) {
        this.state.restockModal = {
            lot_id: item.id,
            lot_name: item.name,
            has_cert: !!item.cert_number,
            qty: item.is_melee ? (item.carat || 1) : 1,
            price_unit: item.cost_unit || 0,
            note: item.cert_number
                ? `Reposición similar a ${item.name} (${item.shape || ""} ${item.carat ? item.carat.toFixed(2) + "ct" : ""} ${item.color || ""} ${item.clarity || ""})`.trim()
                : `Resurtido de pieza vendida ${item.name} (${item.subfamily || item.jewelry_group || item.kind_label})`,
        };
        this.state.selectedRestockVendor = null;
        this.state.restockVendorQuery = "";
        await this.searchRestockVendors("");
    }

    async searchRestockVendors(q) {
        const res = await this.orm.call("purchase.order", "search_restock_vendors", [q || ""]);
        this.state.restockVendorResults = res || [];
    }

    onRestockVendorInput(ev) {
        this.state.restockVendorQuery = ev.target.value;
        this.state.selectedRestockVendor = null;
        this.searchRestockVendors(ev.target.value);
    }

    selectRestockVendor(v) {
        this.state.selectedRestockVendor = v;
        this.state.restockVendorQuery = v.name;
        this.state.restockVendorResults = [];
    }

    async submitRestockRequest() {
        const m = this.state.restockModal;
        if (!m || this.state.submitting) return;
        if (!this.state.selectedRestockVendor) {
            this.notification.add(_t("Selecciona un proveedor antes de enviar la solicitud de resurtido."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_request_restock_from_lot", [
                m.lot_id,
                this.state.selectedRestockVendor.id,
                Number(m.qty || 1),
                Number(m.price_unit || 0),
                m.note || "",
            ]);
            this.notification.add(
                _t("Solicitud de resurtido %s enviada a Compras para %s.", res.po_name, res.source_lot_name),
                { type: "success" }
            );
            this.state.restockModal = null;
            this.state.detailItem = null;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    fmtMoney(val) {
        return new Intl.NumberFormat("es-MX", {
            style: "currency",
            currency: "MXN",
            maximumFractionDigits: 0,
        }).format(Number(val || 0));
    }
}

registry.category("actions").add("corpdiam_gem_vault.sold_catalog_action", GemSoldCatalogAction);
