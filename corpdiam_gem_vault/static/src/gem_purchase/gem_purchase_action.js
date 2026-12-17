/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class GemPurchaseCockpitAction extends Component {
    static template = "corpdiam_gem_vault.GemPurchaseCockpitAction";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            loading: false,
            submitting: false,
            activeTab: "pipeline", // pipeline | rfqs | memos | returns | sourcing | bills | vendors
            viewMode: "cards", // cards | table
            orders: [],
            cartRequests: [],
            cartFilterType: "all", // all | hold | quote
            cartFilterState: "requested", // all | requested | approved | converted | rejected
            approveCartModal: null, // { id, name, request_type, buyer_note, lines: [...] }
            rfqs: [],
            rfqSearch: "",
            memos: [],
            memoFilter: "open", // open | sold_pending | stale | all
            memoSearch: "",
            memoKpis: {
                active_memos: 0,
                consignment_pieces: 0,
                sold_unbilled_pieces: 0,
                sold_unbilled_amount: 0,
                stale_memos: 0,
            },
            returns: [],
            returnFilter: "open", // open | resolved | all
            returnKpis: { open_count: 0, shipped_count: 0, resolved_count: 0 },
            stages: [],
            kpis: {
                active_count: 0,
                pending_count: 0,
                in_transit_count: 0,
                total_active_amount: 0,
                unpaid_bills_count: 0,
            },
            vendors: [],
            allVendors: [],
            shipments: [],
            shipmentsPro: [],
            shipmentFilter: "active",
            shipmentSearch: "",
            editingShipment: null,
            sourcingQueue: [],
            sourcingOnlyApproved: true,
            sourcingVendorFilter: "",
            sourcingSelectedIds: [],
            consolidateModal: null,
            cartPoModal: null,
            selectedCartIds: [],
            cartVendorFilter: "",
            approveVendorQuery: "",
            approveVendorResults: [],
            consolidateVendorQuery: "",
            consolidateVendorResults: [],
            replacePoModal: null,
            quickBillModal: null,
            poReceptionModal: null,
            // Supplier Batches (ALTR / Feronia) + Morning Review (Phase 1)
            batchHub: { templates: [], batches: [], morning_review: [], owner_incidences: [], kpis: {} },
            batchSubTab: "batches", // "batches" | "morning"
            addBatchLineModal: null,
            verifyLineModal: null,
            importResponseBatchId: null,
            mediaUploadLineId: null,
            replaceLotQuery: "",
            replaceLotResults: [],
            replaceLocalResults: [],
            replaceApiResults: [],
            vendorBills: [],
            billFilter: "all", // all | unpaid | paid
            activeCompanyName: "",
            filters: {
                stage: "active",
                search: "",
                vendor_id: "",
                only_no_shipment: false,
                only_unpaid_bill: false,
            },
            selectedIds: {}, // { [poId]: true }
            bulkTargetStage: "sourcing",
            undoPayload: null,
            detailOrder: null,
            detailComment: "",
            vendorDetail: null,
            vendorTab: "summary",
            showShipmentModal: false,
            shipmentMode: "new",
            existingShipmentId: "",
            newShipment: {
                carrier: "fedex",
                tracking_number: "",
                origin_hub: "usa",
                eta_monterrey: "",
            },
            showNewPoModal: false,
            vendorQuery: "",
            vendorResults: [],
            selectedNewVendor: null,
            newPo: {
                kind: "diamond_nat",
                qty: 1,
                price_unit: 0,
                description: "",
                partner_ref: "",
                origin: "",
                confirm_now: true,
            },
            showNewVendorModal: false,
            newVendor: { name: "", email: "", phone: "" },
            // New Memo Modal
            showMemoModal: false,
            memoVendorQuery: "",
            memoVendorResults: [],
            selectedMemoVendor: null,
            memoUserQuery: "",
            memoUserResults: [],
            selectedMemoUser: null,
            newMemo: {
                memo_ref: "",
                term_days: 90,
                no_movement_alert_days: 30,
                indirect_cost_mxn: 0,
                indirect_cost_notes: "",
                first_vendor_folio: "",
                first_stock_folio: "",
                first_description: "",
                first_kind: "diamond_nat",
                first_carat: 0,
                first_cert_number: "",
                first_vendor_cost: 0,
            },
            // Add piece to existing Memo Modal
            addLineMemoId: null,
            newMemoLine: {
                vendor_folio: "",
                stock_folio: "",
                description: "",
                kind: "diamond_nat",
                carat: 0,
                cert_number: "",
                vendor_cost: 0,
            },
            // New Vendor Return (RMA) Modal
            showReturnModal: false,
            rmaVendorQuery: "",
            rmaVendorResults: [],
            selectedRmaVendor: null,
            rmaLotQuery: "",
            rmaLotResults: [],
            selectedRmaLot: null,
            newReturn: {
                reason: "defect",
                description: "",
                resolution_type: "pending",
            },
        });

        this._searchTimer = null;
        this._undoTimer = null;
        this._vendorTimer = null;

        onWillStart(async () => {
            const initTab = this.props.action?.params?.initial_tab;
            if (initTab) {
                this.state.activeTab = initTab;
            }
            await Promise.all([this.loadCockpit(), this.loadCartRequests()]);
            if (this.state.activeTab === "batches") {
                await this.loadBatchHub();
            } else if (this.state.activeTab === "shipments") {
                await this.loadShipmentsPro();
            }
        });
    }

    get selectedOrderIds() {
        return Object.keys(this.state.selectedIds)
            .filter((k) => this.state.selectedIds[k])
            .map((k) => parseInt(k, 10));
    }

    get selectedCount() {
        return this.selectedOrderIds.length;
    }

    async loadCockpit() {
        this.state.loading = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_cockpit_data", [
                { ...this.state.filters },
            ]);
            this.state.orders = res.orders || [];
            this.state.stages = res.stages || [];
            this.state.kpis = res.kpis || this.state.kpis;
            this.state.vendors = res.vendors || [];
            this.state.allVendors = res.all_vendors || [];
            this.state.shipments = res.shipments || [];
            this.state.activeCompanyName = res.active_company_name || "";
            if (this.state.detailOrder) {
                const updated = this.state.orders.find((o) => o.id === this.state.detailOrder.id);
                if (updated) this.state.detailOrder = updated;
            }
            if (this.state.activeTab === "sourcing") {
                await this.loadSourcingQueue();
            } else if (this.state.activeTab === "bills") {
                await this.loadVendorBills();
            } else if (this.state.activeTab === "rfqs") {
                await this.loadRfqs();
            } else if (this.state.activeTab === "memos") {
                await this.loadMemos();
            } else if (this.state.activeTab === "returns") {
                await this.loadReturns();
            }
        } finally {
            this.state.loading = false;
        }
    }

    async setActiveTab(tab) {
        this.state.activeTab = tab;
        if (tab === "sourcing") {
            await this.loadSourcingQueue();
        } else if (tab === "bills") {
            await this.loadVendorBills();
        } else if (tab === "rfqs") {
            await this.loadRfqs();
        } else if (tab === "memos") {
            await this.loadMemos();
        } else if (tab === "returns") {
            await this.loadReturns();
        } else if (tab === "cart_requests") {
            await this.loadCartRequests();
        } else if (tab === "shipments") {
            await this.loadShipmentsPro();
        }
    }

    // ---- RFQs (Cotizaciones a Proveedor) ----
    async loadRfqs() {
        this.state.rfqs = (await this.orm.call("purchase.order", "action_gem_purchase_rfq_list", [this.state.rfqSearch])) || [];
    }

    onRfqSearchInput(ev) {
        this.state.rfqSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadRfqs(), 240);
    }

    openNewRfqModal() {
        this.openNewPoModal();
        this.state.newPo.confirm_now = false;
    }

    async markRfqSent(rfq) {
        await this.orm.call("purchase.order", "action_gem_purchase_mark_rfq_sent", [rfq.id]);
        this.notification.add(_t("Cotización %s marcada como Enviada.", rfq.name), { type: "info" });
        await this.loadRfqs();
    }

    async confirmRfqToPo(rfq) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_confirm_rfq", [rfq.id]);
            this.notification.add(_t("Cotización %s convertida a Orden de Compra.", res.name), { type: "success" });
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async cancelRfq(rfq) {
        await this.orm.call("purchase.order", "action_gem_purchase_cancel_rfq", [rfq.id]);
        this.notification.add(_t("Cotización %s descartada.", rfq.name), { type: "warning" });
        await this.loadRfqs();
    }

    // ---- Consignación / Memo de Proveedores ----
    async loadMemos(filterOverride = null) {
        if (filterOverride !== null) this.state.memoFilter = filterOverride;
        const res = await this.orm.call("corpdiam.vendor.memo", "action_purchase_memos_data", [
            { state: this.state.memoFilter, search: this.state.memoSearch },
        ]);
        this.state.memos = res.memos || [];
        this.state.memoKpis = res.kpis || this.state.memoKpis;
    }

    onMemoSearchInput(ev) {
        this.state.memoSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadMemos(), 240);
    }

    openMemoModal() {
        this.state.showMemoModal = true;
        this.state.memoVendorQuery = "";
        this.state.memoVendorResults = [];
        this.state.selectedMemoVendor = null;
        this.state.memoUserQuery = "";
        this.state.memoUserResults = [];
        this.state.selectedMemoUser = null;
    }

    async searchMemoVendors(q) {
        this.state.memoUserResults = [];
        this.state.memoVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [q || ""])) || [];
    }

    onMemoVendorFocus() {
        if (!this.state.selectedMemoVendor) this.searchMemoVendors(this.state.memoVendorQuery);
    }

    onMemoVendorInput(ev) {
        this.state.memoVendorQuery = ev.target.value;
        this.state.selectedMemoVendor = null;
        this.searchMemoVendors(this.state.memoVendorQuery);
    }

    selectMemoVendor(v) {
        this.state.selectedMemoVendor = v;
        this.state.memoVendorQuery = v.name;
        this.state.memoVendorResults = [];
    }

    async searchMemoUsers(q) {
        this.state.memoVendorResults = [];
        this.state.memoUserResults = (await this.orm.call("corpdiam.vendor.memo", "action_purchase_search_users", [q || ""])) || [];
    }

    onMemoUserFocus() {
        if (!this.state.selectedMemoUser) this.searchMemoUsers(this.state.memoUserQuery);
    }

    onMemoUserInput(ev) {
        this.state.memoUserQuery = ev.target.value;
        this.state.selectedMemoUser = null;
        this.searchMemoUsers(this.state.memoUserQuery);
    }

    selectMemoUser(u) {
        this.state.selectedMemoUser = u;
        this.state.memoUserQuery = u.name;
        this.state.memoUserResults = [];
    }

    async createMemo() {
        if (!this.state.selectedMemoVendor || !this.state.newMemo.memo_ref.trim() || this.state.submitting) {
            this.notification.add(_t("Selecciona el proveedor de la lista y escribe la referencia de Nota de Memo."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.vendor.memo", "action_purchase_create_memo", [
                {
                    partner_id: this.state.selectedMemoVendor.id,
                    requester_id: this.state.selectedMemoUser ? this.state.selectedMemoUser.id : false,
                    ...this.state.newMemo,
                    activate_now: true,
                },
            ]);
            this.notification.add(_t("Memo %s creado correctamente.", res.name), { type: "success" });
            this.state.showMemoModal = false;
            Object.assign(this.state.newMemo, {
                memo_ref: "",
                indirect_cost_mxn: 0,
                indirect_cost_notes: "",
                first_vendor_folio: "",
                first_stock_folio: "",
                first_description: "",
                first_carat: 0,
                first_cert_number: "",
                first_vendor_cost: 0,
            });
            await this.loadMemos();
        } finally {
            this.state.submitting = false;
        }
    }

    openAddMemoLine(memoId) {
        this.state.addLineMemoId = memoId;
        Object.assign(this.state.newMemoLine, {
            vendor_folio: "",
            stock_folio: "",
            description: "",
            kind: "diamond_nat",
            carat: 0,
            cert_number: "",
            vendor_cost: 0,
        });
    }

    async confirmAddMemoLine() {
        if (!this.state.addLineMemoId || this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.memo", "action_purchase_add_memo_line", [
                this.state.addLineMemoId,
                { ...this.state.newMemoLine },
            ]);
            this.notification.add(_t("Pieza agregada a Consignación."), { type: "success" });
            this.state.addLineMemoId = null;
            await this.loadMemos();
        } finally {
            this.state.submitting = false;
        }
    }

    async setMemoLineStatus(lineId, newStatus) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.memo", "action_purchase_memo_line_status", [lineId, newStatus, ""]);
            this.notification.add(
                newStatus === "sold" ? _t("Pieza marcada como Vendida (lista para corte).") : _t("Pieza devuelta a proveedor."),
                { type: "success" }
            );
            await this.loadMemos();
        } finally {
            this.state.submitting = false;
        }
    }

    async settleMemo(memo) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.vendor.memo", "action_purchase_memo_settle", [memo.id]);
            this.notification.add(
                _t("Corte generado: %s (%s) lista para facturación de proveedor.", res.po_name, this.fmtMoney(res.amount_total)),
                { type: "success" }
            );
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    openMemoForm(memoId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "corpdiam.vendor.memo",
            res_id: memoId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    // ---- Devoluciones a Proveedor (RMA) ----
    async loadReturns(filterOverride = null) {
        if (filterOverride !== null) this.state.returnFilter = filterOverride;
        const res = await this.orm.call("corpdiam.vendor.return", "action_purchase_returns_data", [this.state.returnFilter]);
        this.state.returns = res.returns || [];
        this.state.returnKpis = res.kpis || this.state.returnKpis;
    }

    openReturnModal() {
        this.state.showReturnModal = true;
        this.state.rmaVendorQuery = "";
        this.state.rmaVendorResults = [];
        this.state.selectedRmaVendor = null;
        this.state.rmaLotQuery = "";
        this.state.rmaLotResults = [];
        this.state.selectedRmaLot = null;
    }

    async searchRmaVendors(q) {
        this.state.rmaLotResults = [];
        this.state.rmaVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [q || ""])) || [];
    }

    onRmaVendorFocus() {
        if (!this.state.selectedRmaVendor) this.searchRmaVendors(this.state.rmaVendorQuery);
    }

    onRmaVendorInput(ev) {
        this.state.rmaVendorQuery = ev.target.value;
        this.state.selectedRmaVendor = null;
        this.searchRmaVendors(this.state.rmaVendorQuery);
    }

    selectRmaVendor(v) {
        this.state.selectedRmaVendor = v;
        this.state.rmaVendorQuery = v.name;
        this.state.rmaVendorResults = [];
    }

    async searchRmaLots(q) {
        this.state.rmaVendorResults = [];
        this.state.rmaLotResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_lots", [q || ""])) || [];
    }

    onRmaLotFocus() {
        if (!this.state.selectedRmaLot) this.searchRmaLots(this.state.rmaLotQuery);
    }

    onRmaLotInput(ev) {
        this.state.rmaLotQuery = ev.target.value;
        this.state.selectedRmaLot = null;
        this.searchRmaLots(this.state.rmaLotQuery);
    }

    selectRmaLot(lotObj) {
        this.state.selectedRmaLot = lotObj;
        this.state.rmaLotQuery = lotObj.name + (lotObj.cert_number ? ` (${lotObj.cert_number})` : "");
        this.state.rmaLotResults = [];
    }

    async createVendorReturn() {
        if (!this.state.selectedRmaVendor || !this.state.newReturn.description.trim() || this.state.submitting) {
            this.notification.add(_t("Selecciona el proveedor de la lista y describe el defecto."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.vendor.return", "action_purchase_create_return", [
                {
                    partner_id: this.state.selectedRmaVendor.id,
                    lot_id: this.state.selectedRmaLot ? this.state.selectedRmaLot.id : false,
                    folio_ref: this.state.selectedRmaLot ? this.state.selectedRmaLot.name : "",
                    ...this.state.newReturn,
                },
            ]);
            this.notification.add(_t("Devolución %s registrada.", res.name), { type: "warning" });
            this.state.showReturnModal = false;
            Object.assign(this.state.newReturn, { reason: "defect", description: "", resolution_type: "pending" });
            await this.loadReturns();
        } finally {
            this.state.submitting = false;
        }
    }

    async returnTransition(rma, actionName) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.vendor.return", "action_purchase_return_transition", [rma.id, actionName, ""]);
            this.notification.add(_t("Devolución %s actualizada.", rma.name), { type: "success" });
            await this.loadReturns();
        } finally {
            this.state.submitting = false;
        }
    }

    openReturnForm(rmaId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "corpdiam.vendor.return",
            res_id: rmaId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    memoAlertBadge(st) {
        if (st === "overdue") return "text-bg-danger";
        if (st === "due_soon" || st === "stale_30d") return "text-bg-warning";
        return "text-bg-success";
    }

    memoLineBadge(st) {
        if (st === "invoiced") return "text-bg-success";
        if (st === "sold") return "text-bg-primary";
        if (st === "returned") return "text-bg-secondary";
        return "text-bg-info";
    }

    async loadSourcingQueue() {
        this.state.sourcingQueue = (await this.orm.call(
            "purchase.order",
            "action_gem_purchase_sourcing_queue",
            [!!this.state.sourcingOnlyApproved, this.state.sourcingVendorFilter || ""]
        )) || [];
        this.state.sourcingSelectedIds = [];
    }

    toggleSourcingSelect(lineId) {
        const idx = this.state.sourcingSelectedIds.indexOf(lineId);
        if (idx >= 0) this.state.sourcingSelectedIds.splice(idx, 1);
        else this.state.sourcingSelectedIds.push(lineId);
    }

    isSourcingSelected(lineId) {
        return this.state.sourcingSelectedIds.includes(lineId);
    }

    async openConsolidateModal() {
        if (this.state.sourcingSelectedIds.length === 0) return;
        const firstLine = this.state.sourcingQueue.find((x) => x.sale_line_id === this.state.sourcingSelectedIds[0]);
        this.state.consolidateModal = {
            sale_line_ids: [...this.state.sourcingSelectedIds],
            vendor_id: firstLine && firstLine.supplier_id ? firstLine.supplier_id : false,
            vendor_name: firstLine && firstLine.supplier_id ? firstLine.supplier_name : "",
            note: "",
        };
        this.state.consolidateVendorQuery = this.state.consolidateModal.vendor_name || "";
        this.state.consolidateVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [""])) || [];
    }

    async searchConsolidateVendors(ev) {
        const q = ev.target.value || "";
        this.state.consolidateVendorQuery = q;
        this.state.consolidateVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [q])) || [];
    }

    pickConsolidateVendor(v) {
        if (!this.state.consolidateModal) return;
        this.state.consolidateModal.vendor_id = v.id;
        this.state.consolidateModal.vendor_name = v.name;
        this.state.consolidateVendorQuery = v.name;
        this.state.consolidateVendorResults = [];
    }



    get filteredCartRequests() {
        const q = (this.state.cartVendorFilter || "").trim().toLowerCase();
        if (!q) return this.state.cartRequests || [];
        return (this.state.cartRequests || []).filter((c) => {
            const sup = (c.supplier_name || "").toLowerCase();
            const name = (c.name || "").toLowerCase();
            const partner = (c.partner_name || "").toLowerCase();
            return sup.includes(q) || name.includes(q) || partner.includes(q);
        });
    }

    toggleCartSelect(cartId) {
        const idx = this.state.selectedCartIds.indexOf(cartId);
        if (idx >= 0) this.state.selectedCartIds.splice(idx, 1);
        else this.state.selectedCartIds.push(cartId);
    }

    isCartSelected(cartId) {
        return this.state.selectedCartIds.includes(cartId);
    }

    async searchApproveVendors(ev) {
        const q = ev.target.value || "";
        this.state.approveVendorQuery = q;
        this.state.approveVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [q])) || [];
    }

    pickApproveVendor(v) {
        if (!this.state.approveCartModal) return;
        this.state.approveCartModal.supplier_id = v.id;
        this.state.approveCartModal.supplier_name = v.name;
        this.state.approveVendorQuery = v.name;
        this.state.approveVendorResults = [];
    }

    async openConsolidateCartsModal() {
        if (this.state.selectedCartIds.length === 0) return;
        const first = (this.state.cartRequests || []).find((c) => c.id === this.state.selectedCartIds[0]);
        this.state.cartPoModal = {
            cart_ids: [...this.state.selectedCartIds],
            cart_id: false,
            cart_name: `${this.state.selectedCartIds.length} carritos`,
            sale_order_name: (this.state.cartRequests || [])
                .filter((c) => this.state.selectedCartIds.includes(c.id))
                .map((c) => c.sale_order_name || c.name)
                .join(", "),
            vendor_id: first && first.supplier_id ? first.supplier_id : false,
            vendor_name: first && first.supplier_name ? first.supplier_name : "",
        };
        this.state.consolidateVendorQuery = this.state.cartPoModal.vendor_name || "";
        this.state.consolidateVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [""])) || [];
    }

    async openCartPoModal(cart) {
        this.state.cartPoModal = {
            cart_id: cart.id,
            cart_name: cart.name,
            sale_order_name: cart.sale_order_name || "",
            vendor_id: cart.supplier_id || false,
            vendor_name: cart.supplier_name || "",
        };
        this.state.consolidateVendorQuery = cart.supplier_name || "";
        this.state.consolidateVendorResults = (await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [""])) || [];
    }

    pickCartPoVendor(v) {
        if (!this.state.cartPoModal) return;
        this.state.cartPoModal.vendor_id = v.id;
        this.state.cartPoModal.vendor_name = v.name;
        this.state.consolidateVendorQuery = v.name;
        this.state.consolidateVendorResults = [];
    }

    async confirmCartToPo() {
        const m = this.state.cartPoModal;
        if (!m || this.state.submitting) return;
        if (!m.vendor_id) {
            this.notification.add(_t("Selecciona un proveedor para generar la Orden de Compra."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            let res;
            if (m.cart_ids && m.cart_ids.length > 0) {
                res = await this.orm.call("corpdiam.gem.cart.request", "action_create_consolidated_po_from_carts", [m.cart_ids, m.vendor_id, ""]);
                this.notification.add(_t("OC Consolidada %s creada con %s pieza(s) de %s carritos.", res.po_name, res.line_count, res.cart_count), { type: "success" });
                this.state.selectedCartIds = [];
            } else {
                res = await this.orm.call("corpdiam.gem.cart.request", "action_create_po_from_cart", [[m.cart_id], m.vendor_id]);
                this.notification.add(_t("Orden de Compra %s generada desde %s.", res.po_name, m.cart_name), { type: "success" });
            }
            this.state.cartPoModal = null;
            await Promise.all([this.loadCartRequests(), this.loadSourcingQueue(), this.loadCockpit()]);
        } finally {
            this.state.submitting = false;
        }
    }

    async confirmConsolidatePo() {
        const m = this.state.consolidateModal;
        if (!m || this.state.submitting) return;
        if (!m.vendor_id) {
            this.notification.add(_t("Selecciona un proveedor para consolidar la Orden de Compra."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call(
                "purchase.order",
                "action_create_consolidated_po_from_queue",
                [m.sale_line_ids, m.vendor_id, m.note || ""]
            );
            this.notification.add(
                _t("OC Consolidada %s creada con %s pieza(s).", res.po_name, res.line_count),
                { type: "success" }
            );
            this.state.consolidateModal = null;
            this.state.sourcingSelectedIds = [];
            await Promise.all([this.loadSourcingQueue(), this.loadCockpit()]);
        } finally {
            this.state.submitting = false;
        }
    }

    exportCartToExcel(cart) {
        const headers = ["Folio Carrito", "Folio Pieza", "SKU Proveedor", "Certificado", "Lab", "Forma", "Quilates", "Color", "Claridad", "Medidas", "Origen", "Cantidad", "Costo USD", "Precio MXN", "Disponible"];
        const rows = (cart.lines || []).map((l) => [
            cart.name || "",
            l.lot_name || "",
            l.supplier_sku || "",
            l.cert_number || "",
            l.lab || "",
            l.shape || "",
            l.carat || "",
            l.color || "",
            l.clarity || "",
            l.measurements || "",
            l.origin || "",
            l.qty || 1,
            l.cost_usd || 0,
            l.effective_price_mxn || 0,
            l.supplier_available ? "SI" : "NO",
        ]);
        const esc = (v) => '"' + String(v ?? "").replace(/"/g, '""') + '"';
        const csv = "\uFEFF" + [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
        const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${cart.name || "carrito"}.csv`;
        a.click();
        URL.revokeObjectURL(url);
    }



    async loadBatchHub() {
        const res = await this.orm.call("corpdiam.supplier.batch", "action_get_batch_hub_data", []);
        this.state.batchHub = res || { templates: [], batches: [], morning_review: [], owner_incidences: [], kpis: {} };
    }

    openBatchTemplatesConfig() {
        this.action.doAction("corpdiam_gem_purchases.action_corpdiam_supplier_batch_templates");
    }

    openAddBatchLineModal(templateId = null, eventName = "") {
        const tmpls = this.state.batchHub.templates || [];
        const tid = templateId || (tmpls[0] ? tmpls[0].id : false);
        this.state.addBatchLineModal = {
            template_id: tid ? String(tid) : "",
            event_name: eventName || "",
            line_type: "purchase",
            folio: "",
            specs_text: "",
            cert_number: "",
            stock_number: "",
            supplier_design_folio: "",
            gold_color: "",
            size_spec: "",
            customizations: "",
            cost_usd: 0,
            hold_expiry_requested: "48h",
            media_request_kind: "both",
            priority: "normal",
            availability_state: "verified",
            owner_supplier_name: "",
            owner_supplier_contact: "",
        };
    }

    async submitAddBatchLine() {
        const m = this.state.addBatchLineModal;
        if (!m || this.state.submitting) return;
        if (!m.template_id || !(m.folio || "").trim()) {
            this.notification.add(_t("Selecciona plantilla e ingresa el Folio de Venta / Solicitud."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const batchId = await this.orm.call("corpdiam.supplier.batch", "get_or_create_open_batch", [
                Number(m.template_id),
                m.event_name || "",
            ]);
            const bid = Array.isArray(batchId) ? batchId[0] : (batchId.id || batchId);
            await this.orm.call("corpdiam.supplier.batch", "action_add_line", [[bid], {
                line_type: m.line_type,
                folio: m.folio,
                specs_text: m.specs_text,
                cert_number: m.cert_number,
                stock_number: m.stock_number,
                supplier_design_folio: m.supplier_design_folio,
                gold_color: m.gold_color,
                size_spec: m.size_spec,
                customizations: m.customizations,
                cost_usd: Number(m.cost_usd || 0),
                hold_expiry_requested: m.hold_expiry_requested,
                media_request_kind: m.media_request_kind,
                priority: m.priority,
                availability_state: m.availability_state,
                owner_supplier_name: m.owner_supplier_name,
                owner_supplier_contact: m.owner_supplier_contact,
            }]);
            this.notification.add(_t("Línea %s agregada al lote.", m.folio), { type: "success" });
            this.state.addBatchLineModal = null;
            await this.loadBatchHub();
        } finally {
            this.state.submitting = false;
        }
    }

    async removeBatchLine(batch, ln) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.supplier.batch", "action_remove_line", [[batch.id], ln.id]);
            this.notification.add(_t("Línea %s retirada del lote.", ln.folio), { type: "info" });
            await this.loadBatchHub();
        } finally {
            this.state.submitting = false;
        }
    }

    openVerifyLineModal(ln) {
        this.state.verifyLineModal = {
            line_id: ln.id,
            folio: ln.folio,
            availability_state: "verified",
            owner_supplier_name: ln.owner_supplier_name || "",
            owner_supplier_contact: ln.owner_supplier_contact || "",
            note: "",
        };
    }

    async submitVerifyLine() {
        const m = this.state.verifyLineModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.supplier.batch.line", "action_verify_availability", [
                [m.line_id],
                m.availability_state,
                m.owner_supplier_name || "",
                m.owner_supplier_contact || "",
                m.note || "",
            ]);
            this.notification.add(_t("Disponibilidad actualizada para %s.", m.folio), { type: "success" });
            this.state.verifyLineModal = null;
            await this.loadBatchHub();
        } finally {
            this.state.submitting = false;
        }
    }

    async generateBatchExcel(batch) {
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.supplier.batch", "action_generate_excel", [[batch.id]]);
            await this.loadBatchHub();
            const updated = (this.state.batchHub.batches || []).find((b) => b.id === batch.id);
            if (updated && updated.excel_url) {
                window.open(updated.excel_url, "_blank");
            }
        } finally {
            this.state.submitting = false;
        }
    }

    async sendBatchNow(batch) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.supplier.batch", "action_send_batch", [[batch.id], true]);
            this.notification.add(
                _t("Lote %s enviado (%s)%s.", res.batch_name, res.attachment_name, res.email_sent ? " + correo enviado" : ""),
                { type: "success" }
            );
            await this.loadBatchHub();
        } finally {
            this.state.submitting = false;
        }
    }

    async copyBatchNotionText(batch) {
        try {
            await navigator.clipboard.writeText(batch.notion_text || "");
            this.notification.add(_t("Formato Notion de %s copiado al portapapeles.", batch.name), { type: "success" });
        } catch {
            this.notification.add(_t("No se pudo copiar automáticamente."), { type: "warning" });
        }
    }

    onImportResponseFile(batchId, ev) {
        const file = ev.target.files && ev.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = async () => {
            this.state.submitting = true;
            try {
                const res = await this.orm.call("corpdiam.supplier.batch", "action_import_supplier_response", [
                    [batchId],
                    reader.result || "",
                    file.name,
                ]);
                this.notification.add(_t("Respuesta cruzada por folio: %s línea(s) actualizadas.", res.updated), { type: "success" });
                await this.loadBatchHub();
            } finally {
                this.state.submitting = false;
            }
        };
        reader.readAsDataURL(file);
    }

    onAttachMediaFile(lineId, ev) {
        const file = ev.target.files && ev.target.files[0];
        if (!file) return;
        const reader = new FileReader();
        reader.onload = async () => {
            this.state.submitting = true;
            try {
                await this.orm.call("corpdiam.supplier.batch.line", "action_attach_media_response", [
                    [lineId],
                    file.name,
                    reader.result || "",
                    "",
                ]);
                this.notification.add(_t("Foto/Video %s adjuntado y visible para la vendedora.", file.name), { type: "success" });
                await this.loadBatchHub();
            } finally {
                this.state.submitting = false;
            }
        };
        reader.readAsDataURL(file);
    }

    batchRespBadge(st) {
        if (st === "ordered" || st === "hold_accepted" || st === "media_sent") return "text-bg-success";
        if (st === "replacement_required" || st === "hold_rejected") return "text-bg-danger";
        if (st === "no_response") return "text-bg-warning";
        return "text-bg-secondary";
    }

    async openPoReceptionModal(poId) {
        const res = await this.orm.call("purchase.order", "action_get_po_reception_lines", [poId]);
        if (!res.picking_id || (res.lines || []).length === 0) {
            this.notification.add(_t("La OC %s no tiene recepciones pendientes (confirma la OC primero o ya fue recibida).", res.po_name || ""), { type: "warning" });
            return;
        }
        this.state.poReceptionModal = {
            po_id: res.po_id,
            po_name: res.po_name,
            picking_name: res.picking_name,
            lines: res.lines,
        };
    }

    async confirmPoBatchReception() {
        const m = this.state.poReceptionModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const entries = (m.lines || []).map((l) => ({
                move_id: l.move_id,
                qty: Number(l.qty || 1),
                cert_number: (l.cert_number || "").trim(),
                location_text: (l.location_text || "Caja Fuerte").trim(),
            }));
            const res = await this.orm.call("purchase.order", "action_receive_po_batch", [m.po_id, entries]);
            this.notification.add(
                _t("Recepción masiva %s validada. Folios creados: %s", res.picking_name, (res.created_lots || []).join(", ")),
                { type: "success" }
            );
            this.state.poReceptionModal = null;
            this.state.detailOrder = null;
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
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

    async confirmPoFromCockpit(order) {
        if (!order || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_confirm_po", [order.id]);
            this.notification.add(res.message || _t("Orden de compra confirmada."), { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || _t("No se pudo confirmar la orden."), { type: "danger", sticky: true });
        } finally {
            this.state.submitting = false;
        }
    }

    openQuickBillModal(order) {
        const today = new Date().toISOString().slice(0, 10);
        this.state.quickBillModal = {
            po_id: order.id,
            po_name: order.name,
            vendor_ref: order.partner_ref || "",
            invoice_date: today,
            indirect_iva: "",
            indirect_freight: "",
        };
    }

    async submitQuickBillModal() {
        const m = this.state.quickBillModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_create_bill", [
                m.po_id,
                m.vendor_ref || "",
                m.invoice_date || false,
                Number(m.indirect_iva || 0),
                Number(m.indirect_freight || 0),
            ]);
            this.notification.add(_t("Factura borrador creada (%s) para %s.", res.bill_name, m.po_name), { type: "success" });
            this.state.quickBillModal = null;
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || _t("Error al crear factura."), { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    async setOrderCurrency(order, currencyCode) {
        if (!order || order.currency_name === currencyCode) return;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_set_currency", [order.id, currencyCode]);
            order.currency_name = res.currency_name;
            order.amount_total = res.amount_total;
            this.notification.add(_t("Moneda de %s actualizada a %s (sin IVA).", order.name, res.currency_name), { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || _t("No se pudo cambiar la moneda."), { type: "danger" });
        }
    }

    async requestFinanceException(order) {
        if (!order || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_request_finance_exception", [order.id]);
            this.notification.add(res.message || _t("Excepción enviada a Finanzas."), { type: "success" });
            await this.loadCockpit();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || _t("No se pudo enviar la solicitud."), { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    onSelectApproveVendor(ev) {
        if (!this.state.approveCartModal) return;
        const val = ev.target.value;
        const vid = val ? Number(val) : false;
        this.state.approveCartModal.supplier_id = vid;
        const found = (this.state.allVendors || []).find((v) => v.id === vid);
        this.state.approveCartModal.supplier_name = found ? found.name : "";
    }

    async openReplacePoLineModal(ln) {
        this.state.replacePoModal = {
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
                gem_kind: ln.gem_kind || "diamond_lab",
                shape: "",
                carat: "",
                color: "",
                clarity: "",
                cut: "",
                polish: "",
                symmetry: "",
                fluorescence: "",
                length_mm: "",
                width_mm: "",
                depth_mm: "",
                table_pct: "",
                depth_pct: "",
                lab: "igi",
                cert_number: "",
                vendor_name: this.state.detailOrder?.partner_name || "",
                origin: "India",
                cost_usd: ln.price_unit || "",
                notes: "",
            },
        };
        this.state.replaceLotQuery = "";
        this.state.replaceLocalResults = [];
        this.state.replaceApiResults = [];
    }

    async proceedReplaceStep2() {
        const m = this.state.replacePoModal;
        if (!m) return;
        m.step = "pick";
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
        const q = ev.target.value || "";
        this.state.replaceLotQuery = q;
        await this._fetchReplaceCandidates(q);
    }

    pickReplaceCandidate(item) {
        if (!this.state.replacePoModal) return;
        if (item.source === "api") {
            this.state.replacePoModal.new_feed_id = item.feed_id;
            this.state.replacePoModal.new_lot_id = false;
            this.state.replacePoModal.new_lot_name = `${item.shape} ${item.carat || ""}ct ${item.color} ${item.clarity} (${item.provider} · $${item.price_usd})`;
        } else {
            this.state.replacePoModal.new_lot_id = item.id;
            this.state.replacePoModal.new_feed_id = false;
            this.state.replacePoModal.new_lot_name = `${item.name} (${item.shape} ${item.carat || ""}ct ${item.color} ${item.clarity})`;
        }
    }

    _getReplaceReasonText() {
        const m = this.state.replacePoModal;
        if (!m) return "";
        if (m.reason_code === "other") return m.custom_reason || "Otro motivo";
        const found = this.replaceReasons.find((r) => r.code === m.reason_code);
        return found ? found.label : "Reemplazo acordado con proveedor";
    }

    async confirmReplacePoLine() {
        const m = this.state.replacePoModal;
        if (!m || this.state.submitting) return;
        const reasonTxt = this._getReplaceReasonText();
        this.state.submitting = true;
        try {
            let res;
            if (m.tab === "manual") {
                res = await this.orm.call(
                    "purchase.order",
                    "action_replace_po_line_gem_manual",
                    [m.po_line_id, m.manual, reasonTxt]
                );
            } else {
                if (!m.new_lot_id && !m.new_feed_id) {
                    this.notification.add(_t("Selecciona una pieza del catálogo o cambia a la pestaña Manual."), { type: "warning" });
                    return;
                }
                res = await this.orm.call(
                    "purchase.order",
                    "action_replace_po_line_gem",
                    [m.po_line_id, m.new_lot_id || false, reasonTxt, m.new_feed_id || false]
                );
            }
            this.notification.add(_t("Pieza reemplazada en %s (%s → %s).", res.po_name, res.old_lot, res.new_lot), { type: "success" });
            this.state.replacePoModal = null;
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async loadShipmentsPro(filterOverride = null) {
        if (filterOverride !== null) this.state.shipmentFilter = filterOverride;
        const res = await this.orm.call("corpdiam.gem.shipment", "action_get_shipments_pro", [
            this.state.shipmentFilter || "active",
            this.state.shipmentSearch || "",
        ]);
        this.state.shipmentsPro = res.shipments || [];
    }

    openShipmentCostEditor(s) {
        this.state.editingShipment = {
            id: s.id,
            name: s.name,
            tracking_number: s.tracking_number || "",
            eta_monterrey: s.eta_monterrey || "",
            exchange_rate: s.exchange_rate || 20.0,
            cost_wire_usd: s.cost_wire_usd || 0,
            cost_shipping_usd: s.cost_shipping_usd || 0,
            cost_transport_usd: s.cost_transport_usd || 0,
            cost_logistics_usd: s.cost_logistics_usd || 0,
            cost_strategy_usd: s.cost_strategy_usd || 0,
            cost_iva_mxn: s.cost_iva_mxn || 0,
            cost_other_mxn: s.cost_other_mxn || 0,
            split_method: s.split_method || "value",
            notes: s.notes || "",
            allocations: s.allocations || [],
            indirect_applied: !!s.indirect_applied,
        };
    }

    async saveShipmentCosts(applyProrate = false) {
        const m = this.state.editingShipment;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_save_shipment_costs", [
                m.id,
                m,
                !!applyProrate,
            ]);
            this.notification.add(
                applyProrate
                    ? _t("Costos indirectos ($%s MXN) prorrateados en %s.", res.total_indirect_mxn, res.name)
                    : _t("Costos indirectos guardados en %s ($%s MXN).", res.name, res.total_indirect_mxn),
                { type: "success" }
            );
            this.state.editingShipment = null;
            await this.loadShipmentsPro();
        } catch (err) {
            this.notification.add(err.data?.message || err.message || _t("Error guardando costos."), { type: "danger" });
        } finally {
            this.state.submitting = false;
        }
    }

    async transitionShipment(s, targetState) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.shipment", "action_transition_shipment", [s.id, targetState]);
            this.notification.add(_t("Guía %s actualizada.", s.name), { type: "success" });
            await this.loadShipmentsPro();
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    async loadVendorBills(filterOverride = null) {
        if (filterOverride !== null) this.state.billFilter = filterOverride;
        this.state.vendorBills = (await this.orm.call("purchase.order", "action_gem_purchase_vendor_bills", [this.state.billFilter])) || [];
    }

    openNewPoFromSourcing(item) {
        this.openNewPoModal();
        Object.assign(this.state.newPo, {
            kind: item.kind || "diamond_nat",
            qty: item.qty || 1,
            price_unit: 0,
            description: item.description || item.product_name,
            origin: item.sale_order_name || "",
            confirm_now: true,
        });
    }

    async setCommitmentDate(order, ev) {
        await this.orm.call("purchase.order", "action_gem_purchase_set_commitment", [order.id, ev.target.value || ""]);
        this.notification.add(_t("Fecha compromiso actualizada en %s.", order.name), { type: "success" });
        await this.loadCockpit();
    }

    async toggleRequisition(order) {
        await this.orm.call("purchase.order", "action_gem_purchase_toggle_requisition", [order.id]);
        await this.loadCockpit();
    }

    async toggleReplacement(order) {
        await this.orm.call("purchase.order", "action_gem_purchase_mark_replacement", [order.id, "Marcada desde Centro de Compras"]);
        await this.loadCockpit();
    }

    async updateLineCost(line, ev) {
        const val = parseFloat(ev.target.value);
        if (Number.isNaN(val) || val < 0) return;
        await this.orm.call("purchase.order", "action_gem_purchase_update_line_cost", [line.id, val]);
        this.notification.add(_t("Costo actualizado."), { type: "success" });
        await this.loadCockpit();
    }

    async postDetailComment() {
        if (!this.state.detailOrder || !this.state.detailComment.trim()) return;
        await this.orm.call("purchase.order", "action_gem_purchase_post_comment", [
            this.state.detailOrder.id,
            this.state.detailComment,
        ]);
        this.state.detailComment = "";
        this.notification.add(_t("Comentario registrado en la orden."), { type: "success" });
    }

    async createQuickVendor() {
        if (!this.state.newVendor.name.trim() || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_create_vendor", [
                this.state.newVendor.name,
                this.state.newVendor.email,
                this.state.newVendor.phone,
            ]);
            this.notification.add(_t("Proveedor %s creado.", res.name), { type: "success" });
            this.state.showNewVendorModal = false;
            this.state.newVendor = { name: "", email: "", phone: "" };
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    setStageFilter(stageCode) {
        this.state.filters.stage = stageCode;
        this.loadCockpit();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadCockpit(), 240);
    }

    onFilterChange() {
        this.loadCockpit();
    }

    resetFilters() {
        Object.assign(this.state.filters, {
            stage: "active",
            search: "",
            vendor_id: "",
            only_no_shipment: false,
            only_unpaid_bill: false,
        });
        this.loadCockpit();
    }

    toggleSelectOrder(poId) {
        if (this.state.selectedIds[poId]) {
            delete this.state.selectedIds[poId];
        } else {
            this.state.selectedIds[poId] = true;
        }
    }

    isOrderSelected(poId) {
        return Boolean(this.state.selectedIds[poId]);
    }

    clearSelection() {
        this.state.selectedIds = {};
    }

    _showUndoToast(prevEntries, message) {
        if (!prevEntries || !prevEntries.length) return;
        this.state.undoPayload = { prevEntries, message };
        clearTimeout(this._undoTimer);
        this._undoTimer = setTimeout(() => {
            this.state.undoPayload = null;
        }, 6500);
    }

    async undoLastAdvance() {
        if (!this.state.undoPayload) return;
        const payload = this.state.undoPayload;
        this.state.undoPayload = null;
        clearTimeout(this._undoTimer);
        await this.orm.call("purchase.order", "action_gem_purchase_undo_stage", [payload.prevEntries]);
        this.notification.add(_t("Cambio deshecho correctamente."), { type: "info" });
        await this.loadCockpit();
    }

    async quickAdvance(order) {
        if (!order.next_stage || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_advance_stage", [
                [order.id],
                order.next_stage,
            ]);
            if (res.skipped_no_vendor) {
                this.notification.add(
                    _t("Asigna un proveedor antes de pasar joyería/melee a En Producción."),
                    { type: "warning" }
                );
            } else if (res.updated) {
                this._showUndoToast(
                    res.prev_entries,
                    `${order.name} → ${order.next_stage_label}`
                );
                await this.loadCockpit();
            }
        } finally {
            this.state.submitting = false;
        }
    }

    async advanceToStage(order, targetStage) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_advance_stage", [
                [order.id],
                targetStage,
            ]);
            if (res.updated) {
                const stObj = this.state.stages.find((s) => s.code === targetStage);
                this._showUndoToast(res.prev_entries, `${order.name} → ${stObj ? stObj.label : targetStage}`);
                await this.loadCockpit();
            }
        } finally {
            this.state.submitting = false;
        }
    }

    async bulkAdvance(useTargetStage = false) {
        const ids = this.selectedOrderIds;
        if (!ids.length || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_advance_stage", [
                ids,
                useTargetStage ? this.state.bulkTargetStage : false,
            ]);
            if (res.skipped_no_vendor) {
                this.notification.add(
                    _t("%s orden(es) requieren proveedor antes de pasar a Producción.", res.skipped_no_vendor),
                    { type: "warning" }
                );
            }
            if (res.updated) {
                this._showUndoToast(res.prev_entries, `${res.updated} orden(es) actualizadas`);
                this.clearSelection();
                await this.loadCockpit();
            }
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Group to Shipment Modal ----
    openShipmentModal(singleOrderId = null) {
        if (singleOrderId) {
            this.state.selectedIds = { [singleOrderId]: true };
        }
        if (this.selectedCount === 0) return;
        this.state.shipmentMode = this.state.shipments.length > 0 ? "existing" : "new";
        if (this.state.shipments.length > 0 && !this.state.existingShipmentId) {
            this.state.existingShipmentId = String(this.state.shipments[0].id);
        }
        this.state.showShipmentModal = true;
    }

    async confirmGroupToShipment() {
        const ids = this.selectedOrderIds;
        if (!ids.length || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const shipId = this.state.shipmentMode === "existing" && this.state.existingShipmentId
                ? parseInt(this.state.existingShipmentId, 10)
                : false;
            const res = await this.orm.call("purchase.order", "action_gem_purchase_group_to_shipment", [
                ids,
                shipId,
                shipId ? false : { ...this.state.newShipment },
            ]);
            this.notification.add(
                _t("%s orden(es) agrupadas en la Guía %s.", res.grouped_count, res.shipment_name),
                { type: "success" }
            );
            this.state.showShipmentModal = false;
            this.clearSelection();
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Quick New PO Modal ----
    openNewPoModal() {
        this.state.showNewPoModal = true;
        this.state.vendorQuery = "";
        this.state.selectedNewVendor = null;
        this.searchVendors("");
    }

    onVendorQueryInput(ev) {
        this.state.vendorQuery = ev.target.value;
        this.state.selectedNewVendor = null;
        clearTimeout(this._vendorTimer);
        this._vendorTimer = setTimeout(() => this.searchVendors(this.state.vendorQuery), 200);
    }

    async searchVendors(query) {
        const res = await this.orm.call("purchase.order", "action_gem_purchase_search_vendors", [query || ""]);
        this.state.vendorResults = res || [];
    }

    selectNewVendor(v) {
        this.state.selectedNewVendor = v;
        this.state.vendorQuery = v.name;
        this.state.vendorResults = [];
    }

    async createQuickPo() {
        if (!this.state.selectedNewVendor || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("purchase.order", "action_gem_purchase_create_quick_po", [
                {
                    ...this.state.newPo,
                    partner_id: this.state.selectedNewVendor.id,
                },
            ]);
            this.notification.add(_t("Orden de Compra %s creada.", res.order_name), { type: "success" });
            this.state.showNewPoModal = false;
            Object.assign(this.state.newPo, {
                kind: "diamond_nat",
                qty: 1,
                price_unit: 0,
                description: "",
                partner_ref: "",
                origin: "",
                confirm_now: true,
            });
            await this.loadCockpit();
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Vendor Scorecard Drawer ----
    async openVendorDetail(partnerId) {
        if (!partnerId) return;
        const res = await this.orm.call("purchase.order", "action_gem_purchase_vendor_detail", [partnerId]);
        this.state.vendorDetail = res;
        this.state.vendorTab = "summary";
    }

    closeVendorDetail() {
        this.state.vendorDetail = null;
    }

    // ---- Odoo Navigation Shortcuts ----
    openPoForm(poId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "purchase.order",
            res_id: poId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openBillForm(billId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "account.move",
            res_id: billId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    get pendingCartRequestsCount() {
        return (this.state.cartRequests || []).filter((c) => c.state === "requested" || c.state === "requested_supplier").length;
    }

    async loadCartRequests() {
        const typeArg = this.state.cartFilterType === "all" ? null : this.state.cartFilterType;
        const stateArg = this.state.cartFilterState === "all" ? null : this.state.cartFilterState;
        const res = await this.orm.call(
            "corpdiam.gem.cart.request",
            "get_purchases_cart_requests",
            [typeArg, stateArg, 80]
        );
        this.state.cartRequests = res || [];
    }

    async setCartFilter(typeVal, stateVal) {
        if (typeVal !== undefined) this.state.cartFilterType = typeVal;
        if (stateVal !== undefined) this.state.cartFilterState = stateVal;
        await this.loadCartRequests();
    }

    async copyCartSupplierText(cart) {
        try {
            await navigator.clipboard.writeText(cart.copy_text || "");
            this.notification.add(_t("Texto de %s copiado listo para pegar en WhatsApp.", cart.name), {
                type: "success",
            });
        } catch {
            this.notification.add(_t("No se pudo copiar automáticamente al portapapeles."), {
                type: "warning",
            });
        }
    }

    openApproveCartModal(cart) {
        this.state.approveCartModal = {
            id: cart.id,
            name: cart.name,
            request_type: cart.request_type,
            buyer_note: cart.buyer_note || "",
            supplier_id: cart.supplier_id || false,
            supplier_name: cart.supplier_name || "",
            expiry_hours: 48,
            lines: (cart.lines || []).map((l) => ({
                id: l.id,
                lot_name: l.lot_name,
                supplier_sku: l.supplier_sku,
                cert_number: l.cert_number,
                shape: l.shape,
                carat: l.carat,
                color: l.color,
                clarity: l.clarity,
                old_price_mxn: l.old_price_mxn || 0,
                new_price_mxn: l.new_price_mxn > 0 ? l.new_price_mxn : (l.old_price_mxn || 0),
                cost_usd: l.cost_usd || 0,
                supplier_available: l.supplier_available !== false,
                supplier_reject_reason: l.supplier_reject_reason || "",
                note: l.note || "",
            })),
        };
    }

    async submitApproveCartModal() {
        const m = this.state.approveCartModal;
        if (!m || this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call(
                "corpdiam.gem.cart.request",
                "action_approve_by_supplier",
                [
                    [m.id],
                    m.lines.map((l) => ({
                        id: l.id,
                        supplier_available: !!l.supplier_available,
                        supplier_reject_reason: l.supplier_reject_reason || "",
                        new_price_mxn: Number(l.new_price_mxn || 0),
                        cost_usd: Number(l.cost_usd || 0),
                        note: l.note || "",
                    })),
                    m.buyer_note || "",
                    m.supplier_id || false,
                    Number(m.expiry_hours ?? 48),
                ]
            );
            this.notification.add(_t("Carrito %s aprobado y precios enviados a la vendedora.", m.name), {
                type: "success",
            });
            this.state.approveCartModal = null;
            await this.loadCartRequests();
        } finally {
            this.state.submitting = false;
        }
    }

    async markCartRequestedSupplier(cart) {
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.cart.request", "action_mark_requested_supplier", [[cart.id]]);
            this.notification.add(_t("Carrito %s marcado como Solicitado a Proveedor.", cart.name), { type: "info" });
            await this.loadCartRequests();
        } finally {
            this.state.submitting = false;
        }
    }

    async rejectCartRequest(cart) {
        const reason = window.prompt(`Motivo de rechazo / sin disponibilidad para ${cart.name}:`, "Sin disponibilidad con proveedor");
        if (reason === null) return;
        await this.orm.call("corpdiam.gem.cart.request", "action_reject_cart", [[cart.id], reason]);
        this.notification.add(_t("Carrito %s marcado como rechazado.", cart.name), { type: "warning" });
        await this.loadCartRequests();
    }

    cartStateBadge(st) {
        if (st === "approved") return "text-bg-success";
        if (st === "requested_supplier") return "text-bg-info";
        if (st === "converted") return "text-bg-primary";
        if (st === "rejected" || st === "cancelled") return "text-bg-danger";
        return "text-bg-warning";
    }

    openShipmentsKanban() {
        this.action.doAction("corpdiam_gem_vault.action_corpdiam_gem_shipment");
    }

    openPosReception() {
        this.action.doAction("corpdiam_gem_vault.action_corpdiam_gem_reception_client");
    }

    fmtMoney(val, currency = "MXN") {
        return new Intl.NumberFormat("es-MX", {
            style: "currency",
            currency: currency === "USD" ? "USD" : "MXN",
            maximumFractionDigits: 0,
        }).format(Number(val || 0));
    }

    stageBadgeClass(st) {
        if (st === "received") return "text-bg-success";
        if (st === "lpe" || st === "customs" || st === "in_transit" || st === "shipped") return "text-bg-info";
        if (st === "production" || st === "requested" || st === "invoiced") return "text-bg-primary";
        return "text-bg-warning";
    }
}

registry.category("actions").add("corpdiam_gem_vault.purchase_cockpit_action", GemPurchaseCockpitAction);
