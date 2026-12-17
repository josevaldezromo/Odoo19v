/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class LogisticsCenterAction extends Component {
    static template = "corpdiam_logistics.LogisticsCenterAction";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        const defaultTab = this.props?.action?.context?.default_tab || "active";
        this.state = useState({
            loading: false,
            submitting: false,
            standaloneDashboards: defaultTab === "dashboards",
            activeTab: defaultTab, // bills | active | laredo | pedimentos | incidents | dashboards
            shipments: [],
            incidents: [],
            loans: [],
            bills: [],
            billFilter: "no_tracking", // no_tracking | paid_no_tracking | all
            billSearch: "",
            assignBill: null,
            assignForm: { carrier: "fedex", tracking_number: "", origin_type: "usa_laredo", entry_type: "normal", eta_laredo: "", eta_monterrey: "" },
            laredoDeliveries: [],
            laredoDate: new Date().toISOString().slice(0, 10),
            holds: [],
            holdFilter: "active",
            handovers: [],
            dashboards: null,
            receiveGuide: null,
            receiveItems: {},
            outboundShipments: [],
            outboundFilter: "active",
            outboundSearch: "",
            outboundKpis: { active_count: 0, shipped_count: 0, delivered_count: 0, total_cost_mxn: 0 },
            vaultMovements: [],
            vaultFilter: "out",
            vaultKpis: { out_count: 0, warn_count: 0, returned_count: 0 },
            pedimentos: [],
            pedimentoSearch: "",
            loanFilter: "active", // active | out | draft | closed | all
            loanSearch: "",
            loanKpis: {
                draft_count: 0,
                out_count: 0,
                warning_count: 0,
                danger_count: 0,
                certs_in_vault: 0,
            },
            kpis: {
                active_count: 0,
                in_transit_count: 0,
                customs_count: 0,
                lpe_count: 0,
                open_incidents: 0,
                total_indirect_mxn: 0,
                active_loans: 0,
                overdue_loans: 0,
                outbound_active: 0,
                vault_out: 0,
                no_tracking_bills: 0,
                delayed_count: 0,
                active_holds: 0,
                pending_handovers: 0,
            },
            activeCompanyName: "",
            filters: {
                stage: "active",
                search: "",
            },
            selectedShipIds: {},
            // Modals
            showNewShipModal: false,
            newShip: {
                carrier: "fedex",
                tracking_number: "",
                origin_hub: "usa",
                eta_monterrey: "",
                exchange_rate: 20.0,
                cost_wire_usd: 0,
                cost_shipping_usd: 0,
                cost_transport_usd: 0,
                cost_logistics_usd: 0,
                cost_strategy_usd: 0,
                cost_other_mxn: 0,
                is_direct_client: false,
                is_external: false,
                notes: "",
            },
            showIncidentModal: false,
            newIncident: {
                shipment_id: "",
                incident_type: "missing_piece",
                severity: "high",
                description: "",
            },
            splitShipment: null,
            splitLotIds: {},
            splitNewTracking: "",
            // New Loan Modal
            showLoanModal: false,
            lotQuery: "",
            lotResults: [],
            selectedLoanLot: null,
            partnerQuery: "",
            partnerResults: [],
            selectedLoanPartner: null,
            loanUserQuery: "",
            loanUserResults: [],
            selectedLoanUser: null,
            newLoan: {
                certificate_vault_location: "Caja de Certificados — Bóveda",
                alert_warn_days: 7,
                alert_danger_days: 15,
                authorize_now: true,
                notes: "",
            },
            // New Outbound Client Shipment Modal
            showOutboundModal: false,
            obSoQuery: "",
            obSoResults: [],
            selectedObSo: null,
            obPartnerQuery: "",
            obPartnerResults: [],
            selectedObPartner: null,
            newOutbound: {
                carrier: "fedex",
                tracking_number: "",
                shipping_cost_mxn: 0,
                insured_value_mxn: 0,
                destination_city: "",
                ship_now: true,
                notes: "",
            },
            // New Vault Security Movement Modal (NS-)
            showVaultModal: false,
            vaultLotQuery: "",
            vaultLotResults: [],
            selectedVaultLots: [],
            vaultUserQuery: "",
            vaultUserResults: [],
            selectedVaultUser: null,
            newVaultMov: {
                reason: "show_client",
                notes: "",
            },
            // New Pedimento Modal
            showPedimentoModal: false,
            newPedimento: {
                name: "",
                customs_office: "AICM",
                shipment_id: "",
                igi_amount_mxn: 0,
                iva_amount_mxn: 0,
                dta_amount_mxn: 0,
                broker_fee_mxn: 0,
                notes: "",
            },
        });

        this._searchTimer = null;

        onWillStart(async () => {
            await this.loadData();
        });
    }

    get selectedShipIdList() {
        return Object.keys(this.state.selectedShipIds)
            .filter((k) => this.state.selectedShipIds[k])
            .map((k) => parseInt(k, 10));
    }

    async loadData() {
        this.state.loading = true;
        try {
            const stageParam = this.state.activeTab === "history" ? "history" : this.state.filters.stage;
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_cockpit_data", [
                { stage: stageParam, search: this.state.filters.search },
            ]);
            this.state.shipments = res.shipments || [];
            this.state.incidents = res.incidents || [];
            this.state.kpis = res.kpis || this.state.kpis;
            this.state.activeCompanyName = res.active_company_name || "";
            if (this.state.activeTab === "loans") {
                await this.loadLoans();
            } else if (this.state.activeTab === "bills") {
                await this.loadBills();
            } else if (this.state.activeTab === "laredo") {
                await this.loadLaredo();
            } else if (this.state.activeTab === "holds") {
                await this.loadHolds();
            } else if (this.state.activeTab === "outbound") {
                await this.loadOutbound();
            } else if (this.state.activeTab === "vault") {
                await this.loadVaultMovements();
                await this.loadHandovers();
            } else if (this.state.activeTab === "pedimentos") {
                await this.loadPedimentos();
            } else if (this.state.activeTab === "dashboards") {
                await this.loadDashboards();
            }
        } finally {
            this.state.loading = false;
        }
    }

    // ---- Sin Tracking / Facturas de Proveedor (2.1 & 2.2) ----
    async loadBills(filterOverride = null) {
        if (filterOverride !== null) this.state.billFilter = filterOverride;
        this.state.bills = (await this.orm.call("corpdiam.gem.shipment", "action_logistics_bills_data", [
            this.state.billFilter,
            this.state.billSearch,
        ])) || [];
    }

    onBillSearchInput(ev) {
        this.state.billSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadBills(), 240);
    }

    openAssignBillModal(bill, entryType = "normal") {
        this.state.assignBill = bill;
        Object.assign(this.state.assignForm, {
            carrier: "fedex",
            tracking_number: "",
            origin_type: "usa_laredo",
            entry_type: entryType,
            eta_laredo: "",
            eta_monterrey: "",
        });
    }

    async confirmAssignBillTracking() {
        if (!this.state.assignBill || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_assign_bill_tracking", [
                this.state.assignBill.id,
                { ...this.state.assignForm },
            ]);
            this.notification.add(_t("Guía %s creada y compras movidas a En Tránsito.", res.name), { type: "success" });
            this.state.assignBill = null;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    // ---- Guía: Siguiente Entrega, Batch Receive MTY, PDFs ----
    async moveNextDelivery(ship) {
        await this.orm.call("corpdiam.gem.shipment", "action_logistics_move_next_delivery", [ship.id, "late_at_pobox"]);
        this.notification.add(_t("Guía %s movida a la siguiente entrega MTY.", ship.name), { type: "info" });
        await this.loadData();
    }

    openReceiveGuideModal(ship) {
        this.state.receiveGuide = ship;
        const map = {};
        for (const lt of ship.lots || []) {
            map[lt.id] = { lot_id: lt.id, status: "ok", cert_number: lt.cert_number || "", incident_note: "" };
        }
        this.state.receiveItems = map;
    }

    async confirmReceiveGuideBatch() {
        if (!this.state.receiveGuide || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const items = Object.values(this.state.receiveItems);
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_receive_guide_batch", [
                this.state.receiveGuide.id,
                items,
            ]);
            this.notification.add(
                _t("Guía recibida: %s OK, %s incidencias. Entregas internas: %s", res.ok_count, res.incident_count, (res.handovers || []).join(", ") || "—"),
                { type: "success" }
            );
            this.state.receiveGuide = null;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    printDoubleLabelsPdf(shipId) {
        window.open(`/report/pdf/corpdiam_logistics.report_shipment_double_labels_doc/${shipId}`, "_blank");
    }

    printDicexPacketPdf(shipId) {
        window.open(`/report/pdf/corpdiam_logistics.report_dicex_packet_doc/${shipId}`, "_blank");
    }

    // ---- Entregas Laredo (1.5% + Mínimo por Empresa) ----
    async loadLaredo() {
        this.state.laredoDeliveries = (await this.orm.call("corpdiam.laredo.delivery", "action_laredo_deliveries_data", [])) || [];
    }

    async generateLaredoForDate() {
        if (!this.state.laredoDate || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.laredo.delivery", "action_laredo_generate_for_date", [this.state.laredoDate, 200.0, 150.0, 1.5]);
            this.notification.add(_t("Entrega Laredo %s calculada ($%s USD total).", res.name, res.total_transport_usd), { type: "success" });
            await this.loadLaredo();
        } finally {
            this.state.submitting = false;
        }
    }

    async laredoTransition(rec, actionName) {
        await this.orm.call("corpdiam.laredo.delivery", "action_laredo_transition", [rec.id, actionName]);
        this.notification.add(_t("Entrega Laredo %s actualizada.", rec.name), { type: "success" });
        await this.loadLaredo();
    }

    // ---- Holds (10 días + Traspaso) ----
    async loadHolds(filterOverride = null) {
        if (filterOverride !== null) this.state.holdFilter = filterOverride;
        this.state.holds = (await this.orm.call("corpdiam.gem.hold", "action_holds_data", [this.state.holdFilter])) || [];
    }

    async holdTransition(hold, actionName) {
        await this.orm.call("corpdiam.gem.hold", "action_hold_transition", [hold.id, actionName, false]);
        this.notification.add(_t("Hold %s actualizado.", hold.name), { type: "success" });
        await this.loadData();
    }

    openHoldForm(holdId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "corpdiam.gem.hold", res_id: holdId, views: [[false, "form"]], target: "current" });
    }

    // ---- Entregas Internas (Vale / Brenda / Seguridad) ----
    async loadHandovers() {
        this.state.handovers = (await this.orm.call("corpdiam.internal.handover", "action_handovers_data", ["pending"])) || [];
    }

    async confirmHandover(ho) {
        await this.orm.call("corpdiam.internal.handover", "action_confirm_handover_rpc", [ho.id]);
        this.notification.add(_t("Entrega interna %s confirmada.", ho.name), { type: "success" });
        await this.loadData();
    }

    // ---- Dashboards KPIs (10 Logística + 10 Inventario) ----
    async loadDashboards() {
        this.state.dashboards = await this.orm.call("corpdiam.gem.shipment", "action_logistics_dashboards_data", []);
    }

    // ---- Print Loan Memo Agreement PDF ----
    printLoanAgreementPdf(loanId) {
        window.open(`/report/pdf/corpdiam_logistics.report_gem_loan_agreement_doc/${loanId}`, "_blank");
    }

    // ---- Outbound Client Shipments ----
    async loadOutbound(filterOverride = null) {
        if (filterOverride !== null) this.state.outboundFilter = filterOverride;
        const res = await this.orm.call("corpdiam.client.shipment", "action_client_shipments_data", [
            this.state.outboundFilter,
            this.state.outboundSearch,
        ]);
        this.state.outboundShipments = res.shipments || [];
        this.state.outboundKpis = res.kpis || this.state.outboundKpis;
    }

    onOutboundSearchInput(ev) {
        this.state.outboundSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadOutbound(), 240);
    }

    openOutboundModal() {
        this.state.showOutboundModal = true;
        this.state.obSoQuery = "";
        this.state.obSoResults = [];
        this.state.selectedObSo = null;
        this.state.obPartnerQuery = "";
        this.state.obPartnerResults = [];
        this.state.selectedObPartner = null;
    }

    async searchObSales(q) {
        this.state.obPartnerResults = [];
        this.state.obSoResults = (await this.orm.call("corpdiam.client.shipment", "action_search_sale_orders", [q || ""])) || [];
    }

    onObSoFocus() { if (!this.state.selectedObSo) this.searchObSales(this.state.obSoQuery); }
    onObSoInput(ev) { this.state.obSoQuery = ev.target.value; this.state.selectedObSo = null; this.searchObSales(this.state.obSoQuery); }
    selectObSo(so) {
        this.state.selectedObSo = so;
        this.state.obSoQuery = `${so.name} — ${so.partner_name}`;
        this.state.obSoResults = [];
        this.state.selectedObPartner = { id: so.partner_id, name: so.partner_name };
        this.state.obPartnerQuery = so.partner_name;
    }

    async searchObPartners(q) {
        this.state.obSoResults = [];
        this.state.obPartnerResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_partners", [q || ""])) || [];
    }

    onObPartnerFocus() { if (!this.state.selectedObPartner) this.searchObPartners(this.state.obPartnerQuery); }
    onObPartnerInput(ev) { this.state.obPartnerQuery = ev.target.value; this.state.selectedObPartner = null; this.searchObPartners(this.state.obPartnerQuery); }
    selectObPartner(p) { this.state.selectedObPartner = p; this.state.obPartnerQuery = p.name; this.state.obPartnerResults = []; }

    async createOutboundShipment() {
        if (!this.state.selectedObPartner && !this.state.selectedObSo) {
            this.notification.add(_t("Selecciona la orden de venta o el cliente."), { type: "warning" });
            return;
        }
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.client.shipment", "action_create_client_shipment", [
                {
                    sale_order_id: this.state.selectedObSo ? this.state.selectedObSo.id : false,
                    partner_id: this.state.selectedObPartner ? this.state.selectedObPartner.id : false,
                    ...this.state.newOutbound,
                },
            ]);
            this.notification.add(_t("Envío a cliente %s registrado.", res.name), { type: "success" });
            this.state.showOutboundModal = false;
            Object.assign(this.state.newOutbound, { tracking_number: "", shipping_cost_mxn: 0, insured_value_mxn: 0, destination_city: "", notes: "" });
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async outboundTransition(ob, actionName) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.client.shipment", "action_client_shipment_transition", [ob.id, actionName, ""]);
            this.notification.add(_t("Envío %s actualizado.", ob.name), { type: "success" });
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    openOutboundForm(obId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "corpdiam.client.shipment", res_id: obId, views: [[false, "form"]], target: "current" });
    }

    // ---- Vault Security Movements (NS-) ----
    async loadVaultMovements(filterOverride = null) {
        if (filterOverride !== null) this.state.vaultFilter = filterOverride;
        const res = await this.orm.call("corpdiam.vault.movement", "action_vault_movements_data", [this.state.vaultFilter]);
        this.state.vaultMovements = res.movements || [];
        this.state.vaultKpis = res.kpis || this.state.vaultKpis;
    }

    openVaultModal() {
        this.state.showVaultModal = true;
        this.state.vaultLotQuery = "";
        this.state.vaultLotResults = [];
        this.state.selectedVaultLots = [];
        this.state.vaultUserQuery = "";
        this.state.vaultUserResults = [];
        this.state.selectedVaultUser = null;
    }

    async searchVaultLots(q) {
        this.state.vaultUserResults = [];
        this.state.vaultLotResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_lots", [q || ""])) || [];
    }

    onVaultLotFocus() { this.searchVaultLots(this.state.vaultLotQuery); }
    onVaultLotInput(ev) { this.state.vaultLotQuery = ev.target.value; this.searchVaultLots(this.state.vaultLotQuery); }
    addVaultLot(lotObj) {
        if (!this.state.selectedVaultLots.some((l) => l.id === lotObj.id)) {
            this.state.selectedVaultLots.push(lotObj);
        }
        this.state.vaultLotQuery = "";
        this.state.vaultLotResults = [];
    }
    removeVaultLot(lotId) {
        this.state.selectedVaultLots = this.state.selectedVaultLots.filter((l) => l.id !== lotId);
    }

    async searchVaultUsers(q) {
        this.state.vaultLotResults = [];
        this.state.vaultUserResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_users", [q || ""])) || [];
    }
    onVaultUserFocus() { if (!this.state.selectedVaultUser) this.searchVaultUsers(this.state.vaultUserQuery); }
    onVaultUserInput(ev) { this.state.vaultUserQuery = ev.target.value; this.state.selectedVaultUser = null; this.searchVaultUsers(this.state.vaultUserQuery); }
    selectVaultUser(u) { this.state.selectedVaultUser = u; this.state.vaultUserQuery = u.name; this.state.vaultUserResults = []; }

    async createVaultMovement() {
        if (!this.state.selectedVaultLots.length || !this.state.selectedVaultUser || this.state.submitting) {
            this.notification.add(_t("Selecciona al menos una pieza y la persona que retira."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.vault.movement", "action_create_vault_movement", [
                {
                    lot_ids: this.state.selectedVaultLots.map((l) => l.id),
                    person_user_id: this.state.selectedVaultUser.id,
                    ...this.state.newVaultMov,
                },
            ]);
            this.notification.add(_t("Salida de bóveda %s registrada.", res.name), { type: "success" });
            this.state.showVaultModal = false;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async confirmVaultReturn(mov) {
        await this.orm.call("corpdiam.vault.movement", "action_vault_movement_return", [mov.id, ""]);
        this.notification.add(_t("Regreso a bóveda %s confirmado.", mov.name), { type: "success" });
        await this.loadData();
    }

    async reportVaultMissing(mov) {
        await this.orm.call("corpdiam.vault.movement", "action_vault_movement_incident", [mov.id, "Reportado desde Kiosco Seguridad"]);
        this.notification.add(_t("Incidencia crítica generada para %s.", mov.name), { type: "danger" });
        await this.loadData();
    }

    openVaultForm(movId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "corpdiam.vault.movement", res_id: movId, views: [[false, "form"]], target: "current" });
    }

    // ---- Pedimentos SAT ----
    async loadPedimentos() {
        this.state.pedimentos = (await this.orm.call("corpdiam.customs.pedimento", "action_pedimentos_data", [this.state.pedimentoSearch])) || [];
    }

    onPedimentoSearchInput(ev) {
        this.state.pedimentoSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadPedimentos(), 240);
    }

    async createPedimento() {
        if (!this.state.newPedimento.name.trim() || this.state.submitting) {
            this.notification.add(_t("Captura el número de Pedimento SAT."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.customs.pedimento", "action_create_pedimento", [{ ...this.state.newPedimento }]);
            this.notification.add(_t("Pedimento %s registrado.", res.name), { type: "success" });
            this.state.showPedimentoModal = false;
            Object.assign(this.state.newPedimento, { name: "", igi_amount_mxn: 0, iva_amount_mxn: 0, dta_amount_mxn: 0, broker_fee_mxn: 0, notes: "" });
            await this.loadPedimentos();
        } finally {
            this.state.submitting = false;
        }
    }

    async validatePedimento(ped) {
        await this.orm.call("corpdiam.customs.pedimento", "action_pedimento_validate", [ped.id]);
        this.notification.add(_t("Pedimento %s validado SAT.", ped.name), { type: "success" });
        await this.loadPedimentos();
    }

    openPedimentoForm(pedId) {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "corpdiam.customs.pedimento", res_id: pedId, views: [[false, "form"]], target: "current" });
    }

    async loadLoans() {
        const res = await this.orm.call("corpdiam.gem.loan", "action_logistics_loans_data", [
            { state: this.state.loanFilter, search: this.state.loanSearch },
        ]);
        this.state.loans = res.loans || [];
        this.state.loanKpis = res.kpis || this.state.loanKpis;
    }

    setLoanFilter(st) {
        this.state.loanFilter = st;
        this.loadLoans();
    }

    onLoanSearchInput(ev) {
        this.state.loanSearch = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadLoans(), 240);
    }

    openLoanModal() {
        this.state.showLoanModal = true;
        this.state.lotQuery = "";
        this.state.lotResults = [];
        this.state.selectedLoanLot = null;
        this.state.partnerQuery = "";
        this.state.partnerResults = [];
        this.state.selectedLoanPartner = null;
        this.state.loanUserQuery = "";
        this.state.loanUserResults = [];
        this.state.selectedLoanUser = null;
    }

    async searchLoanLots(q) {
        this.state.partnerResults = [];
        this.state.loanUserResults = [];
        this.state.lotResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_lots", [q || ""])) || [];
    }

    async searchLoanPartners(q) {
        this.state.lotResults = [];
        this.state.loanUserResults = [];
        this.state.partnerResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_partners", [q || ""])) || [];
    }

    async searchLoanUsers(q) {
        this.state.lotResults = [];
        this.state.partnerResults = [];
        this.state.loanUserResults = (await this.orm.call("corpdiam.gem.loan", "action_logistics_search_users", [q || ""])) || [];
    }

    onLoanLotFocus() {
        if (!this.state.selectedLoanLot) {
            this.searchLoanLots(this.state.lotQuery);
        }
    }

    onLoanPartnerFocus() {
        if (!this.state.selectedLoanPartner) {
            this.searchLoanPartners(this.state.partnerQuery);
        }
    }

    onLoanUserFocus() {
        if (!this.state.selectedLoanUser) {
            this.searchLoanUsers(this.state.loanUserQuery);
        }
    }

    onLoanLotInput(ev) {
        this.state.lotQuery = ev.target.value;
        this.state.selectedLoanLot = null;
        this.searchLoanLots(this.state.lotQuery);
    }

    onLoanPartnerInput(ev) {
        this.state.partnerQuery = ev.target.value;
        this.state.selectedLoanPartner = null;
        this.searchLoanPartners(this.state.partnerQuery);
    }

    onLoanUserInput(ev) {
        this.state.loanUserQuery = ev.target.value;
        this.state.selectedLoanUser = null;
        this.searchLoanUsers(this.state.loanUserQuery);
    }

    selectLoanUser(uObj) {
        this.state.selectedLoanUser = uObj;
        this.state.loanUserQuery = uObj.name;
        this.state.loanUserResults = [];
    }

    selectLoanLot(lotObj) {
        this.state.selectedLoanLot = lotObj;
        this.state.lotQuery = lotObj.name + (lotObj.cert_number ? ` (${lotObj.cert_number})` : "");
        this.state.lotResults = [];
    }

    selectLoanPartner(pObj) {
        this.state.selectedLoanPartner = pObj;
        this.state.partnerQuery = pObj.name;
        this.state.partnerResults = [];
    }

    async createLoan() {
        if (!this.state.selectedLoanLot || !this.state.selectedLoanPartner || this.state.submitting) {
            this.notification.add(_t("Selecciona la pieza y el cliente."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.loan", "action_logistics_create_loan", [
                {
                    lot_id: this.state.selectedLoanLot.id,
                    partner_id: this.state.selectedLoanPartner.id,
                    salesperson_id: this.state.selectedLoanUser ? this.state.selectedLoanUser.id : false,
                    ...this.state.newLoan,
                },
            ]);
            this.notification.add(_t("Préstamo %s registrado (certificado retenido en bóveda).", res.name), { type: "success" });
            this.state.showLoanModal = false;
            this.state.activeTab = "loans";
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async loanTransition(loan, actionName) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.loan", "action_logistics_loan_transition", [loan.id, actionName, ""]);
            const msgMap = {
                out: _t("Salida de %s validada por Seguridad (certificado en bóveda).", res.name),
                return: _t("Pieza de %s devuelta a bóveda.", res.name),
                sell: _t("Préstamo %s convertido a venta %s (certificado liberado).", res.name, res.sale_order_name),
                cancel: _t("Préstamo %s cancelado.", res.name),
            };
            this.notification.add(msgMap[actionName] || _t("Préstamo actualizado."), { type: "success" });
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    openLoanForm(loanId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "corpdiam.gem.loan",
            res_id: loanId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    loanAlertBadge(lvl) {
        if (lvl === "danger") return "text-bg-danger";
        if (lvl === "warning") return "text-bg-warning";
        return "text-bg-success";
    }

    setTab(tab) {
        this.state.activeTab = tab;
        if (tab === "active" && this.state.filters.stage === "history") {
            this.state.filters.stage = "active";
        }
        this.loadData();
    }

    setStageFilter(st) {
        this.state.filters.stage = st;
        this.loadData();
    }

    onSearchInput(ev) {
        this.state.filters.search = ev.target.value;
        clearTimeout(this._searchTimer);
        this._searchTimer = setTimeout(() => this.loadData(), 240);
    }

    toggleSelectShip(sid) {
        if (this.state.selectedShipIds[sid]) delete this.state.selectedShipIds[sid];
        else this.state.selectedShipIds[sid] = true;
    }

    isShipSelected(sid) {
        return Boolean(this.state.selectedShipIds[sid]);
    }

    async advanceShipment(ship) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.shipment", "action_logistics_advance_shipment", [ship.id]);
            this.notification.add(_t("Guía %s avanzada a %s.", ship.name, ship.next_state_label), { type: "success" });
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async applyIndirects(ship) {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            await this.orm.call("corpdiam.gem.shipment", "action_apply_indirect_costs", [[ship.id]]);
            this.notification.add(_t("Costos indirectos prorrateados en %s.", ship.name), { type: "success" });
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async toggleFlag(ship, flagName) {
        await this.orm.call("corpdiam.gem.shipment", "action_logistics_toggle_flag", [ship.id, flagName]);
        await this.loadData();
    }

    async mergeSelectedShipments() {
        const ids = this.selectedShipIdList;
        if (ids.length < 2 || this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_merge_shipments", [ids]);
            this.notification.add(_t("Guías consolidadas en %s (%s).", res.primary_name, res.merged), { type: "success" });
            this.state.selectedShipIds = {};
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    openSplitModal(ship) {
        this.state.splitShipment = ship;
        this.state.splitLotIds = {};
        this.state.splitNewTracking = "";
    }

    toggleSplitLot(lotId) {
        if (this.state.splitLotIds[lotId]) delete this.state.splitLotIds[lotId];
        else this.state.splitLotIds[lotId] = true;
    }

    async confirmSplitShipment() {
        if (!this.state.splitShipment || this.state.submitting) return;
        const lotIds = Object.keys(this.state.splitLotIds).filter((k) => this.state.splitLotIds[k]).map((k) => parseInt(k, 10));
        if (!lotIds.length) {
            this.notification.add(_t("Selecciona al menos una pieza para separar."), { type: "warning" });
            return;
        }
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_split_shipment", [
                this.state.splitShipment.id,
                lotIds,
                this.state.splitNewTracking,
            ]);
            this.notification.add(_t("Nueva guía creada por separación: %s.", res.new_shipment_name), { type: "success" });
            this.state.splitShipment = null;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async createShipment() {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_quick_create_shipment", [
                { ...this.state.newShip },
            ]);
            this.notification.add(_t("Guía %s creada.", res.name), { type: "success" });
            this.state.showNewShipModal = false;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    openIncidentModal(shipmentId = "") {
        this.state.newIncident = {
            shipment_id: shipmentId ? String(shipmentId) : "",
            incident_type: "missing_piece",
            severity: "high",
            description: "",
        };
        this.state.showIncidentModal = true;
    }

    async createIncident() {
        if (this.state.submitting) return;
        this.state.submitting = true;
        try {
            const res = await this.orm.call("corpdiam.gem.shipment", "action_logistics_create_incident", [
                { ...this.state.newIncident },
            ]);
            this.notification.add(_t("Incidencia %s registrada.", res.name), { type: "warning" });
            this.state.showIncidentModal = false;
            await this.loadData();
        } finally {
            this.state.submitting = false;
        }
    }

    async resolveIncident(inc) {
        await this.orm.call("corpdiam.gem.shipment", "action_logistics_resolve_incident", [inc.id, "Resuelta desde Centro de Logística"]);
        this.notification.add(_t("Incidencia %s cerrada.", inc.name), { type: "success" });
        await this.loadData();
    }

    openPosForShipment(ship) {
        this.action.doAction({
            type: "ir.actions.client",
            tag: "corpdiam_gem_vault.reception_action",
            name: _t("Recepción POS — %s", ship.name),
            context: { active_shipment_id: ship.id },
        });
    }

    openShipmentForm(shipId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "corpdiam.gem.shipment",
            res_id: shipId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openPosStandalone() {
        this.action.doAction("corpdiam_logistics.action_corpdiam_logistics_pos_reception");
    }

    fmtMoney(val) {
        return new Intl.NumberFormat("es-MX", {
            style: "currency",
            currency: "MXN",
            maximumFractionDigits: 0,
        }).format(Number(val || 0));
    }

    stageBadgeClass(st) {
        if (st === "received") return "text-bg-success";
        if (st === "lpe") return "text-bg-warning";
        if (st === "customs" || st === "in_transit") return "text-bg-info";
        return "text-bg-secondary";
    }

    sevBadgeClass(sev) {
        if (sev === "critical") return "text-bg-danger";
        if (sev === "high") return "text-bg-warning";
        return "text-bg-info";
    }
}

registry.category("actions").add("corpdiam_logistics.center_action", LogisticsCenterAction);
