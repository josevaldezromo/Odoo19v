import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Opciones de la fabricación: una fila por atributo del producto, con sus valores como
 * tarjetas con imagen (o una lista desplegable si son muchos, como la talla).
 * Cada fila es un registro de `line_ids`; al elegir se actualiza su `value_id`.
 *
 * Las opciones de cada diamante (corte, tamaño, número de serie) van juntas en un bloque «Diamante N»; si el
 * diamante N no va (N/A), el servidor esconde lo demás del N y los siguientes (`stone_hidden`); también esconde lo
 * que depende de una opción «madre» en N/A o vacía (sin pavé no hay montado ni meleés del pavé). Las opciones de
 * grabado van al final, pegadas a los datos del grabado láser.
 */
export class FabricationOptions extends Component {
    static template = "corpdiam_workshop_quote.FabricationOptions";
    static props = { ...standardFieldProps };

    get lines() {
        return this.props.record.data[this.props.name].records;
    }

    /** Bloques en orden: filas sueltas, un bloque por diamante (donde sale su primera opción) y el grabado al final. */
    get sections() {
        const sections = [];
        const stones = {};
        const engraving = [];
        const visible = this.lines.filter((line) => !this.hiddenRow(line));
        const groups = new Set(visible.map((line) => this.parse(line).stone).filter(Boolean));
        for (const line of visible) {
            const info = this.parse(line);
            if (info.engraving_row) {
                engraving.push(line);
            } else if (info.stone) {
                if (!stones[info.stone]) {
                    const title = groups.size > 1 ? `${info.stone_label} ${info.stone}` : info.stone_label;
                    stones[info.stone] = { key: `stone-${info.stone}`, title, lines: [] };
                    sections.push(stones[info.stone]);
                }
                stones[info.stone].lines.push(line);
            } else {
                sections.push({ key: `line-${line.id}`, lines: [line] });
            }
        }
        const order = { cut: 0, size: 1, serial: 2, mm: 3 };
        for (const stone of Object.values(stones)) {
            stone.lines.sort((a, b) => (order[this.parse(a).stone_kind] ?? 9) - (order[this.parse(b).stone_kind] ?? 9));
        }
        if (engraving.length) {
            sections.push({ key: "engraving", lines: engraving, engraving: true });
        }
        return sections;
    }

    parse(line) {
        try {
            return JSON.parse(line.data.options_json || "{}");
        } catch {
            return {};
        }
    }

    label(line, inBlock) {
        return inBlock ? this.parse(line).short : line.data.attribute_name;
    }

    options(line) {
        return this.parse(line).options || [];
    }

    useCards(line) {
        return this.parse(line).cards;
    }

    selectedId(line) {
        const value = line.data.value_id;
        return value ? value.id : false;
    }

    selectedOption(line) {
        return this.options(line).find((o) => o.id === this.selectedId(line));
    }

    hiddenRow(line) {
        // Diamante que no va (N/A) u opción cuya «madre» no se pidió (pavé, halo): no se pregunta.
        if (line.data.stone_hidden) {
            return true;
        }
        // Con grabado láser, la tipografía se elige abajo: la fila «Estilo de grabado» se llena sola.
        return this.parse(line).engraving_style && this.props.record.data.engraving_needed;
    }

    imageUrl(option) {
        return `/web/image/product.template.attribute.value/${option.id}/image/128`;
    }

    async choose(line, option) {
        if (this.props.readonly) {
            return;
        }
        await line.update({ value_id: { id: option.id, display_name: option.name } });
    }

    async chooseFromSelect(line, ev) {
        const option = this.options(line).find((o) => o.id === parseInt(ev.target.value));
        if (option) {
            await this.choose(line, option);
        }
    }

    async setCustom(line, ev) {
        await line.update({ custom_value: ev.target.value });
    }
}

export const fabricationOptions = {
    component: FabricationOptions,
    supportedTypes: ["one2many"],
};

registry.category("fields").add("fabrication_options", fabricationOptions);
