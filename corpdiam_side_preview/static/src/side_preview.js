// Desarrollado por Carolina Ruiz (Corpdiam).
// Vista previa lateral: en listas y tableros, el clic abre el registro en un panel a la derecha.
import { Component, useState, useSubEnv } from "@odoo/owl";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { user } from "@web/core/user";
import { CallbackRecorder, useSetupAction } from "@web/search/action_hook";
import { View } from "@web/views/view";
import { ListController } from "@web/views/list/list_controller";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { FormRenderer } from "@web/views/form/form_renderer";
import { ListRenderer } from "@web/views/list/list_renderer";
import { KanbanRecord } from "@web/views/kanban/kanban_record";

export class SidePreview extends Component {
    static template = "corpdiam_side_preview.SidePreview";
    static components = { View };
    static props = {
        resModel: String,
        resId: Number,
        resIds: Array,
        viewId: { type: [Number, Boolean], optional: true },
        context: { type: Object, optional: true },
        onNavigate: Function,
        onClose: Function,
        onOpenFull: Function,
        onSaved: Function,
        onReady: Function,
    };

    setup() {
        // El formulario registra aquí su «antes de salir» (guarda si hay cambios).
        this.beforeLeave = new CallbackRecorder();
        // El panel no cambia el título ni las migas de pan de la lista.
        useSubEnv({
            config: { ...this.env.config, setDisplayName: () => {}, breadcrumbs: [] },
            inSidePreview: true,
            sidePreview: null, // las tablas dentro del formulario no llevan el botón
        });
        // Si la persona sale de la lista (migas de pan, menú), primero se guarda el panel.
        useSetupAction({ beforeLeave: () => this.save() });
        useHotkey("escape", () => this.close(), { bypassEditableProtection: true });
        this.props.onReady(this);
    }

    get index() {
        return this.props.resIds.indexOf(this.props.resId);
    }

    get position() {
        return this.index >= 0 ? `${this.index + 1} / ${this.props.resIds.length}` : "";
    }

    get viewProps() {
        return {
            type: "form",
            resModel: this.props.resModel,
            resId: this.props.resId,
            resIds: this.props.resIds,
            viewId: this.props.viewId || false,
            context: this.props.context || {},
            display: { controlPanel: false },
            __beforeLeave__: this.beforeLeave,
            onSave: (record) => this.props.onSaved(record),
        };
    }

    async save() {
        for (const callback of this.beforeLeave.callbacks) {
            if ((await callback({})) === false) {
                return false;
            }
        }
        return true;
    }

    async go(step) {
        const ids = this.props.resIds;
        const next = ids[this.index + step];
        if (next && (await this.save())) {
            this.props.onNavigate(next);
        }
    }

    async saveClicked() {
        if (await this.save()) {
            this.props.onSaved();
        }
    }

    async close() {
        if (await this.save()) {
            this.props.onClose();
        }
    }

    async openFull() {
        if (await this.save()) {
            this.props.onOpenFull(this.props.resId);
        }
    }
}

/** ¿Esta pantalla abre los registros en el panel? (todas o las elegidas en Ajustes, menos las excluidas, y por la persona). */
function sidePreviewEnabled(component) {
    const conf = session.corpdiam_side_preview;
    const actionId = component.env.config?.actionId;
    const on = conf?.company_ids
        ? conf.user_on && conf.company_ids.includes(user.activeCompany?.id)
        : conf?.enabled;
    return Boolean(
        on &&
            actionId &&
            (conf.all || (conf.action_ids || []).includes(actionId)) &&
            !(conf.excluded_ids || []).includes(actionId) &&
            !component.env.isSmall &&
            !component.env.inDialog
    );
}

function sidePreviewPatch(Controller) {
    Controller.components = { ...Controller.components, SidePreview };
    patch(Controller.prototype, {
        setup() {
            super.setup(...arguments);
            this.sidePreview = useState({ resId: false });
            this.sidePreviewEnabled = sidePreviewEnabled(this);
            // El clic en el renglón o la tarjeta abre completo, como siempre; el botón de vista
            // rápida (en la lista y en la tarjeta) abre el panel.
            useSubEnv({
                sidePreview: this.sidePreviewEnabled
                    ? { open: (record) => this.openSidePreview(record), state: this.sidePreview }
                    : null,
            });
        },

        async openSidePreview(record) {
            if (!record.resId) {
                return;
            }
            if (this.sidePreview.resId === record.resId) {
                return this.sidePreviewPanel?.close();
            }
            // Otro registro con el panel abierto: primero se guarda lo que estaba en el panel.
            if (this.sidePreview.resId && this.sidePreviewPanel && !(await this.sidePreviewPanel.save())) {
                return;
            }
            if (record.isDirty && (await record.isDirty())) {
                await record.save();
            }
            this.sidePreview.resId = record.resId;
        },

        get sidePreviewProps() {
            const root = this.model.root;
            const records = root.isGrouped
                ? root.groups.flatMap((group) => group.list?.records || [])
                : root.records;
            return {
                resModel: this.props.resModel,
                resId: this.sidePreview.resId,
                resIds: records.map((r) => r.resId).filter(Boolean),
                // La misma ficha que abre la pantalla (la de su acción), no la ficha estándar del modelo.
                viewId: (this.env.config.views || []).find((v) => v[1] === "form")?.[0] || false,
                context: this.props.context,
                onNavigate: (resId) => (this.sidePreview.resId = resId),
                onClose: () => {
                    this.sidePreview.resId = false;
                    root.load();
                },
                onSaved: () => root.load(),
                onReady: (panel) => (this.sidePreviewPanel = panel),
                onOpenFull: (resId) => {
                    const record = records.find((r) => r.resId === resId);
                    this.sidePreview.resId = false;
                    if (record) {
                        this.openRecord(record);
                    }
                },
            };
        },
    });
}

// Lista: el botón va junto a la casilla de selección, al inicio del renglón (siempre a la vista,
// aunque la lista se recorra a lo ancho). Si la lista no tiene casillas, va en la columna de
// «abrir» que Odoo ya trae (así no se descuadra la tabla).
patch(ListRenderer.prototype, {
    setup() {
        super.setup(...arguments);
        this.sidePreviewState = this.env.sidePreview ? useState(this.env.sidePreview.state) : null;
    },
    get hasOpenFormViewColumn() {
        return super.hasOpenFormViewColumn || Boolean(this.env.sidePreview && !this.hasSelectors);
    },
    onSidePreviewClick(record) {
        this.env.sidePreview.open(record);
    },
    onOpenFormViewCell(record, newWindow) {
        if (this.env.sidePreview && !this.props.hasOpenFormViewButton && !this.hasSelectors) {
            return this.env.sidePreview.open(record);
        }
        return this.props.onOpenFormView(record, { force: true, newWindow });
    },
});

// Tablero: el botón va en la esquina de la tarjeta.
patch(KanbanRecord.prototype, {
    setup() {
        super.setup(...arguments);
        this.sidePreviewState = this.env.sidePreview ? useState(this.env.sidePreview.state) : null;
    },
    onSidePreviewClick(ev) {
        ev.stopPropagation();
        ev.preventDefault();
        this.env.sidePreview.open(this.props.record);
    },
});

sidePreviewPatch(ListController);
sidePreviewPatch(KanbanController);

// Odoo pone el chat a un lado según el ancho de la ventana; en el panel no cabe: siempre abajo.
patch(FormRenderer.prototype, {
    mailLayout() {
        if (this.env.inSidePreview) {
            return this.mailStore ? "BOTTOM_CHATTER" : "NONE";
        }
        return super.mailLayout(...arguments);
    },
});
