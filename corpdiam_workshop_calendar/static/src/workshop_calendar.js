// Desarrollado por Carolina Ruiz (Corpdiam).
// Calendario de Taller: un solo lugar donde se ve todo.
// - Entregas (Karen): mes / semana / día por fecha compromiso; color del taller y del tipo de trabajo.
// - Planeación (Anahí): metas internas con cupo del día.
// - Joyeros: qué trabaja cada joyero cada día.
// Se arrastran piezas a un día o a un joyero; las reglas están en el servidor.
import { Component, onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const MONTHS_LONG = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
                     "Octubre", "Noviembre", "Diciembre"];
const WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"];
const WEEKDAYS_LONG = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
// Mismos tonos que la paleta de colores de Odoo (índice 0–11), para talleres sin color propio.
const COLORS = ["#9aa0a6", "#e0685c", "#e8a15f", "#e3bd2f", "#5fb3e0", "#8a5a78",
                "#e5848a", "#3a8fa0", "#5a6788", "#cf3f72", "#3cb47c", "#8f6bb5"];
const CHIPS_PER_DAY = 5;

const pad = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = (s) => {
    const [y, m, d] = s.split("-").map(Number);
    return new Date(y, m - 1, d);
};
const addDays = (d, n) => {
    const r = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    r.setDate(r.getDate() + n);
    return r;
};
const monday = (d) => addDays(d, -((d.getDay() + 6) % 7));
const short = (d) => `${d.getDate()} ${MONTHS[d.getMonth()]}`;

// Texto oscuro o blanco según qué tan claro es el fondo.
function textOn(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
    if (!m) {
        return "inherit";
    }
    const n = parseInt(m[1], 16);
    const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? "#1f2a24" : "#ffffff";
}

export class WorkshopCalendar extends Component {
    static template = "corpdiam_workshop_calendar.WorkshopCalendar";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.weekdays = WEEKDAYS;
        const today = new Date();
        this.state = useState({
            mode: "deliveries",     // deliveries | calendar | jewelers
            scale: "month",         // Entregas: month | week | day
            anchor: today,          // día de referencia de la vista de entregas
            start: monday(today),   // Planeación / Joyeros
            weeks: 4,
            showTargets: true,
            showCommitments: true,
            workshopId: false,
            categoryId: false,
            kind: false,
            data: null,
            expanded: {},
            selected: null,         // día abierto en el detalle (Entregas)
            dragOver: null,
            busy: false,
        });
        onWillStart(() => this.load());
    }

    // ------------------------------------------------------------------ rango
    get range() {
        const s = this.state;
        if (s.mode === "deliveries") {
            if (s.scale === "day") {
                return [s.anchor, s.anchor];
            }
            if (s.scale === "week") {
                const start = monday(s.anchor);
                return [start, addDays(start, 6)];
            }
            const first = new Date(s.anchor.getFullYear(), s.anchor.getMonth(), 1);
            const last = new Date(s.anchor.getFullYear(), s.anchor.getMonth() + 1, 0);
            return [monday(first), addDays(monday(last), 6)];
        }
        const count = s.mode === "jewelers" ? 14 : s.weeks * 7;
        return [s.start, addDays(s.start, count - 1)];
    }

    get title() {
        const s = this.state;
        const [start, end] = this.range;
        if (s.mode === "deliveries") {
            if (s.scale === "month") {
                return `${MONTHS_LONG[s.anchor.getMonth()]} ${s.anchor.getFullYear()}`;
            }
            if (s.scale === "day") {
                return `${WEEKDAYS_LONG[(s.anchor.getDay() + 6) % 7]} ${short(s.anchor)} ${s.anchor.getFullYear()}`;
            }
        }
        return `${short(start)} – ${short(end)} ${end.getFullYear()}`;
    }

    async load() {
        const [start, end] = this.range;
        this.state.data = await this.orm.call("folio.folio", "calendar_data", [iso(start), iso(end)], {
            workshop_id: this.state.workshopId || false,
            kind: this.state.kind || false,
            category_id: this.state.categoryId || false,
            date_field: this.state.mode === "deliveries" ? "commitment" : "target",
        });
    }

    // ------------------------------------------------------------------ días
    dayInfo(date) {
        const s = this.state;
        const data = s.data;
        const key = iso(date);
        const load = data.load[key] || {};
        const fab = load.fabrication || 0;
        const serv = load.service || 0;
        const caps = data.caps;
        const deliveries = s.mode === "deliveries";
        let chips;
        if (deliveries) {
            chips = data.items.filter((it) => it.commitment === key).map((it) => ({ ...it, layer: "delivery" }));
        } else {
            const targets = s.showTargets ? data.items.filter((it) => it.target === key) : [];
            const commitments = s.showCommitments
                ? data.items.filter((it) => it.commitment === key && it.target !== key) : [];
            chips = [...targets.map((it) => ({ ...it, layer: "target" })),
                     ...commitments.map((it) => ({ ...it, layer: "commitment" }))];
        }
        const pieces = {};
        for (const it of chips.filter((c) => c.layer !== "commitment")) {
            const name = (deliveries ? it.category : it.piece) || _t("Otro");
            pieces[name] = (pieces[name] || 0) + 1;
        }
        let level = "ok";
        if (fab >= caps.saturated) {
            level = "saturated";
        } else if (fab >= caps.fabrication) {
            level = "full";
        } else if (fab >= caps.fabrication - 1) {
            level = "near";
        }
        const isToday = key === data.today;
        const outside = deliveries && s.scale === "month" && date.getMonth() !== s.anchor.getMonth();
        const weekend = date.getDay() === 0 || date.getDay() === 6;
        const cls = ["o_wc_day", `o_wc_level_${level}`];
        if (isToday) {
            cls.push("o_wc_today_cell");
        }
        if (key < data.today) {
            cls.push("o_wc_past");
        }
        if (weekend) {
            cls.push("o_wc_weekend");
        }
        if (outside) {
            cls.push("o_wc_outside");
        }
        if (s.selected === key) {
            cls.push("o_wc_selected");
        }
        const limit = deliveries && s.scale === "week" ? 40 : CHIPS_PER_DAY;
        const expanded = !!s.expanded[key];
        return {
            key,
            date,
            cls: cls.join(" "),
            num: date.getDate(),
            month: date.getDate() === 1 ? MONTHS[date.getMonth()] : "",
            weekday: WEEKDAYS[(date.getDay() + 6) % 7],
            isToday,
            weekend,
            fab,
            serv,
            total: fab + serv,
            level,
            meter: Math.min(100, Math.round((fab / caps.fabrication) * 100)),
            servFull: serv >= caps.service,
            pieces: Object.entries(pieces).sort((a, b) => b[1] - a[1]),
            all: chips,
            servCount: chips.filter((c) => c.layer !== "commitment" && c.kind === "service").length,
            fabCount: chips.filter((c) => c.layer !== "commitment" && c.kind !== "service").length,
            monthName: MONTHS[date.getMonth()],
            chips: expanded ? chips : chips.slice(0, limit),
            hidden: expanded ? 0 : Math.max(0, chips.length - limit),
            expanded,
        };
    }

    get days() {
        const [start, end] = this.range;
        const days = [];
        for (let d = start; d <= end; d = addDays(d, 1)) {
            days.push(this.dayInfo(d));
        }
        return days;
    }

    get weeks() {
        const days = this.days;
        const weeks = [];
        for (let i = 0; i < days.length; i += 7) {
            weeks.push({ key: days[i].key, days: days.slice(i, i + 7) });
        }
        return weeks;
    }

    get selectedDay() {
        const s = this.state;
        const key = s.mode === "deliveries" && s.scale === "day" ? iso(s.anchor) : s.selected;
        return key ? this.dayInfo(parse(key)) : null;
    }

    get jewelerRows() {
        const data = this.state.data;
        const days = this.days;
        return data.jewelers.map((j) => ({
            ...j,
            cells: days.map((d) => {
                const slots = data.slots.filter((s) => s.jeweler_id === j.id && s.date === d.key);
                return { key: `${j.id}-${d.key}`, day: d, slots, over: slots.length > j.cap };
            }),
        }));
    }

    get sideItems() {
        const data = this.state.data;
        return this.state.mode === "jewelers" ? data.to_assign : data.unplanned;
    }

    get sideTitle() {
        return { deliveries: _t("Sin fecha de entrega"), calendar: _t("Sin planear"), jewelers: _t("Por asignar") }[
            this.state.mode];
    }

    // ------------------------------------------------------------------ colores
    color(index) {
        return COLORS[index % COLORS.length] || COLORS[0];
    }

    wsColor(item) {
        return item.ws_color || item.hex || this.color(item.color || 0);
    }

    chipStyle(item) {
        const ws = this.wsColor(item);
        const cat = item.category_color || "transparent";
        if (this.state.mode === "deliveries") {
            return `--wc-color: ${ws}; --wc-cat: ${cat}; background: ${ws}; color: ${textOn(ws)};`;
        }
        return `--wc-color: ${ws}; --wc-cat: ${cat};`;
    }

    swatch(hex) {
        return `background: ${hex}; color: ${textOn(hex)};`;
    }

    shortDate(value) {
        return value ? short(parse(value)) : "";
    }

    // ------------------------------------------------------------------ barra
    async setMode(mode) {
        this.state.mode = mode;
        this.state.selected = null;
        await this.load();
    }

    async setScale(scale) {
        this.state.scale = scale;
        await this.load();
    }

    async move(direction) {
        const s = this.state;
        if (s.mode === "deliveries") {
            if (!direction) {
                s.anchor = new Date();
            } else if (s.scale === "month") {
                s.anchor = new Date(s.anchor.getFullYear(), s.anchor.getMonth() + direction, 1);
            } else {
                s.anchor = addDays(s.anchor, (s.scale === "week" ? 7 : 1) * direction);
            }
        } else {
            s.start = direction ? addDays(s.start, 7 * direction) : monday(new Date());
        }
        await this.load();
    }

    async setWeeks(weeks) {
        this.state.weeks = weeks;
        await this.load();
    }

    async setWorkshop(id) {
        this.state.workshopId = this.state.workshopId === id ? false : id;
        await this.load();
    }

    async setCategory(id) {
        this.state.categoryId = this.state.categoryId === id ? false : id;
        await this.load();
    }

    async setKind(kind) {
        this.state.kind = this.state.kind === kind ? false : kind;
        await this.load();
    }

    toggleLayer(name) {
        this.state[name] = !this.state[name];
    }

    toggleExpanded(key) {
        this.state.expanded[key] = !this.state.expanded[key];
    }

    selectDay(day) {
        if (this.state.mode !== "deliveries") {
            return;
        }
        this.state.selected = this.state.selected === day.key ? null : day.key;
    }

    closeDetail() {
        this.state.selected = null;
    }

    async openDay(day) {
        this.state.anchor = parse(day.key);
        this.state.scale = "day";
        await this.load();
    }

    openFolio(id) {
        this.action.doAction(
            { type: "ir.actions.act_window", res_model: "folio.folio", res_id: id, views: [[false, "form"]],
              target: "new" },
            { onClose: () => this.load() }
        );
    }

    newFolio(day) {
        this.action.doAction(
            { type: "ir.actions.act_window", res_model: "folio.folio", views: [[false, "form"]], target: "new",
              context: { default_commitment_date: day.key } },
            { onClose: () => this.load() }
        );
    }

    // ------------------------------------------------------------------ cambios
    async _run(fn, done) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await fn();
            if (done) {
                this.notification.add(done, { type: "success" });
            }
        } catch (error) {
            const message = error?.data?.message || error?.message || _t("No se pudo hacer el cambio.");
            this.notification.add(message, { type: "danger" });
        } finally {
            this.state.busy = false;
            await this.load();
        }
    }

    async changeDate(item, ev) {
        const value = ev.target.value;
        if (!value || value === item.commitment) {
            return;
        }
        await this._run(() => this.orm.call("folio.folio", "calendar_set_commitment", [item.id, value]),
            _t("%(code)s: entrega el %(day)s", { code: item.code, day: this.shortDate(value) }));
    }

    async saveNote(item, ev) {
        const value = ev.target.value;
        if ((value || "") === (item.note || "")) {
            return;
        }
        await this._run(() => this.orm.call("folio.folio", "calendar_set_note", [item.id, value]));
    }

    // ------------------------------------------------------------------ arrastrar
    onDragStart(ev, payload) {
        ev.dataTransfer.setData("text/plain", JSON.stringify(payload));
        ev.dataTransfer.effectAllowed = "move";
    }

    onDragOver(ev, key) {
        ev.preventDefault();
        if (this.state.dragOver !== key) {
            this.state.dragOver = key;
        }
    }

    onDragOverSide(ev) {
        if (this.state.mode === "calendar" && this.state.data.is_planner) {
            this.onDragOver(ev, "side");
        }
    }

    onDragLeave(key) {
        if (this.state.dragOver === key) {
            this.state.dragOver = null;
        }
    }

    _payload(ev) {
        this.state.dragOver = null;
        try {
            return JSON.parse(ev.dataTransfer.getData("text/plain"));
        } catch {
            return null;
        }
    }

    async onDropDay(ev, day) {
        ev.preventDefault();
        const p = this._payload(ev);
        if (!p || p.type !== "folio") {
            return;
        }
        if (this.state.mode === "deliveries") {
            await this._run(() => this.orm.call("folio.folio", "calendar_set_commitment", [p.id, day.key]),
                _t("%(code)s: entrega el %(day)s", { code: p.code, day: this.shortDate(day.key) }));
        } else {
            await this._run(() => this.orm.call("folio.folio", "calendar_plan", [p.id, day.key]),
                _t("%(code)s: meta interna el %(day)s", { code: p.code, day: this.shortDate(day.key) }));
        }
    }

    async onDropUnplan(ev) {
        ev.preventDefault();
        const p = this._payload(ev);
        if (!p || p.type !== "folio" || this.state.mode !== "calendar") {
            return;
        }
        await this._run(() => this.orm.call("folio.folio", "calendar_plan", [p.id, false]),
            _t("%(code)s regresó a «Sin planear»", { code: p.code }));
    }

    async onDropJeweler(ev, row, cell) {
        ev.preventDefault();
        const p = this._payload(ev);
        if (!p) {
            return;
        }
        if (p.type === "folio") {
            await this._run(() => this.orm.create("folio.work.slot", [
                { folio_id: p.id, date: cell.day.key, jeweler_id: row.id },
            ]), _t("%(code)s con %(name)s el %(day)s", { code: p.code, name: row.name, day: this.shortDate(cell.day.key) }));
        } else if (p.type === "slot") {
            await this._run(() => this.orm.write("folio.work.slot", [p.id], { date: cell.day.key, jeweler_id: row.id }));
        }
    }

    async removeSlot(slot) {
        await this._run(() => this.orm.unlink("folio.work.slot", [slot.id]));
    }
}

registry.category("actions").add("corpdiam_workshop_calendar", WorkshopCalendar);
