/** Desarrollado por Carolina Ruiz (Corpdiam). */
import { Component, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const { DateTime } = luxon;
const SOON_MINUTES = 6 * 60;

/**
 * Relojito de la vigencia de una cotización de Taller: «Quedan 5 h 12 min» o «Vencida hace 3 días».
 * Se actualiza solo cada 30 segundos. Si la cotización ya se vendió o no se vendió, no se muestra.
 */
export class QuoteCountdown extends Component {
    static template = "corpdiam_workshop_quote.QuoteCountdown";
    static props = { ...standardFieldProps };

    setup() {
        this.state = useState({ now: DateTime.now() });
        const timer = setInterval(() => (this.state.now = DateTime.now()), 30000);
        onWillUnmount(() => clearInterval(timer));
    }

    span(minutes) {
        if (minutes < 60) {
            return `${minutes} min`;
        }
        const hours = Math.floor(minutes / 60);
        if (hours < 48) {
            const rest = minutes % 60;
            return rest ? `${hours} h ${rest} min` : `${hours} h`;
        }
        return `${Math.floor(hours / 24)} días`;
    }

    get info() {
        const until = this.props.record.data[this.props.name];
        if (!until) {
            return null;
        }
        const minutes = Math.floor(until.diff(this.state.now, "minutes").minutes);
        if (minutes <= 0) {
            return { text: `Vencida hace ${this.span(Math.max(1, -minutes))}`, tone: "expired" };
        }
        return {
            text: `Quedan ${this.span(minutes)}`,
            tone: minutes <= SOON_MINUTES ? "soon" : "valid",
        };
    }
}

registry.category("fields").add("cd_quote_countdown", {
    component: QuoteCountdown,
    supportedTypes: ["datetime"],
});
