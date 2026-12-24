/** @odoo-module **/

import { Component, onMounted, onWillStart, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class GemReceptionAction extends Component {
    static template = "corpdiam_gem_vault.GemReceptionAction";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.scanInputRef = useRef("scanInput");

        const ctx = (this.props.action && this.props.action.context) || {};
        this.initialShipmentId = ctx.active_shipment_id || "";

        this.state = useState({
            activeTab: "incoming_pos",
            incomingPos: [],
            incomingSearch: "",
            loadingIncoming: false,
            receivePoModal: null,
            pendingDeliveries: [],
            deliverySearch: "",
            loadingDeliveries: false,
            scanCode: "",
            searching: false,
            saving: false,
            notFoundQuery: "",
            currentItem: null,
            showProportions: false,
            showSummaryModal: false,
            locations: [],
            selectedLocationId: "",
            activeShipments: [],
            selectedShipmentId: this.initialShipmentId ? String(this.initialShipmentId) : "",
            shapes: ["Round", "Oval", "Emerald", "Princess", "Cushion", "Pear", "Radiant", "Marquise", "Asscher", "Heart", "Baguette", "Other"],
            labs: ["GIA", "IGI", "HRD", "GCAL", "NONE"],
            editForm: {
                cert_number: "",
                lab: "GIA",
                shape: "",
                carat: 0,
                color: "",
                clarity: "",
                length_mm: 0,
                width_mm: 0,
                depth_mm: 0,
                table_pct: 0,
                depth_pct: 0,
                location: "",
                state: "available",
                price_oro: 0,
                is_memo: false,
                add_stock: true,
                receive_qty: 1,
                cost_unit: 0,
                image_base64: "",
                image_preview: "",
            },
            newForm: {
                kind: "diamond_nat",
                cert_number: "",
                lab: "GIA",
                shape: "Round",
                carat: 1.0,
                color: "G",
                clarity: "VS1",
                length_mm: 0,
                width_mm: 0,
                depth_mm: 0,
                table_pct: 0,
                depth_pct: 0,
                location: "",
                price_oro: 0,
                cost_unit: 0,
                receive_qty: 1,
                is_memo: false,
                image_base64: "",
                image_preview: "",
            },
            sessionHistory: [],
        });

        onWillStart(async () => {
            await Promise.all([
                this.loadInitData(),
                this.loadIncomingPos(),
                this.loadPendingDeliveries(),
            ]);
        });

        onMounted(() => {
            this.focusScanner();
        });
    }

    async loadInitData() {
        const res = await this.orm.call("stock.lot", "action_pos_get_init_data", []);
        this.state.locations = res.locations || [];
        if (!this.state.selectedLocationId && res.default_location_id) {
            this.state.selectedLocationId = String(res.default_location_id);
        }
        this.state.activeShipments = res.active_shipments || [];
        if (res.shapes && res.shapes.length) this.state.shapes = res.shapes;
        if (res.labs && res.labs.length) this.state.labs = res.labs;
    }

    get activeShipment() {
        if (!this.state.selectedShipmentId) return null;
        return this.state.activeShipments.find((s) => String(s.id) === String(this.state.selectedShipmentId)) || null;
    }

    get shipmentProgressPct() {
        const s = this.activeShipment;
        if (!s || !s.total_lots) return 0;
        return Math.round((s.received_lots / s.total_lots) * 100);
    }

    get selectedLocationName() {
        const loc = this.state.locations.find((l) => String(l.id) === String(this.state.selectedLocationId));
        return loc ? loc.name : "";
    }

    focusScanner() {
        if (this.scanInputRef.el) {
            this.scanInputRef.el.focus();
            this.scanInputRef.el.select();
        }
    }

    get computedRatio() {
        const l = parseFloat(this.state.editForm.length_mm) || 0;
        const w = parseFloat(this.state.editForm.width_mm) || 0;
        if (l > 0 && w > 0) return (l / w).toFixed(2);
        return "—";
    }

    onScanKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.doLookup();
        }
    }

    onPhotoSelected(targetForm, ev) {
        const file = ev.target.files && ev.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = () => {
            targetForm.image_base64 = reader.result || "";
            targetForm.image_preview = reader.result || "";
        };
        reader.readAsDataURL(file);
    }

    _populateEditForm(item) {
        Object.assign(this.state.editForm, {
            cert_number: item.cert_number || "",
            lab: item.lab || "GIA",
            shape: item.shape || "",
            carat: item.carat || 0,
            color: item.color || "",
            clarity: item.clarity || "",
            length_mm: item.length_mm || 0,
            width_mm: item.width_mm || 0,
            depth_mm: item.depth_mm || 0,
            table_pct: item.table_pct || 0,
            depth_pct: item.depth_pct || 0,
            location: item.location || "",
            state: item.state || "available",
            price_oro: item.price_oro || 0,
            is_memo: Boolean(item.is_memo),
            add_stock: item.qty_available <= 0.0001 || Boolean(item.pending_picking_name),
            receive_qty: item.is_melee ? 1.0 : 1.0,
            cost_unit: item.cost_unit || 0,
            image_base64: "",
            image_preview: item.image_url || "",
        });
        this.state.showProportions = !item.is_complete;
    }

    _pushHistory(item, receiptInfo = null) {
        const idx = this.state.sessionHistory.findIndex((h) => h.id === item.id);
        const row = {
            id: item.id,
            name: item.name,
            cert_number: item.cert_number || "",
            shape: item.shape || item.kind_label || "",
            carat: item.carat || 0,
            location: (receiptInfo && receiptInfo.location_name) || item.location || this.selectedLocationName || "",
            picking_name: (receiptInfo && receiptInfo.picking_name) || "",
            qty_available: item.qty_available,
            uom_name: item.uom_name || "",
            alertsCount: (item.alerts || []).length,
        };
        if (idx >= 0) this.state.sessionHistory.splice(idx, 1);
        this.state.sessionHistory.unshift(row);
    }

    async doLookup(codeOverride = null) {
        const code = (codeOverride !== null ? codeOverride : this.state.scanCode || "").trim();
        if (!code || this.state.searching) return;

        this.state.searching = true;
        this.state.notFoundQuery = "";
        try {
            const shipId = this.state.selectedShipmentId ? parseInt(this.state.selectedShipmentId, 10) : false;
            const res = await this.orm.call("stock.lot", "action_pos_lookup_gem", [code, shipId]);
            if (res.shapes && res.shapes.length) this.state.shapes = res.shapes;
            if (res.labs && res.labs.length) this.state.labs = res.labs;

            if (res.found && res.item) {
                this.state.currentItem = res.item;
                this._populateEditForm(res.item);
            } else {
                this.state.currentItem = null;
                this.state.notFoundQuery = code;
                this.state.newForm.cert_number = code;
                this.state.newForm.image_base64 = "";
                this.state.newForm.image_preview = "";
                if (code.toUpperCase().startsWith("LG")) {
                    this.state.newForm.kind = "diamond_lab";
                    this.state.newForm.lab = "IGI";
                }
            }
        } finally {
            this.state.searching = false;
            this.state.scanCode = "";
        }
    }

    async confirmReception() {
        if (!this.state.currentItem || this.state.saving) return;
        this.state.saving = true;
        try {
            const payload = {
                ...this.state.editForm,
                location_id: this.state.selectedLocationId ? parseInt(this.state.selectedLocationId, 10) : false,
                shipment_id: this.state.selectedShipmentId ? parseInt(this.state.selectedShipmentId, 10) : false,
            };
            const res = await this.orm.call("stock.lot", "action_pos_receive_and_update", [
                this.state.currentItem.id,
                payload,
            ]);
            if (res.item) {
                this.state.currentItem = res.item;
                this._populateEditForm(res.item);
                this._pushHistory(res.item, res.receipt_info);
                const pickTxt = res.receipt_info && res.receipt_info.picking_name
                    ? ` (OC ${res.receipt_info.picking_name} validada)`
                    : "";
                this.notification.add(
                    _t("Recepción confirmada: %s → %s%s.", res.item.name, (res.receipt_info && res.receipt_info.location_name) || res.item.location || "Oficina", pickTxt),
                    { type: "success" }
                );
                await this.loadInitData();
            }
            this.focusScanner();
        } finally {
            this.state.saving = false;
        }
    }

    async quickCreateGem() {
        if (this.state.saving) return;
        this.state.saving = true;
        try {
            const payload = {
                ...this.state.newForm,
                location_id: this.state.selectedLocationId ? parseInt(this.state.selectedLocationId, 10) : false,
                shipment_id: this.state.selectedShipmentId ? parseInt(this.state.selectedShipmentId, 10) : false,
            };
            const res = await this.orm.call("stock.lot", "action_pos_quick_create_gem", [payload]);
            if (res.item) {
                this.state.notFoundQuery = "";
                this.state.currentItem = res.item;
                this._populateEditForm(res.item);
                this._pushHistory(res.item, res.receipt_info);
                this.notification.add(
                    _t("Pieza %s registrada e ingresada en %s.", res.item.name, (res.receipt_info && res.receipt_info.location_name) || "Inventario"),
                    { type: "success" }
                );
                await this.loadInitData();
            }
            this.focusScanner();
        } finally {
            this.state.saving = false;
        }
    }

    printQrLabels(lotIds) {
        if (!lotIds || !lotIds.length) return;
        window.open(`/report/pdf/corpdiam_gem_vault.report_gem_qr_label/${lotIds.join(",")}`, "_blank", "noopener,noreferrer");
    }

    printCurrentLabel() {
        if (this.state.currentItem) this.printQrLabels([this.state.currentItem.id]);
    }

    printAllSessionLabels() {
        this.printQrLabels(this.state.sessionHistory.map((h) => h.id));
    }

    openLotForm(lotId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "stock.lot",
            res_id: lotId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    alertClass(level) {
        if (level === "danger") return "alert-danger";
        if (level === "warning") return "alert-warning";
        return "alert-info";
    }

    async setActiveTab(tab) {
        this.state.activeTab = tab;
        if (tab === "incoming_pos") {
            await this.loadIncomingPos();
        } else if (tab === "deliveries") {
            await this.loadPendingDeliveries();
        } else if (tab === "scanner") {
            setTimeout(() => this.focusScanner(), 50);
        }
    }

    async loadIncomingPos() {
        this.state.loadingIncoming = true;
        try {
            const res = await this.orm.call("purchase.order", "action_get_logistics_incoming_pos", [this.state.incomingSearch || ""]);
            this.state.incomingPos = (res && res.orders) || [];
        } finally {
            this.state.loadingIncoming = false;
        }
    }

    async openReceivePoModal(po) {
        const res = await this.orm.call("purchase.order", "action_get_po_reception_lines", [po.id]);
        if (!res || !res.lines || !res.lines.length) {
            this.notification.add(_t("La OC %s no tiene líneas pendientes por recibir.", po.name), { type: "warning" });
            return;
        }
        const modalLocs = (res.locations && res.locations.length) ? res.locations : (this.state.locations || []);
        const defLocId = res.default_location_id ? String(res.default_location_id) : (modalLocs.length ? String(modalLocs[0].id) : "");
        this.state.receivePoModal = {
            po_id: res.po_id,
            po_name: res.po_name,
            picking_name: res.picking_name,
            partner_name: po.partner_name,
            locations: modalLocs,
            bulk_location_id: defLocId,
            lines: res.lines.map((l) => ({
                ...l,
                location_id: l.location_id ? String(l.location_id) : defLocId,
            })),
        };
    }

    applyBulkLocationToReceiveModal(ev) {
        const m = this.state.receivePoModal;
        if (!m) return;
        const val = ev.target.value;
        m.bulk_location_id = val;
        for (const l of m.lines) {
            l.location_id = val;
        }
    }

    closeReceivePoModal() {
        this.state.receivePoModal = null;
    }

    async submitReceivePoBatch() {
        const m = this.state.receivePoModal;
        if (!m) return;
        this.state.saving = true;
        try {
            const locMap = Object.fromEntries((m.locations || []).map((loc) => [String(loc.id), loc.short_name || loc.name]));
            const entries = m.lines.map((l) => ({
                move_id: l.move_id,
                cert_number: l.requires_cert ? (l.cert_number || "") : "",
                location_id: l.location_id ? Number(l.location_id) : 0,
                location_text: locMap[String(l.location_id)] || l.location_text || "Caja Fuerte",
                shape: l.shape || "",
                carat: Number(l.carat || 0),
                color: l.color || "",
                clarity: l.clarity || "",
            }));
            const res = await this.orm.call("purchase.order", "action_receive_po_batch", [m.po_id, entries]);
            this.notification.add(
                _t("OC %s recibida en MTY (%s piezas ingresadas a inventario).", m.po_name, (res.created_lots || []).length),
                { type: "success" }
            );
            this.state.receivePoModal = null;
            await Promise.all([this.loadIncomingPos(), this.loadPendingDeliveries()]);
        } finally {
            this.state.saving = false;
        }
    }

    async loadPendingDeliveries() {
        this.state.loadingDeliveries = true;
        try {
            const res = await this.orm.call("sale.order", "action_get_logistics_pending_deliveries", [this.state.deliverySearch || ""]);
            this.state.pendingDeliveries = (res && res.deliveries) || [];
        } finally {
            this.state.loadingDeliveries = false;
        }
    }

    async confirmDelivery(dlv) {
        if (!dlv.delivery_authorized) {
            this.notification.add(
                _t("La orden %s aún tiene saldo pendiente ($%s). Finanzas debe validar el 100%% o autorizar excepción.", dlv.name, dlv.amount_due),
                { type: "warning" }
            );
            return;
        }
        this.state.saving = true;
        try {
            await this.orm.call("sale.order", "action_confirm_logistics_delivery", [dlv.picking_id]);
            this.notification.add(_t("Entrega %s confirmada (%s). Se notificó a la vendedora.", dlv.picking_name, dlv.name), { type: "success" });
            await this.loadPendingDeliveries();
        } finally {
            this.state.saving = false;
        }
    }

    openSaleOrderForm(orderId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "sale.order",
            res_id: orderId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openPurchaseOrderForm(poId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "purchase.order",
            res_id: poId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    fmtMoney(v) {
        return "$" + Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
    }
}

registry.category("actions").add("corpdiam_gem_vault.reception_action", GemReceptionAction);
