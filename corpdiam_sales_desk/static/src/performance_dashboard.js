/** @odoo-module **/
// Desarrollado por Carolina Ruiz (Corpdiam).
// Tablero de desempeño: venta total por vendedora (pastel en $ o en número), metas por vendedora y por equipo,
// % de cierre de prospectos, prospectos por región y ventas por tipo de producto. Cada número abre su lista.
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { formatCurrency } from "@web/core/currency";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const RADIUS = 15.9155; // circunferencia de 100: cada % es una unidad de trazo
const MAX_SLICES = 7; // más rebanadas se juntan en «Otras»

export class PerformanceDashboard extends Component {
    static template = "corpdiam_sales_desk.PerformanceDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.radius = RADIUS;
        const today = new Date();
        this.state = useState({
            year: today.getFullYear(),
            month: today.getMonth() + 1,
            companyId: 0,
            teamId: 0,
            sellerMeasure: "amount",
            typeMeasure: "count",
            metalMeasure: "count",
            data: null,
            loading: false,
        });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        const s = this.state;
        try {
            this.state.data = await this.orm.call("sales.desk.dashboard", "get_data", [], {
                year: s.year, month: s.month, company_id: s.companyId, team_id: s.teamId,
            });
            this.state.teamId = this.state.data.team_id;
        } finally {
            this.state.loading = false;
        }
    }

    // ------------------------------------------------------------------ filtros
    setFilter(key, value) {
        this.state[key] = parseInt(value || 0);
        if (key === "companyId") {
            this.state.teamId = 0;
        }
        this.load();
    }

    shiftMonth(step) {
        const s = this.state;
        if (!s.month) {
            s.year += step;
        } else {
            const d = new Date(s.year, s.month - 1 + step, 1);
            s.year = d.getFullYear();
            s.month = d.getMonth() + 1;
        }
        this.load();
    }

    // ------------------------------------------------------------------ formato
    money(value) {
        return formatCurrency(value || 0, this.state.data.currency_id, { digits: [false, 0] });
    }

    // $1.2 M · $308 k · $950 (para las etiquetas de las barras)
    compact(value) {
        const v = value || 0;
        if (v >= 1e6) {
            return `$${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)} M`;
        }
        if (v >= 1e3) {
            return `$${Math.round(v / 1e3)} k`;
        }
        return `$${Math.round(v)}`;
    }

    monthScale() {
        return Math.max(...this.state.data.monthly.map((m) => Math.max(m.amount, m.target)), 1);
    }

    monthHeight(value) {
        return `height: ${Math.max((value / this.monthScale()) * 100, value ? 1.5 : 0)}%`;
    }

    goalBottom(value) {
        return `bottom: ${(value / this.monthScale()) * 100}%`;
    }

    monthTone(m) {
        if (m.percent === null) {
            return "plain";
        }
        return this.goalTone(m.percent);
    }

    openMonth(month) {
        this.state.month = month;
        this.load();
    }

    pct(value) {
        return `${Math.round(value || 0)} %`;
    }

    measureValue(row, measure) {
        return measure === "amount" ? this.money(row.amount) : `${row.count}`;
    }

    goalText(row) {
        if (row.measure === "amount") {
            return `${this.money(row.achieved)} de ${this.money(row.target)}`;
        }
        return `${Math.round(row.achieved)} de ${Math.round(row.target)} ventas`;
    }

    goalTone(percent) {
        if (percent >= 100) {
            return "done";
        }
        return percent >= 70 ? "near" : "far";
    }

    barWidth(percent) {
        return `width: ${Math.max(Math.min(percent || 0, 100), 0)}%`;
    }

    // ------------------------------------------------------------------ pastel
    // Rebanadas de un pastel: {label, value, pct, offset, color, row}; las chicas se juntan en «Otras».
    slices(rows, measure) {
        const key = measure === "amount" ? "amount" : "count";
        const total = rows.reduce((sum, r) => sum + (r[key] || 0), 0);
        if (!total) {
            return [];
        }
        let list = [...rows].filter((r) => r[key] > 0).sort((a, b) => b[key] - a[key]);
        if (list.length > MAX_SLICES) {
            const rest = list.slice(MAX_SLICES - 1);
            list = list.slice(0, MAX_SLICES - 1);
            list.push({
                label: _t("Otras"),
                [key]: rest.reduce((sum, r) => sum + r[key], 0),
                ids: rest.flatMap((r) => r.ids),
                count: rest.reduce((sum, r) => sum + r.count, 0),
                amount: rest.reduce((sum, r) => sum + r.amount, 0),
                others: true,
            });
        }
        let offset = 0;
        return list.map((row, index) => {
            const pct = (row[key] / total) * 100;
            const slice = { row, pct, offset, color: row.others ? "x" : index };
            offset += pct;
            return slice;
        });
    }

    dash(slice) {
        // Un hueco fino entre rebanadas (si hay más de una).
        const gap = slice.pct < 100 ? 0.6 : 0;
        return `${Math.max(slice.pct - gap, 0.01)} ${100 - Math.max(slice.pct - gap, 0.01)}`;
    }

    dashOffset(slice) {
        return `${25 - slice.offset}`;
    }

    // ------------------------------------------------------------------ cada número abre su lista
    async openSales(ids, title) {
        const domain = ids ? [["id", "in", ids]] : this.state.data.sales_domain;
        const action = await this.orm.call("sales.desk.dashboard", "action_open_sales", [domain, title || ""]);
        this.action.doAction(action);
    }

    openLeads(ids, title) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: title || _t("Prospectos"),
            res_model: "crm.lead",
            views: [[false, "list"], [false, "form"]],
            domain: [["id", "in", ids]],
            context: { active_test: false },
            target: "current",
        });
    }

    async openGoal(row) {
        if (row.goal_ids.length === 1) {
            const action = await this.orm.call("sales.desk.goal", "action_desk_sales", [row.goal_ids]);
            return this.action.doAction(action);
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: row.label,
            res_model: "sales.desk.goal",
            views: [[false, "list"], [false, "form"]],
            domain: [["id", "in", row.goal_ids]],
            target: "current",
        });
    }

    newGoal() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: _t("Nueva meta"),
            res_model: "sales.desk.goal",
            views: [[false, "form"]],
            target: "new",
        }, { onClose: () => this.load() });
    }
}

registry.category("actions").add("corpdiam_sales_desk.performance_dashboard", PerformanceDashboard);
