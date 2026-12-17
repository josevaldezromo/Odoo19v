// Desarrollado por Carolina Ruiz (Corpdiam).
// Disponibilidad de Taller en «+ Fabricación»: seis semanas en colores (gris = no se puede en tiempo
// normal, amarillo = se está llenando, normal = hay cupo). Tocar un día lo pone como fecha del cliente.
import { Component } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const { DateTime } = luxon;
const WEEKDAYS = ["L", "M", "M", "J", "V", "S", "D"];
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

export class WorkshopAvailability extends Component {
    static template = "corpdiam_workshop_calendar.WorkshopAvailability";
    static props = { ...standardFieldProps, dateField: { type: String, optional: true } };

    get dateField() {
        return this.props.dateField || "commitment_date";
    }
    get days() {
        return this.props.record.data[this.props.name] || [];
    }
    get selected() {
        const value = this.props.record.data[this.dateField];
        return value ? value.toISODate() : false;
    }
    get weekdays() {
        return WEEKDAYS;
    }
    get cells() {
        const days = this.days;
        if (!days.length) {
            return [];
        }
        const first = DateTime.fromISO(days[0].date);
        const blanks = Array.from({ length: first.weekday - 1 }, (_, i) => ({ key: `b${i}`, blank: true }));
        return blanks.concat(days.map((d) => {
            const date = DateTime.fromISO(d.date);
            return {
                ...d,
                key: d.date,
                day: date.day,
                month: date.day === 1 || d === days[0] ? MONTHS[date.month - 1] : "",
                selected: d.date === this.selected,
            };
        }));
    }
    get selectedInfo() {
        const day = this.days.find((d) => d.date === this.selected);
        if (!day) {
            return false;
        }
        const date = DateTime.fromISO(day.date);
        const text = `${date.day} ${MONTHS[date.month - 1]}`;
        const hints = {
            express: _t("es antes del tiempo normal de Taller: va como EXPRÉS y Taller tiene que aceptarla."),
            full: _t("Taller ya está lleno ese día: si el cliente la necesita así, márcala Exprés y Taller lo negocia."),
            filling: _t("Taller se está llenando ese día: hay cupo, pero poco."),
            free: _t("hay cupo en Taller."),
            closed: _t("es domingo."),
        };
        return { text, status: day.status, hint: hints[day.status] || "" };
    }
    onPick(cell) {
        // El campo de colores es calculado (solo lectura); lo que se escribe es la fecha del cliente.
        if (cell.blank || cell.status === "closed") {
            return;
        }
        this.props.record.update({ [this.dateField]: DateTime.fromISO(cell.date) });
    }
}

export const workshopAvailability = {
    component: WorkshopAvailability,
    supportedTypes: ["json"],
    extractProps: ({ options }) => ({ dateField: options.date_field }),
};

registry.category("fields").add("workshop_availability", workshopAvailability);
