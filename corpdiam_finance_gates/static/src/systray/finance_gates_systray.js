/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

export class FinanceGatesSystray extends Component {
    static components = { Dropdown };
    static props = [];
    static template = "corpdiam_finance_gates.FinanceGatesSystray";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.busService = useService("bus_service");
        this.dropdown = useDropdownState();
        this.state = useState({
            visible: false,
            loading: false,
            busyId: null,
            activeTab: "approvals",
            count: 0,
            items: [],
            blockedCount: 0,
            blockedItems: [],
        });

        onWillStart(async () => {
            await this.loadData();
            this.busService.subscribe("corpdiam_finance_gates/updated", () => {
                this.loadData();
            });
            this.busService.start();
        });
    }

    async loadData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call(
                "approval.request",
                "get_finance_gates_systray_data",
                []
            );
            this.state.visible = Boolean(data && data.visible);
            this.state.count = (data && data.count) || 0;
            this.state.items = (data && data.items) || [];
            this.state.blockedCount = (data && data.blocked_count) || 0;
            this.state.blockedItems = (data && data.blocked_items) || [];
            if (this.state.count === 0 && this.state.blockedCount > 0 && this.state.activeTab === "approvals") {
                this.state.activeTab = "blocked";
            }
        } catch {
            this.state.visible = false;
        } finally {
            this.state.loading = false;
        }
    }

    onBeforeOpen() {
        this.loadData();
    }

    setTab(tab) {
        this.state.activeTab = tab;
    }

    onApprove(item) {
        return this.onQuickAction(item, "approve");
    }

    onRefuse(item) {
        return this.onQuickAction(item, "refuse");
    }

    async onQuickAction(item, actionType) {
        if (this.state.busyId) {
            return;
        }
        this.state.busyId = item.id;
        const method =
            actionType === "approve"
                ? "action_finance_quick_approve"
                : "action_finance_quick_refuse";
        try {
            await this.orm.call("approval.request", method, [[item.id]]);
            this.notification.add(
                actionType === "approve"
                    ? _t("Compuerta aprobada: %s", item.doc_name)
                    : _t("Compuerta rechazada: %s", item.doc_name),
                {
                    type: actionType === "approve" ? "success" : "warning",
                }
            );
            await this.loadData();
            this.action.doAction({ type: "ir.actions.client", tag: "soft_reload" });
        } finally {
            this.state.busyId = null;
        }
    }

    async onReleaseBlocked(item) {
        if (this.state.busyId) {
            return;
        }
        this.state.busyId = item.key;
        try {
            await this.orm.call("approval.request", "action_systray_release_blocked", [
                item.doc_model,
                item.doc_id,
            ]);
            this.notification.add(_t("Documento liberado: %s", item.doc_name), {
                type: "success",
            });
            await this.loadData();
            this.action.doAction({ type: "ir.actions.client", tag: "soft_reload" });
        } finally {
            this.state.busyId = null;
        }
    }

    openDocument(item) {
        this.dropdown.close();
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: item.doc_model,
            res_id: item.doc_id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    openAllApprovals() {
        this.dropdown.close();
        this.action.doAction("approvals.approval_request_action_to_review");
    }

    badgeClass(gateType) {
        if (gateType === "po_reapproval") {
            return "text-bg-danger";
        }
        if (gateType === "delivery_exception") {
            return "text-bg-warning";
        }
        if (gateType === "purchase") {
            return "text-bg-primary";
        }
        return "text-bg-info";
    }
}

registry
    .category("systray")
    .add("corpdiam_finance_gates.systray", { Component: FinanceGatesSystray }, { sequence: 22 });
