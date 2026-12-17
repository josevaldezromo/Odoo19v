import { registry } from "@web/core/registry";
import { TextField, textField } from "@web/views/fields/text/text_field";
import { useEffect, useState } from "@odoo/owl";

/**
 * Texto con contador en vivo: mientras se escribe muestra cuántos caracteres lleva, cuántos
 * faltan para el mínimo y una barra de avance (amarilla → verde). Los espacios no cuentan.
 * Uso: <field name="notes" widget="folio_counted_text" options="{'min_field': 'description_min'}"/>
 */
export class CountedTextField extends TextField {
    static template = "corpdiam_folio.CountedTextField";
    static props = {
        ...TextField.props,
        minField: { type: String, optional: true },
        minimum: { type: Number, optional: true },
    };

    setup() {
        super.setup();
        this.counter = useState({ length: this.countOf(this.props.record.data[this.props.name]) });
        useEffect(
            (el) => {
                if (!el) {
                    return;
                }
                const onInput = () => (this.counter.length = this.countOf(el.value));
                el.addEventListener("input", onInput);
                onInput();
                return () => el.removeEventListener("input", onInput);
            },
            () => [this.textareaRef.el]
        );
    }

    countOf(value) {
        return (value || "").trim().length;
    }

    get minimum() {
        if (this.props.minField) {
            return this.props.record.data[this.props.minField] || 0;
        }
        return this.props.minimum || 0;
    }

    get missing() {
        return Math.max(0, this.minimum - this.counter.length);
    }

    get percent() {
        return this.minimum ? Math.min(100, Math.round((this.counter.length * 100) / this.minimum)) : 100;
    }
}

registry.category("fields").add("folio_counted_text", {
    ...textField,
    component: CountedTextField,
    extractProps: (fieldInfo, dynamicInfo) => ({
        ...textField.extractProps(fieldInfo, dynamicInfo),
        minField: fieldInfo.options?.min_field,
        minimum: fieldInfo.options?.minimum,
    }),
});
