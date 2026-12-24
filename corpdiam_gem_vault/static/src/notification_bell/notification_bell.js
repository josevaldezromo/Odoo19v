/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { useDropdownState } from "@web/core/dropdown/dropdown_hooks";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const CATEGORIES = [
    { key: "all", label: "Todas" },
    { key: "holds", label: "Holds" },
    { key: "finance", label: "Finanzas" },
    { key: "purchases", label: "Compras" },
    { key: "logistics", label: "Logística" },
    { key: "sales", label: "Ventas" },
];

export class CorpdiamNotificationBell extends Component {
    static components = { Dropdown };
    static props = [];
    static template = "corpdiam_gem_vault.CorpdiamNotificationBell";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.busService = useService("bus_service");
        this.dropdown = useDropdownState();
        this.categories = CATEGORIES;
        this.state = useState({
            loading: false,
            unreadCount: 0,
            unreadOnly: false,
            category: "all",
            items: [],
        });

        onWillStart(async () => {
            await this.loadData();
            this.busService.subscribe("corpdiam_notification/new", (payload) => {
                this.loadData();
                if (payload && payload.title) {
                    const t = payload.level === "danger" ? "danger" : (payload.level === "warning" ? "warning" : (payload.level === "success" ? "success" : "info"));
                    this.notification.add(payload.body || payload.title, {
                        title: payload.title,
                        type: t,
                    });
                }
            });
            this.busService.start();
        });
    }

    get todayItems() {
        return (this.state.items || []).filter((it) => it.group === "today");
    }

    get earlierItems() {
        return (this.state.items || []).filter((it) => it.group !== "today");
    }

    get hasReadItems() {
        return (this.state.items || []).some((it) => it.is_read);
    }

    get unreadBadgeText() {
        return this.state.unreadCount > 99 ? "99+" : String(this.state.unreadCount);
    }

    async loadData() {
        this.state.loading = true;
        try {
            const res = await this.orm.call(
                "corpdiam.notification",
                "get_my_notifications",
                [this.state.category, this.state.unreadOnly, 40]
            );
            this.state.unreadCount = (res && res.unread_count) || 0;
            this.state.items = (res && res.items) || [];
        } catch {
            // Silently ignore if user session is transitioning
        } finally {
            this.state.loading = false;
        }
    }

    onBeforeOpen() {
        this.loadData();
    }

    async setUnreadOnly(val) {
        this.state.unreadOnly = Boolean(val);
        await this.loadData();
    }

    async setCategory(catKey) {
        this.state.category = catKey;
        await this.loadData();
    }

    async markAllRead() {
        const res = await this.orm.call(
            "corpdiam.notification",
            "action_mark_all_read",
            [this.state.category]
        );
        this.state.unreadCount = (res && res.unread_count) || 0;
        await this.loadData();
    }

    async dismissItem(item) {
        const res = await this.orm.call("corpdiam.notification", "action_delete_notification", [item.id]);
        this.state.items = this.state.items.filter((x) => x.id !== item.id);
        this.state.unreadCount = (res && res.unread_count) || 0;
    }

    async clearRead() {
        const res = await this.orm.call(
            "corpdiam.notification",
            "action_clear_notifications",
            ["read", this.state.category]
        );
        this.state.unreadCount = (res && res.unread_count) || 0;
        await this.loadData();
    }

    async clearAll() {
        if (!window.confirm("¿Limpiar todas tus notificaciones?")) return;
        const res = await this.orm.call(
            "corpdiam.notification",
            "action_clear_notifications",
            ["all", this.state.category]
        );
        this.state.unreadCount = (res && res.unread_count) || 0;
        await this.loadData();
    }

    avatarClass(level) {
        if (level === "success") return "bg-success-subtle text-success";
        if (level === "warning") return "bg-warning-subtle text-warning";
        if (level === "danger") return "bg-danger-subtle text-danger";
        return "bg-primary-subtle text-primary";
    }

    async onClickItem(item) {
        if (!item.is_read) {
            try {
                const res = await this.orm.call("corpdiam.notification", "action_mark_read", [item.id]);
                item.is_read = true;
                this.state.unreadCount = (res && res.unread_count) || 0;
            } catch {
                // ignore
            }
        }
        this.dropdown.close();
        if (item.action_tag && item.action_tag.startsWith("/")) {
            window.open(item.action_tag, "_blank");
        } else if (item.res_model === "corpdiam.laredo.delivery" && item.res_id) {
            window.open(`/corpdiam/laredo/${item.res_id}/nota_pago`, "_blank");
        } else if (item.res_model && item.res_id) {
            this.action.doAction({
                type: "ir.actions.act_window",
                res_model: item.res_model,
                res_id: item.res_id,
                views: [[false, "form"]],
                target: "current",
            });
        } else if (item.action_tag) {
            this.action.doAction({
                type: "ir.actions.client",
                tag: item.action_tag,
            });
        }
    }

    isNotaPago(item) {
        return Boolean(
            (item.action_tag && item.action_tag.startsWith("/corpdiam/laredo/")) ||
            (item.res_model === "corpdiam.laredo.delivery" && item.res_id)
        );
    }
}

registry
    .category("systray")
    .add("corpdiam_gem_vault.notification_bell", { Component: CorpdiamNotificationBell }, { sequence: 21 });
