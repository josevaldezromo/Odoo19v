// Desarrollado por Carolina Ruiz (Corpdiam).
// Tablero de Marketing y ventas: el reporte de dirección que Marketing armaba con los exports de
// HubSpot, en vivo con los contactos del CRM. Cada número abre la lista de contactos que lo forman.
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

// Dimensión de cada tabla → filtro del tablero.
const DIMS = {
    plaza: "plaza", channel: "channel", piece: "piece", origin: "origin", user: "user", status: "status",
    company: "companyId",
};
const RESULT_LABELS = {
    won: "Marcados cerrado", with_amount: "Cerrados con monto", without_amount: "Cerrados sin monto",
    open: "En proceso", lost: "Perdidos", qualified: "Calificados",
};
const MONTHS_SHORT = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

export class MktDashboard extends Component {
    static template = "corpdiam_crm_marketing_dashboard.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.tabs = [
            ["summary", _t("Resumen")],
            ["plazas", _t("Plazas y piezas")],
            ["channels", _t("Canales")],
            ["origin", _t("Origen y embudo")],
            ["sales", _t("Área comercial")],
            ["companies", _t("Por empresa")],
            ["tips", _t("Qué revisar")],
            ["control", _t("Fuentes y control")],
        ];
        this.state = useState({
            tab: "summary",
            period: "",
            companyId: "",
            plaza: "", channel: "", piece: "", origin: "", user: "", status: "", result: "",
            compareBy: "contacts",
            hideMoney: false,
            data: null,
            loading: false,
        });
        onWillStart(() => this.load());
    }

    // ------------------------------------------------------------------ datos
    async load() {
        this.state.loading = true;
        const s = this.state;
        const [year, month] = s.period ? s.period.split("-").map(Number) : [0, 0];
        const num = (v) => (v === "" ? undefined : v === "none" ? false : Number(v));
        const params = {
            year: year || undefined,
            month: s.period ? month : new Date().getMonth() + 1,
            company_ids: s.companyId ? [Number(s.companyId)] : [],
            plaza_id: num(s.plaza),
            channel_id: num(s.channel),
            piece_id: num(s.piece),
            user_id: num(s.user),
            status_id: num(s.status),
            origin: s.origin || undefined,
            result: s.result || undefined,
        };
        try {
            const data = await this.orm.call("crm.lead", "mkt_dashboard_data", [params]);
            this.state.data = data;
            if (!s.period) {
                s.period = `${data.period.year}-${data.period.month}`;
            }
        } finally {
            this.state.loading = false;
        }
    }

    setTab(tab) {
        this.state.tab = tab;
    }

    onChange(key, ev) {
        this.state[key] = ev.target.value;
        this.load();
    }

    clearFilters() {
        Object.assign(this.state, { plaza: "", channel: "", piece: "", origin: "", user: "", status: "", result: "" });
        this.load();
    }

    get hasFilters() {
        const s = this.state;
        return Boolean(s.plaza || s.channel || s.piece || s.origin || s.user || s.status || s.result);
    }

    // ------------------------------------------------------------------ clic = filtrar el tablero
    // Cada renglón, celda o tarjeta pone su filtro (otro clic en lo mismo lo quita). La lista en
    // crudo se abre aparte con «Ver lista».
    filterValue(row) {
        return row.key === false || row.key === null ? "none" : String(row.key);
    }
    isActive(dim, row) {
        const key = DIMS[dim];
        return Boolean(key) && this.state[key] !== "" && this.state[key] === this.filterValue(row);
    }
    applyFilters(pairs) {
        const s = this.state;
        const allSame = pairs.every(([key, value]) => s[key] === value);
        for (const [key, value] of pairs) {
            s[key] = allSame ? "" : value;
        }
        this.load();
    }
    onRow(dim, row) {
        const key = DIMS[dim];
        if (key) {
            this.applyFilters([[key, this.filterValue(row)]]);
        }
    }
    onCell(rowDim, row, colDim, col) {
        const pairs = [];
        if (DIMS[rowDim]) {
            pairs.push([DIMS[rowDim], this.filterValue(row)]);
        }
        if (DIMS[colDim]) {
            pairs.push([DIMS[colDim], col.id === false ? "none" : String(col.id)]);
        }
        this.applyFilters(pairs);
    }
    onResult(result) {
        if (result !== undefined) {
            this.applyFilters([["result", result]]);
        }
    }
    onMonth(month) {
        const d = this.state.data;
        this.state.period = `${d.period.year}-${month}`;
        this.load();
    }
    removeFilter(key) {
        this.state[key] = "";
        this.load();
    }
    get activeChips() {
        const d = this.state.data;
        const s = this.state;
        if (!d) {
            return [];
        }
        const chips = [];
        const label = (list, value, none) => value === "none" ? none :
            ((d.filters[list] || []).find((o) => String(o.id) === value) || {}).label || value;
        const defs = [
            ["plaza", "Plaza", "plaza", "Sin capturar"], ["channel", "Canal", "channel", "Sin capturar"],
            ["piece", "Pieza", "piece", "Sin capturar"], ["origin", "Origen", "origin", "Sin clasificar"],
            ["user", "Responsable", "user", "Sin responsable"], ["status", "Estado", "status", "Sin capturar"],
        ];
        for (const [key, title, list, none] of defs) {
            if (s[key]) {
                chips.push({ key, title, label: label(list, s[key], none) });
            }
        }
        if (s.result) {
            chips.push({ key: "result", title: "Resultado", label: RESULT_LABELS[s.result] || s.result });
        }
        return chips;
    }
    openSelection() {
        const d = this.state.data;
        const parts = this.activeChips.map((c) => c.label);
        this.open(d.detail.ids, [d.period.label, ...parts].join(" · "));
    }

    // ------------------------------------------------------------------ abrir en crudo
    open(ids, title) {
        if (!ids || !ids.length) {
            return;
        }
        // La acción se arma aquí con su dominio: abrirla por xmlid ignora el filtro de ids.
        const views = this.state.data.raw_views;
        this.action.doAction({
            type: "ir.actions.act_window",
            name: title || _t("Contactos"),
            res_model: "crm.lead",
            views: [[views.list, "list"], [views.pivot, "pivot"], [false, "form"]],
            search_view_id: [views.search, "search"],
            domain: [["id", "in", ids]],
            context: { active_test: false },
            target: "current",
        });
    }

    openMonths() {
        this.action.doAction("corpdiam_crm_marketing_dashboard.crm_mkt_month_action");
    }

    // ------------------------------------------------------------------ formato
    money(v) {
        if (this.state.hideMoney) {
            return "$ •••";
        }
        const n = Number(v || 0);
        return "$" + n.toLocaleString("es-MX", { maximumFractionDigits: Math.abs(n) >= 100 ? 0 : 2 });
    }
    num(v) {
        return Number(v || 0).toLocaleString("es-MX");
    }
    pct(v) {
        return `${Number(v || 0).toFixed(1)}%`;
    }
    times(v) {
        return `${Number(v || 0).toFixed(2)}×`;
    }
    dateLabel(iso) {
        if (!iso) {
            return "";
        }
        const [y, m, d] = iso.split("-").map(Number);
        return `${d} ${MONTHS_SHORT[m - 1]} ${y}`;
    }

    // ------------------------------------------------------------------ gráficas
    get monthlyMax() {
        const months = this.state.data?.monthly || [];
        return Math.max(1, ...months.map((m) => Math.max(m.sales, m.ad_spend)));
    }
    barHeight(value) {
        return `${Math.round((Number(value || 0) / this.monthlyMax) * 100)}%`;
    }
    barWidth(value, rows, key) {
        const max = Math.max(1, ...(rows || []).map((r) => Number(r[key] || 0)));
        return `${Math.max(2, Math.round((Number(value || 0) / max) * 100))}%`;
    }
    get compareRows() {
        const rows = [...(this.state.data?.by_channel || [])];
        const key = this.state.compareBy;
        return rows.sort((a, b) => b[key] - a[key]);
    }
    compareValue(row) {
        const key = this.state.compareBy;
        return key === "amount" || key === "ticket" ? this.money(row[key]) :
            key === "won_pct" ? this.pct(row[key]) : this.num(row[key]);
    }
    get statusRows() {
        return [...(this.state.data?.by_status || [])].sort((a, b) => b.contacts - a.contacts);
    }
    get selectedMonth() {
        const d = this.state.data;
        return d && d.period.month ? d.monthly.find((m) => m.month === d.period.month) : null;
    }
    cellIds(row) {
        return row.cells.flatMap((c) => c.ids);
    }
    cellsTotal(row) {
        return row.cells.reduce((acc, c) => acc + c.count, 0);
    }
}

registry.category("actions").add("corpdiam_crm_marketing_dashboard.dashboard", MktDashboard);
