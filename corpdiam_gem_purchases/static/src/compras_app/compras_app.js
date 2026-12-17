/** @odoo-module **/
import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class ComprasProApp extends Component {
    static template = "corpdiam_gem_purchases.ComprasProApp";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            loading: true,
            submitting: false,
            sidebarCollapsed: false,
            activeSection: "pipeline", // pipeline | sourcing | holds | batches | shipments | memos | returns | bills | vendors
            viewMode: "cards", // cards | table
            activeCompanyName: "",
            orders: [],
            stages: [],
            kpis: { active_count: 0, pending_count: 0, in_transit_count: 0, total_active_amount: 0, unpaid_bills_count: 0 },
            vendors: [],
            allVendors: [],
            shipments: [],
            filters: { stage: "active", search: "", partner_id: "", no_shipment: false, unpaid_only: false },
            selectedIds: {},
            bulkTargetStage: "ordered",
            undoPayload: null,
            detailOrder: null,
            detailComment: "",

            // Holds & Cotizaciones
            cartRequests: [],
            cartTypeFilter: "all",
            cartStateFilter: "pending",
            detailCart: null,
            approveCartModal: null,
            rejectCartModal: null,

            // Sourcing Queue
            sourcingQueue: [],
            sourcingVendorFilter: "",
            sourcingFinOnly: false,
            selectedSourcingIds: {},
            collapsedSourcingGroups: {},
            consolidateModal: null,

            // Batches (ALTR / Feronia)
            batches: [],

            // Shipments & Indirect Costs
            shipmentsPro: [],
            shipmentFilter: "active",
            shipmentSearch: "",
            editingShipment: null,
            groupShipmentModal: null,

            // Memos, RMAs, Bills
            memos: [],
            memoFilter: "open",
            returns: [],
            returnFilter: "open",
            vendorBills: [],
            apiProviders: [],
            apiConnectors: [],
            apiGemKinds: [],
            apiKpis: { total: 0, active: 0, inactive: 0, total_stones: 0 },
            apiProviderModal: null,
            apiTestPreview: null,
            syncingApiId: null,
            billFilter: "all",

            // Modals
            newPoModal: null,
            newMemoModal: null,
            addMemoLineModal: null,
            newRmaModal: null,
            newVendorModal: null,
            detailVendor: null,
            replacePoModal: null,
            replaceLotQuery: "",
            replaceLocalResults: [],
            replaceApiResults: [],
            quickBillModal: null,
            addLineModal: null,
            receptionModal: null,
        });

        onWillStart(async () => {
            const init = this.props.action?.params?.initial_section;
            if (init) this.state.activeSection = init;
            await Promise.all([this.loadCockpit(), this.loadCartRequests(), this.loadSourcingQueue()]);
            if (this.state.activeSection === "batches") await this.loadBatches();
            if (this.state.activeSection === "shipments") await this.loadShipmentsPro();
            if (this.state.activeSection === "memos") await this.loadMemos();
            if (this.state.activeSection === "returns") await this.loadReturns();
            if (this.state.activeSection === "bills") await this.loadVendorBills();
        });
    }

    get sectionTitle() {
        const map = {
            pipeline: "Pipeline de Compras",
            sourcing: "Pendiente de Compra",
            holds: "Holds & Cotizaciones",
            batches: "Lotes Masivos (ALTR / Feronia)",
            shipments: "Guías & Costos Indirectos",
            memos: "Consignación / Memo",
            returns: "Devoluciones a Proveedor (RMA)",
            bills: "Facturas de Proveedor",
            vendors: "Directorio de Proveedores",
            api_providers: "Proveedores API (En Vivo)",
        };
        return map[this.state.activeSection] || "Compras CORPDIAM";
    }

    get pendingHoldsCount() {
        return (this.state.cartRequests || []).filter((c) => ["pending", "requested_supplier"].includes(c.state)).length;
    }

    get selectedOrderIds() {
        return Object.keys(this.state.selectedIds).filter((k) => this.state.selectedIds[k]).map((k) => parseInt(k, 10));
    }

    get selectedSourcingList() {
        return Object.keys(this.state.selectedSourcingIds).filter((k) => this.state.selectedSourcingIds[k]).map((k) => parseInt(k, 10));
    }

    get replaceReasons() {
        return [
            { code: "damage", label: "💥 Daño en pieza" },
            { code: "vendor_error", label: "⚠️ Error del proveedor" },
            { code: "client_change", label: "🔄 Cambio solicitado por cliente" },
            { code: "unavailable", label: "🚫 Descontinuado / no disponible" },
            { code: "price_diff", label: "💰 Precio diferente al acordado" },
            { code: "other", label: "📝 Otro" },
        ];
    }

    fmtMoney(val, cur = "USD") {
        const n = Number(val || 0);
        return `${n.toLocaleString("es-MX", { minimumFractionDigits: 0, maximumFractionDigits: 2 })} ${cur || ""}`.trim();
    }

    stageClass(stage) {
        const m = {
            pending: "cp_badge_muted",
            sourcing: "cp_badge_amber",
            production: "cp_badge_purple",
            ordered: "cp_badge_indigo",
            invoiced: "cp_badge_blue",
            shipped: "cp_badge_cyan",
            in_transit: "cp_badge_cyan",
            customs: "cp_badge_amber",
            lpe: "cp_badge_emerald",
            received: "cp_badge_emerald",
        };
        return m[stage] || "cp_badge_muted";
    }

    async setSection(sec) {
        this.state.activeSection = sec;
        this.state.detailOrder = null;
        if (sec === "pipeline" || sec === "vendors") await this.loadCockpit();
        else if (sec === "sourcing") await this.loadSourcingQueue();
        else if (sec === "holds") await this.loadCartRequests();
        else if (sec === "batches") await this.loadBatches();
        else if (sec === "shipments") await this.loadShipmentsPro();
        else if (sec === "memos") await this.loadMemos();
        else if (sec === "returns") await this.loadReturns();
        else if (sec === "bills") await this.loadVendorBills();
        else if (sec === "api_providers") await this.loadApiProviders();
    }

    async refreshCurrent() {
        await this.setSection(this.state.activeSection);
    }

    async loadCockpit() {
        this.state.loading = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_cockpit_data", [{ ...this.state.filters }]);
            this.state.orders = res.orders || [];
            this.state.stages = res.stages || [];
            this.state.kpis = res.kpis || this.state.kpis;
            this.state.vendors = res.vendors || [];
            this.state.allVendors = res.all_vendors || [];
            this.state.shipments = res.shipments || [];
            this.state.activeCompanyName = res.active_company_name || "";
            if (this.state.detailOrder) {
                const upd = this.state.orders.find((o) => o.id === this.state.detailOrder.id);
                if (upd) this.state.detailOrder = upd;
            }
        } finally {
            this.state.loading = false;
        }
    }

    async setStageFilter(stage) {
        this.state.filters.stage = stage;
        await this.loadCockpit();
    }

    toggleSelectOrder(poId) {
        this.state.selectedIds[poId] = !this.state.selectedIds[poId];
    }

    clearSelection() {
        this.state.selectedIds = {};
    }

    async bulkAdvance(useTarget = false) {
        const ids = this.selectedOrderIds;
        if (!ids.length || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_advance_stage", [
                ids,
                useTarget ? this.state.bulkTargetStage : false,
                false,
            ]);
            this.state.selectedIds = {};
            if (res.prev_entries?.length) {
                this.state.undoPayload = { message: `${res.updated} orden(es) actualizada(s)`, prev_entries: res.prev_entries };
                setTimeout(() => { this.state.undoPayload = null; }, 7000);
            }
            this.notification.add(_t("%s orden(es) actualizada(s).", res.updated), { type: "success" });
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async undoLastAdvance() {
        if (!this.state.undoPayload) return;
        await this.orm.call("purchase.order", "action_gem_purchase_undo_stage", [this.state.undoPayload.prev_entries]);
        this.state.undoPayload = null;
        this.notification.add(_t("Cambio revertido."), { type: "info" });
        await this.loadCockpit();
    }

    async advanceToStage(order, targetStage) {
        if (!order || order.gem_stage === targetStage || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_advance_stage", [[order.id], targetStage, false]);
            if (res.prev_entries?.length) {
                this.state.undoPayload = { message: `${order.name} actualizada`, prev_entries: res.prev_entries };
                setTimeout(() => { this.state.undoPayload = null; }, 7000);
            }
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async setOrderCurrency(order, code) {
        if (!order || order.currency_name === code) return;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_set_currency", [order.id, code]);
            this.notification.add(_t("Moneda de %s cambiada a %s (sin IVA).", order.name, res.currency_name), { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        }
    }

    async updateLineCost(ln, ev) {
        const val = parseFloat(ev.target.value || "0");
        await this.orm.call("purchase.order", "action_gem_purchase_update_line_cost", [ln.id, val]);
        this.notification.add(_t("Costo actualizado."), { type: "success" });
        await this.loadCockpit();
    }


    async openAddLineModal(order) {
        this.state.addLineModal = {
            po_id: order.id,
            po_name: order.name,
            vendor_name: order.partner_name || "Proveedor",
            currency_name: order.currency_name || "USD",
            mode: "catalog",
            query: "",
            same_vendor_only: true,
            loading: true,
            items: [],
            addedIds: [],
            manual: {
                gem_kind: "diamond_lab",
                folio: "",
                lab: "IGI",
                cert_number: "",
                shape: "",
                carat: "",
                color: "",
                clarity: "",
                description: "",
                qty: 1,
                price_unit: "",
            },
        };
        await this.searchAddLineCatalog();
    }

    async searchAddLineCatalog() {
        const m = this.state.addLineModal;
        if (!m) return;
        m.loading = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_vendor_catalog", [
                m.po_id,
                m.query || "",
                !!m.same_vendor_only,
                40,
            ]);
            if (this.state.addLineModal && this.state.addLineModal.po_id === m.po_id) {
                this.state.addLineModal.items = res.items || [];
                this.state.addLineModal.vendor_name = res.vendor_name || m.vendor_name;
            }
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            if (this.state.addLineModal) this.state.addLineModal.loading = false;
        }
    }

    onAddLineQueryInput(ev) {
        if (!this.state.addLineModal) return;
        this.state.addLineModal.query = ev.target.value;
        clearTimeout(this._addLineTimer);
        this._addLineTimer = setTimeout(() => this.searchAddLineCatalog(), 240);
    }

    async toggleAddLineSameVendor(ev) {
        if (!this.state.addLineModal) return;
        this.state.addLineModal.same_vendor_only = !!ev.target.checked;
        await this.searchAddLineCatalog();
    }

    async addCatalogItemToPo(item) {
        const m = this.state.addLineModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_add_line", [
                m.po_id,
                "catalog",
                {
                    source_type: item.source_type,
                    item_id: item.item_id,
                    price_unit: item.cost_usd || 0,
                    qty: 1,
                },
            ]);
            if (!m.addedIds.includes(item.uid)) m.addedIds.push(item.uid);
            this.notification.add(res.message || _t("Pieza agregada a la OC."), { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger", sticky: true });
        } finally {
            this.state.submitting = false;
        }
    }

    async submitManualLineToPo() {
        const m = this.state.addLineModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_add_line", [
                m.po_id,
                "manual",
                {
                    ...m.manual,
                    carat: parseFloat(m.manual.carat || 0) || 0,
                    qty: parseFloat(m.manual.qty || 1) || 1,
                    price_unit: parseFloat(m.manual.price_unit || 0) || 0,
                },
            ]);
            this.notification.add(res.message || _t("Pieza agregada a la OC."), { type: "success" });
            this.state.addLineModal = null;
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger", sticky: true });
        } finally {
            this.state.submitting = false;
        }
    }

    async confirmPo(order) {
        if (!order || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_confirm_po", [order.id]);
            this.notification.add(res.message, { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger", sticky: true });
        } finally {
            this.state.submitting = false;
        }
    }

    async requestFinanceException(order) {
        if (!order || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_request_finance_exception", [order.id]);
            this.notification.add(res.message, { type: "success" });
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async setCommitmentDate(order, ev) {
        await this.orm.call("purchase.order", "action_gem_purchase_set_meta", [order.id, { gem_commitment_date: ev.target.value || false }]);
        await this.loadCockpit();
    }

    async postDetailComment() {
        const txt = (this.state.detailComment || "").trim();
        if (!txt || !this.state.detailOrder) return;
        await this.orm.call("purchase.order", "action_gem_purchase_post_comment", [this.state.detailOrder.id, txt]);
        this.state.detailComment = "";
        this.notification.add(_t("Nota registrada en la OC."), { type: "success" });
    }

    openPoForm(poId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "purchase.order", res_id: poId, views: [[false, "form"]], target: "current" });
    }

    // ---- Quick Vendor Bill ----
    openQuickBillModal(order) {
        this.state.quickBillModal = {
            po_id: order.id,
            po_name: order.name,
            vendor_ref: order.partner_ref || "",
            invoice_date: new Date().toISOString().slice(0, 10),
            indirect_iva: "",
            indirect_freight: "",
            attachments: [],
        };
    }

    onBillFilesSelected(ev) {
        const m = this.state.quickBillModal;
        const files = Array.from(ev.target.files || []);
        if (!m || !files.length) return;
        for (const file of files) {
            const reader = new FileReader();
            reader.onload = () => {
                m.attachments.push({
                    name: file.name,
                    mimetype: file.type || "",
                    datas_b64: reader.result || "",
                });
            };
            reader.readAsDataURL(file);
        }
        ev.target.value = "";
    }

    removeBillAttachment(idx) {
        if (!this.state.quickBillModal) return;
        this.state.quickBillModal.attachments.splice(idx, 1);
    }

    async submitQuickBill() {
        const m = this.state.quickBillModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_create_bill", [
                m.po_id, m.vendor_ref || "", m.invoice_date || false, Number(m.indirect_iva || 0), Number(m.indirect_freight || 0), m.attachments || [],
            ]);
            this.notification.add(_t("Factura %s creada con %s adjunto(s) y enviada a Pagos.", res.bill_name, res.attachments_count || 0), { type: "success" });
            this.state.quickBillModal = null;
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Vault-Style Replacement ----
    openReplaceSourcingModal(sq) {
        this.state.replacePoModal = {
            target_type: "sale_line",
            step: "reason",
            tab: "catalog",
            po_line_id: sq.sale_line_id,
            old_name: `${sq.sale_order_name} · ${sq.lot_name || ""} ${sq.specs || sq.description}`,
            reason_code: "unavailable",
            custom_reason: "",
            new_lot_id: false,
            new_feed_id: false,
            new_lot_name: "",
            manual: {
                gem_kind: sq.kind || "diamond_lab", shape: "", carat: "", color: "", clarity: "",
                cut: "", polish: "", symmetry: "", fluorescence: "", length_mm: "", width_mm: "", depth_mm: "",
                table_pct: "", depth_pct: "", lab: "igi", cert_number: "",
                vendor_name: sq.supplier_name || "", origin: sq.origin || "India", cost_usd: sq.cost_usd || "", notes: "",
            },
        };
        this.state.replaceLotQuery = "";
        this.state.replaceLocalResults = [];
        this.state.replaceApiResults = [];
    }

    openReplaceModal(ln) {
        this.state.replacePoModal = {
            target_type: "po_line",
            step: "reason",
            tab: "catalog",
            po_line_id: ln.id,
            old_name: ln.specs ? `${ln.lot_name || ""} · ${ln.specs}` : ln.name,
            reason_code: "unavailable",
            custom_reason: "",
            new_lot_id: false,
            new_feed_id: false,
            new_lot_name: "",
            manual: {
                gem_kind: ln.gem_kind || "diamond_lab", shape: "", carat: "", color: "", clarity: "",
                cut: "", polish: "", symmetry: "", fluorescence: "", length_mm: "", width_mm: "", depth_mm: "",
                table_pct: "", depth_pct: "", lab: "igi", cert_number: "",
                vendor_name: this.state.detailOrder?.partner_name || "", origin: "India", cost_usd: ln.price_unit || "", notes: "",
            },
        };
        this.state.replaceLotQuery = "";
        this.state.replaceLocalResults = [];
        this.state.replaceApiResults = [];
    }

    async proceedReplaceStep2() {
        if (!this.state.replacePoModal) return;
        this.state.replacePoModal.step = "pick";
        await this._fetchReplaceCandidates("");
    }

    async _fetchReplaceCandidates(q) {
        const m = this.state.replacePoModal;
        if (!m) return;
        const res = await this.orm.call("purchase.order", "action_search_replace_candidates", [m.po_line_id, q || ""]);
        this.state.replaceLocalResults = res.local || [];
        this.state.replaceApiResults = res.api || [];
    }

    async searchReplaceLots(ev) {
        this.state.replaceLotQuery = ev.target.value || "";
        await this._fetchReplaceCandidates(this.state.replaceLotQuery);
    }

    pickReplaceCandidate(item) {
        const m = this.state.replacePoModal;
        if (!m) return;
        if (item.source === "api") {
            m.new_feed_id = item.feed_id;
            m.new_lot_id = false;
            m.new_lot_name = `${item.shape} ${item.carat || ""}ct ${item.color} ${item.clarity} (${item.provider} · $${item.price_usd})`;
        } else {
            m.new_lot_id = item.id;
            m.new_feed_id = false;
            m.new_lot_name = `${item.name} (${item.shape} ${item.carat || ""}ct ${item.color} ${item.clarity})`;
        }
    }

    async confirmReplace() {
        const m = this.state.replacePoModal;
        if (!m || this.state.submitting) return;
        const found = this.replaceReasons.find((r) => r.code === m.reason_code);
        const reasonTxt = m.reason_code === "other" ? (m.custom_reason || "Otro motivo") : (found ? found.label : "Reemplazo");
        this.state.submitting = true;
        try {
            let res;
            const isSale = m.target_type === "sale_line";
            if (m.tab === "manual") {
                const fn = isSale ? "action_replace_sourcing_line_gem_manual" : "action_replace_po_line_gem_manual";
                res = await this.orm.call("purchase.order", fn, [m.po_line_id, m.manual, reasonTxt]);
            } else {
                if (!m.new_lot_id && !m.new_feed_id) {
                    this.notification.add(_t("Selecciona una pieza del catálogo o usa la pestaña Manual."), { type: "warning" });
                    return;
                }
                const fn = isSale ? "action_replace_sourcing_line_gem" : "action_replace_po_line_gem";
                res = await this.orm.call("purchase.order", fn, [m.po_line_id, m.new_lot_id || false, reasonTxt, m.new_feed_id || false]);
            }
            this.notification.add(_t("Pieza reemplazada en %s (%s → %s).", res.po_name, res.old_lot, res.new_lot), { type: "success" });
            this.state.replacePoModal = null;
            await Promise.all([this.loadCockpit(), this.loadSourcingQueue()]);
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Holds & Cotizaciones ----
    async loadCartRequests() {
        const res = await this.orm.call("corpdiam.gem.cart.request", "get_purchases_cart_requests", [
            this.state.cartTypeFilter === "all" ? false : this.state.cartTypeFilter,
            this.state.cartStateFilter === "all" ? false : this.state.cartStateFilter,
            80,
        ]);
        this.state.cartRequests = res || [];
    }

    async setCartFilter(t, s) {
        this.state.cartTypeFilter = t;
        this.state.cartStateFilter = s;
        await this.loadCartRequests();
    }

    async markRequestedSupplier(cart) {
        await this.orm.call("corpdiam.gem.cart.request", "action_mark_requested_supplier", [[cart.id]]);
        this.notification.add(_t("%s marcado como Solicitado a Proveedor.", cart.name), { type: "success" });
        await this.loadCartRequests();
    }

    async copyCartText(cart) {
        if (navigator.clipboard && cart.supplier_copy_text) {
            await navigator.clipboard.writeText(cart.supplier_copy_text);
            this.notification.add(_t("Texto copiado para WhatsApp / Proveedor."), { type: "success" });
        }
    }

    openSaleForm(soId) {
        if (!soId) return;
        this.action.doAction({ type: "ir.actions.act_window", res_model: "sale.order", res_id: soId, views: [[false, "form"]], target: "current" });
    }

    async createPoFromCart(cart) {
        if (!cart || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.cart.request", "action_create_po_from_cart", [[cart.id], cart.supplier_id || false]);
            this.notification.add(_t("OC %s creada desde %s.", res.po_name || "", cart.name), { type: "success" });
            this.state.detailCart = null;
            await Promise.all([this.loadCartRequests(), this.loadCockpit()]);
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    openApproveCart(cart) {
        this.state.approveCartModal = {
            id: cart.id,
            name: cart.name,
            buyer_note: cart.buyer_note || "",
            supplier_id: cart.supplier_id || false,
            expiry_hours: 48,
            lines: (cart.lines || []).map((l) => ({
                id: l.id,
                lot_name: l.lot_name,
                shape: l.shape,
                carat: l.carat,
                cert_number: l.cert_number,
                old_price_mxn: l.old_price_mxn || 0,
                cost_usd: l.cost_usd || 0,
                supplier_available: l.supplier_available !== false,
                supplier_reject_reason: l.supplier_reject_reason || "",
            })),
        };
    }

    async submitApproveCart() {
        const m = this.state.approveCartModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.cart.request", "action_approve_by_supplier", [
                [m.id],
                m.lines.map((l) => ({
                    id: l.id,
                    supplier_available: !!l.supplier_available,
                    supplier_reject_reason: l.supplier_reject_reason || "",
                    new_price_mxn: 0,
                    cost_usd: Number(l.cost_usd || 0),
                })),
                m.buyer_note || "",
                m.supplier_id ? Number(m.supplier_id) : false,
                Number(m.expiry_hours ?? 48),
            ]);
            this.notification.add(_t("Solicitud %s procesada y enviada a la vendedora.", m.name), { type: "success" });
            this.state.approveCartModal = null;
            await this.loadCartRequests();
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Sourcing Queue ----
    async loadSourcingQueue() {
        const res = await this.orm.call("purchase.order", "action_gem_purchase_sourcing_queue", [
            !!this.state.sourcingFinOnly,
            this.state.sourcingVendorFilter || "",
        ]);
        this.state.sourcingQueue = res || [];
    }

    get groupedSourcingOrders() {
        const map = new Map();
        for (const sq of this.state.sourcingQueue || []) {
            const key = sq.sale_order_id || sq.sale_order_name || "other";
            if (!map.has(key)) {
                map.set(key, {
                    key,
                    sale_order_id: sq.sale_order_id,
                    sale_order_name: sq.sale_order_name || "Sin venta",
                    source_tag: sq.source_tag || "Venta",
                    customer_name: sq.customer_name || "",
                    salesperson_name: sq.salesperson_name || "",
                    finance_approved: !!sq.finance_approved,
                    date_order: sq.date_order || "",
                    total_sale: 0,
                    total_cost_usd: 0,
                    items: [],
                });
            }
            const g = map.get(key);
            g.items.push(sq);
            g.total_sale += Number(sq.sale_price || 0);
            g.total_cost_usd += Number(sq.cost_usd || 0);
        }
        return Array.from(map.values()).map((g) => {
            const selCount = g.items.filter((i) => !!this.state.selectedSourcingIds[i.sale_line_id]).length;
            return {
                ...g,
                selected_count: selCount,
                all_selected: g.items.length > 0 && selCount === g.items.length,
                collapsed: !!this.state.collapsedSourcingGroups[g.key],
            };
        });
    }

    toggleSourcingGroupCollapse(key) {
        this.state.collapsedSourcingGroups[key] = !this.state.collapsedSourcingGroups[key];
    }

    toggleSelectSourcingGroup(grp) {
        const next = !grp.all_selected;
        for (const it of grp.items) {
            this.state.selectedSourcingIds[it.sale_line_id] = next;
        }
    }

    openGroupSourcingPo(grp) {
        const ids = grp.items.map((i) => i.sale_line_id);
        const firstSup = (grp.items.find((i) => i.supplier_id) || {}).supplier_id || "";
        this.state.consolidateModal = {
            line_ids: ids,
            vendor_id: firstSup,
            currency: "USD",
            note: `Compra de ${grp.sale_order_name} (${ids.length} pieza(s))`,
        };
    }

    toggleSelectSourcing(id) {
        this.state.selectedSourcingIds[id] = !this.state.selectedSourcingIds[id];
    }

    openSingleSourcingPo(sq) {
        this.state.consolidateModal = {
            line_ids: [sq.sale_line_id],
            vendor_id: sq.supplier_id || "",
            currency: "USD",
            note: `Compra desde ${sq.sale_order_name} (${sq.lot_name || sq.description})`,
        };
    }

    openConsolidateModal() {
        if (!this.selectedSourcingList.length) return;
        this.state.consolidateModal = { line_ids: this.selectedSourcingList, vendor_id: "", currency: "USD", note: "" };
    }

    async submitConsolidatePo() {
        const m = this.state.consolidateModal;
        if (!m || !m.vendor_id || this.state.submitting) {
            this.notification.add(_t("Selecciona un proveedor."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_create_consolidated_po_from_queue", [
                m.line_ids, Number(m.vendor_id), m.note || "",
            ]);
            if (m.currency && res.po_id) {
                await this.orm.call("purchase.order", "action_gem_purchase_set_currency", [res.po_id, m.currency]);
            }
            const lbl = (m.line_ids || []).length > 1 ? _t("OC consolidada %s creada.", res.po_name) : _t("Orden de Compra %s creada.", res.po_name);
            this.notification.add(lbl, { type: "success" });
            this.state.consolidateModal = null;
            this.state.selectedSourcingIds = {};
            await Promise.all([this.loadSourcingQueue(), this.loadCockpit()]);
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Batches (ALTR / Feronia) ----
    async loadBatches() {
        try {
            const res = await this.orm.call("corpdiam.supplier.batch", "action_get_batch_hub_data", []);
            this.state.batches = res.batches || res || [];
        } catch {
            this.state.batches = [];
        }
    }

    openBatchForm(id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "corpdiam.supplier.batch", res_id: id, views: [[false, "form"]], target: "current" });
    }

    // ---- Shipments & Indirect Costs ----
    async loadShipmentsPro(filterOverride = null) {
        if (filterOverride !== null) this.state.shipmentFilter = filterOverride;
        const res = await this.orm.call("corpdiam.gem.shipment", "action_get_shipments_pro", [
            this.state.shipmentFilter || "active",
            this.state.shipmentSearch || "",
        ]);
        this.state.shipmentsPro = res.shipments || [];
    }

    openGroupShipmentModal(singlePoId = null) {
        const ids = singlePoId ? [singlePoId] : this.selectedOrderIds;
        if (!ids.length) return;
        this.state.groupShipmentModal = { order_ids: ids, shipment_id: "", carrier: "fedex", tracking_number: "", eta_monterrey: "" };
    }

    async submitGroupShipment() {
        const m = this.state.groupShipmentModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const newVals = m.shipment_id ? false : { carrier: m.carrier, tracking_number: m.tracking_number, eta_monterrey: m.eta_monterrey || false };
            const res = await this.orm.call("purchase.order", "action_gem_purchase_group_to_shipment", [m.order_ids, m.shipment_id ? Number(m.shipment_id) : false, newVals]);
            this.notification.add(_t("Agrupado en Guía %s.", res.shipment_name), { type: "success" });
            this.state.groupShipmentModal = null;
            this.state.selectedIds = {};
            await Promise.all([this.loadCockpit(), this.loadShipmentsPro()]);
        } finally {
            this.state.submitting = false;
        }
    }

    openShipmentCostEditor(s) {
        this.state.editingShipment = { ...s };
    }

    async saveShipmentCosts(applyProrate = false) {
        const m = this.state.editingShipment;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_save_shipment_costs", [m.id, m, !!applyProrate]);
            this.notification.add(applyProrate ? _t("Indirectos ($%s MXN) prorrateados.", res.total_indirect_mxn) : _t("Costos guardados."), { type: "success" });
            this.state.editingShipment = null;
            await this.loadShipmentsPro();
        } finally {
            this.state.submitting = false;
        }
    }

    async transitionShipment(s, st) {
        await this.orm.call("corpdiam.gem.shipment", "action_transition_shipment", [s.id, st]);
        this.notification.add(_t("Guía %s actualizada.", s.name), { type: "success" });
        await Promise.all([this.loadShipmentsPro(), this.loadCockpit()]);
    }

    // ---- Memos, RMAs, Bills, New PO ----
    async loadMemos(f = null) {
        if (f !== null) this.state.memoFilter = f;
        const res = await this.orm.call("corpdiam.vendor.memo", "action_purchase_memos_data", [{ filter: this.state.memoFilter }]);
        this.state.memos = Array.isArray(res) ? res : (res.memos || []);
    }

    async loadReturns(f = null) {
        if (f !== null) this.state.returnFilter = f;
        const res = await this.orm.call("corpdiam.vendor.return", "action_purchase_returns_data", [this.state.returnFilter]);
        this.state.returns = Array.isArray(res) ? res : (res.returns || []);
    }

    async loadVendorBills(f = null) {
        if (f !== null) this.state.billFilter = f;
        this.state.vendorBills = (await this.orm.call("purchase.order", "action_gem_purchase_vendor_bills", [this.state.billFilter])) || [];
    }

    openBillForm(id) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "account.move", res_id: id, views: [[false, "form"]], target: "current" });
    }

    // ---- Proveedores API (Toggle ON/OFF, Sync, Mapping) ----
    async loadApiProviders() {
        const res = await this.orm.call("corpdiam.supplier.feed.source", "action_get_api_providers_hub", []);
        this.state.apiProviders = res.providers || [];
        this.state.apiConnectors = res.connectors || [];
        this.state.apiGemKinds = res.gem_kinds || [];
        this.state.apiKpis = res.kpis || this.state.apiKpis;
    }

    async toggleApiProvider(prov) {
        const nextVal = !prov.active;
        try {
            await this.orm.call("corpdiam.supplier.feed.source", "action_toggle_api_provider", [prov.id, nextVal]);
            prov.active = nextVal;
            this.notification.add(
                nextVal ? _t("API %s encendida.", prov.name) : _t("API %s apagada.", prov.name),
                { type: nextVal ? "success" : "info" }
            );
            await this.loadApiProviders();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        }
    }

    async syncApiProvider(prov) {
        if (this.state.syncingApiId) return;
        this.state.syncingApiId = prov.id;
        try {
            const res = await this.orm.call("corpdiam.supplier.feed.source", "action_sync_api_provider", [prov.id]);
            if (res.ok) {
                this.notification.add(_t("%s sincronizado: %s piezas.", prov.name, res.count), { type: "success" });
            } else {
                this.notification.add(_t("Error en %s: %s", prov.name, res.error || "Sin detalle"), { type: "danger", sticky: true });
            }
            await this.loadApiProviders();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.syncingApiId = null;
        }
    }

    openApiProviderModal(prov = null) {
        this.state.apiTestPreview = null;
        if (prov) {
            this.state.apiProviderModal = {
                id: prov.id,
                name: prov.name || "",
                code: prov.code || "pldlive",
                active: !!prov.active,
                vendor_id: prov.vendor_id || "",
                gem_kind: prov.gem_kind || "diamond_lab",
                origin: prov.origin || "India",
                endpoint_url: prov.endpoint_url || "",
                api_token: "",
                has_token: !!prov.has_token,
                max_items: prov.max_items || 500,
                extra_config_json: prov.extra_config_json || "{}",
            };
        } else {
            this.state.apiProviderModal = {
                id: false,
                name: "",
                code: "pldlive",
                active: true,
                vendor_id: "",
                gem_kind: "diamond_lab",
                origin: "India",
                endpoint_url: "",
                api_token: "",
                has_token: false,
                max_items: 500,
                extra_config_json: "{\n  \"timeout\": 45\n}",
            };
        }
    }

    async saveApiProvider() {
        const m = this.state.apiProviderModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.supplier.feed.source", "action_save_api_provider", [m.id || false, m]);
            this.notification.add(_t("Proveedor API %s guardado.", res.name), { type: "success" });
            this.state.apiProviderModal = null;
            await this.loadApiProviders();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    async testApiMapping(sourceId) {
        if (!sourceId) return;
        this.state.apiTestPreview = { loading: true };
        try {
            const res = await this.orm.call("corpdiam.supplier.feed.source", "action_test_api_mapping", [sourceId]);
            this.state.apiTestPreview = res;
        } catch (err) {
            this.state.apiTestPreview = { ok: false, error: err.data?.message || err.message };
        }
    }

    // ---- Full Management: Memos, RMAs, Vendors, Batches ----
    openNewMemoModal() {
        const due = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);
        this.state.newMemoModal = { partner_id: "", memo_number: "", date_due: due, indirect_costs: "", notes: "" };
    }

    async submitNewMemo() {
        const m = this.state.newMemoModal;
        if (!m || !m.partner_id || this.state.submitting) {
            this.notification.add(_t("Selecciona un proveedor."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.memo", "action_purchase_create_memo", [{
                partner_id: Number(m.partner_id),
                memo_number: m.memo_number || "",
                date_due: m.date_due || false,
                indirect_costs: Number(m.indirect_costs || 0),
                notes: m.notes || "",
            }]);
            this.notification.add(_t("Nota de Consignación / Memo creada."), { type: "success" });
            this.state.newMemoModal = null;
            await this.loadMemos();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    openAddMemoLineModal(mm) {
        this.state.addMemoLineModal = { memo_id: mm.id, memo_name: mm.name, vendor_folio: "", stock_folio: "", description: "", cost_usd: "" };
    }

    async submitAddMemoLine() {
        const m = this.state.addMemoLineModal;
        if (!m || !m.description || this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.memo", "action_purchase_add_memo_line", [m.memo_id, {
                vendor_folio: m.vendor_folio || "",
                stock_folio: m.stock_folio || "",
                description: m.description,
                cost_usd: Number(m.cost_usd || 0),
            }]);
            this.notification.add(_t("Pieza agregada al Memo."), { type: "success" });
            this.state.addMemoLineModal = null;
            await this.loadMemos();
        } finally {
            this.state.submitting = false;
        }
    }

    async setMemoLineStatus(lineId, status) {
        await this.orm.call("corpdiam.vendor.memo", "action_purchase_memo_line_status", [lineId, status]);
        this.notification.add(_t("Estatus de pieza en Memo actualizado."), { type: "success" });
        await this.loadMemos();
    }

    async settleMemo(mm) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.memo", "action_purchase_memo_settle", [mm.id]);
            this.notification.add(_t("Corte y facturación generados para %s.", mm.name), { type: "success" });
            await Promise.all([this.loadMemos(), this.loadCockpit()]);
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    openNewRmaModal() {
        this.state.newRmaModal = { partner_id: "", lot_name: "", reason: "damaged", reason_detail: "" };
    }

    async submitNewRma() {
        const m = this.state.newRmaModal;
        if (!m || !m.partner_id || this.state.submitting) {
            this.notification.add(_t("Selecciona un proveedor."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.return", "action_purchase_create_return", [{
                partner_id: Number(m.partner_id),
                lot_name: m.lot_name || "",
                reason: m.reason || "damaged",
                reason_detail: m.reason_detail || "",
            }]);
            this.notification.add(_t("Devolución (RMA) creada."), { type: "success" });
            this.state.newRmaModal = null;
            await this.loadReturns();
        } catch (err) {
            this.notification.add(err.data?.message || err.message, { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    async rmaTransition(rm, actionName) {
        await this.orm.call("corpdiam.vendor.return", "action_purchase_return_transition", [rm.id, actionName]);
        this.notification.add(_t("RMA %s actualizada.", rm.name), { type: "success" });
        await this.loadReturns();
    }

    openNewVendorModal() {
        this.state.newVendorModal = { name: "", email: "", phone: "" };
    }

    async submitNewVendor() {
        const m = this.state.newVendorModal;
        if (!m || !m.name || this.state.submitting) {
            this.notification.add(_t("Escribe el nombre del proveedor."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            await this.orm.call("res.partner", "create", [{
                name: m.name.trim(),
                email: (m.email || "").trim(),
                phone: (m.phone || "").trim(),
                supplier_rank: 1,
                is_company: true,
            }]);
            this.notification.add(_t("Proveedor %s registrado.", m.name), { type: "success" });
            this.state.newVendorModal = null;
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async openVendorDetail(partnerId) {
        const res = await this.orm.call("purchase.order", "action_gem_purchase_vendor_detail", [partnerId]);
        this.state.detailVendor = res;
    }

    async batchGenerateExcel(bt) {
        const res = await this.orm.call("corpdiam.supplier.batch", "action_generate_excel", [[bt.id]]);
        if (res && res.url) window.open(res.url, "_blank");
        this.notification.add(_t("Excel generado para %s.", bt.name), { type: "success" });
    }

    async batchSendNow(bt) {
        await this.orm.call("corpdiam.supplier.batch", "action_send_batch", [[bt.id]]);
        this.notification.add(_t("Lote %s marcado como enviado.", bt.name), { type: "success" });
        await this.loadBatches();
    }

    openNewPoModal() {
        this.state.newPoModal = { partner_id: "", description: "", qty: 1, price_unit: "", partner_ref: "" };
    }

    async submitNewPo() {
        const m = this.state.newPoModal;
        if (!m || !m.partner_id || !m.description) {
            this.notification.add(_t("Selecciona proveedor y descripción."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_create_quick_po", [{
                partner_id: Number(m.partner_id),
                description: m.description,
                qty: Number(m.qty || 1),
                price_unit: Number(m.price_unit || 0),
                partner_ref: m.partner_ref || "",
            }]);
            this.notification.add(_t("Orden %s creada.", res.name), { type: "success" });
            this.state.newPoModal = null;
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async openReceptionModal(poId) {
        const res = await this.orm.call("purchase.order", "action_get_po_reception_lines", [poId]);
        this.state.receptionModal = res;
    }

    async submitReception() {
        const m = this.state.receptionModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const entries = (m.lines || []).map((l) => ({ move_id: l.move_id, lot_name: l.lot_name, qty_done: Number(l.qty_done || 1) }));
            await this.orm.call("purchase.order", "action_receive_po_batch", [m.po_id, entries]);
            this.notification.add(_t("Recepción completada para %s.", m.po_name), { type: "success" });
            this.state.receptionModal = null;
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }
}

registry.category("actions").add("corpdiam_gem_purchases.compras_app_action", ComprasProApp);
