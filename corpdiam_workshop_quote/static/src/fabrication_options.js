import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

/**
 * Opciones de la fabricación: una fila por atributo del producto, con sus valores como
 * tarjetas con imagen (o una lista desplegable si son muchos, como la talla).
 * Cada fila es un registro de `line_ids`; al elegir se actualiza su `value_id`.
 */
export class FabricationOptions extends Component {
    static template = "corpdiam_workshop_quote.FabricationOptions";
    static props = { ...standardFieldProps };

    get lines() {
        return this.props.record.data[this.props.name].records;
    }

    parse(line) {
        try {
            return JSON.parse(line.data.options_json || "{}");
        } catch {
            return {};
        }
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
