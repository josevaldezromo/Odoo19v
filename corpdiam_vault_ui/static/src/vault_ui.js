/** @odoo-module **/
// Desarrollado por Carolina Ruiz (Corpdiam).
import { useState } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { GemCatalogAction } from "@corpdiam_gem_vault/gem_catalog/gem_catalog_action";
import { GemSoldCatalogAction } from "@corpdiam_gem_vault/gem_sold/gem_sold_action";

// Formas abreviadas de los proveedores (RD, OV…) y en mayúsculas (ROUND) → como en el Catálogo.
const SHAPES = {
    RD: "Round", BR: "Round", ROUND: "Round", OV: "Oval", OVAL: "Oval", EM: "Emerald", EMERALD: "Emerald",
    CU: "Cushion", CUS: "Cushion", CUSHION: "Cushion", PR: "Princess", PRINCESS: "Princess", PS: "Pear",
    PE: "Pear", PEAR: "Pear", RA: "Radiant", RAD: "Radiant", RADIANT: "Radiant", MQ: "Marquise",
    MARQUISE: "Marquise", HS: "Heart", HT: "Heart", HEART: "Heart", AS: "Asscher", ASSCHER: "Asscher",
    BG: "Baguette", BAGUETTE: "Baguette", TR: "Trillion", TRILLION: "Trillion",
};

/** Achica la foto en el navegador antes de subirla (las del celular pesan varios MB). */
function cdShrinkPhoto(file, maxSide = 1600) {
    return new Promise((resolve, reject) => {
        const url = URL.createObjectURL(file);
        const img = new Image();
        img.onload = () => {
            const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
            const canvas = document.createElement("canvas");
            canvas.width = Math.round(img.width * scale);
            canvas.height = Math.round(img.height * scale);
            const ctx = canvas.getContext("2d");
            ctx.fillStyle = "#ffffff";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            URL.revokeObjectURL(url);
            resolve(canvas.toDataURL("image/jpeg", 0.88));
        };
        img.onerror = () => {
            URL.revokeObjectURL(url);
            reject(new Error("No se pudo abrir la foto"));
        };
        img.src = url;
    });
}

const UNIT_NAMES = { unidades: ["unidad", "unidades"], units: ["unidad", "unidades"], "units(s)": ["unidad", "unidades"] };

patch(GemCatalogAction.prototype, {
    setup() {
        super.setup(...arguments);
        this.cdUi = Boolean(session.corpdiam_vault_ui);
        if (this.cdUi) {
            this.state.showAdvancedFilters = false;
        }
        // Foto rápida (Inventario y Logística): «Agregar foto» en la tarjeta y botón «Sin foto · N».
        this.cdQuickPhoto = Boolean(session.corpdiam_vault_quick_photo);
        this.cdPhoto = useState({ uploading: {}, count: null });
    },

    async loadCatalog(append = false) {
        await super.loadCatalog(...arguments);
        if (this.cdQuickPhoto && !append) {
            this.cdRefreshPhotoCount();
        }
    },

    async cdRefreshPhotoCount() {
        const filters = { ...this.state.filters };
        delete filters.cd_missing_photo;
        this.cdPhoto.count = await this.orm.call("stock.lot", "cd_missing_photo_count", [filters]);
    },

    cdToggleMissingPhoto() {
        this.state.filters.cd_missing_photo = !this.state.filters.cd_missing_photo;
        this.loadCatalog();
    },

    async cdOnQuickPhoto(item, ev) {
        const file = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        if (!file || this.cdPhoto.uploading[item.id]) {
            return;
        }
        this.cdPhoto.uploading[item.id] = true;
        try {
            let photo;
            try {
                photo = await cdShrinkPhoto(file);
            } catch {
                this.env.services.notification.add("No se pudo abrir esa foto. Intenta con otra (JPG o PNG).", {
                    type: "danger",
                });
                return;
            }
            const res = await this.orm.call("stock.lot", "cd_set_quick_photo", [[item.id], photo]);
            item.image_url = res.image_url;
            if (this.cdPhoto.count) {
                this.cdPhoto.count -= 1;
            }
            this.env.services.notification.add(`Foto guardada · ${item.name}`, { type: "success" });
        } finally {
            delete this.cdPhoto.uploading[item.id];
        }
    },

    /**
     * Color y claridad por rango, como en los cotizadores de los proveedores: con D elegido,
     * tocar G prende también E y F. Tocar uno ya elegido solo lo apaga. Los colores fancy
     * (Yellow, Pink…) y los de gema no son escala: se eligen sueltos como antes.
     */
    toggleMultiFilter(key, value) {
        const arr = this.state.filters[key];
        if (!this.cdUi || !["colors", "clarities"].includes(key) || !Array.isArray(arr) || arr.includes(value)) {
            return super.toggleMultiFilter(...arguments);
        }
        const scales = (key === "colors"
            ? [this.diamondColors, this.meleeWhiteColors]
            : [this.diamondClarities, this.meleeClarities]
        ).filter((s) => Array.isArray(s) && s.includes(value));
        // La escala de la pantalla actual: la que ya tiene más valores elegidos.
        let scale = null;
        let best = 0;
        for (const s of scales) {
            const n = arr.filter((v) => s.includes(v)).length;
            if (n > best) {
                scale = s;
                best = n;
            }
        }
        if (!scale) {
            return super.toggleMultiFilter(...arguments);
        }
        const idx = [scale.indexOf(value), ...arr.filter((v) => scale.includes(v)).map((v) => scale.indexOf(v))];
        for (const v of scale.slice(Math.min(...idx), Math.max(...idx) + 1)) {
            if (!arr.includes(v)) {
                arr.push(v);
            }
        }
        this.loadCatalog();
    },

    enterCategory(kind) {
        super.enterCategory(...arguments);
        if (this.cdUi) {
            // Filtros avanzados plegados: primero se ven las piezas; «Filtros» los abre.
            this.state.showAdvancedFilters = false;
        }
    },

    cdShape(shape) {
        const raw = (shape || "").trim();
        return SHAPES[raw.toUpperCase()] || raw;
    },

    cdGrade(entry) {
        return [entry.color, entry.clarity].filter((v) => v).join(" ");
    },

    cdPieces(count) {
        const n = Number(count || 0);
        return `${n} ${n === 1 ? "pieza" : "piezas"}`;
    },

    /** «1 unidad», «3 unidades», «0.50 ct»: en lugar de «1 Unidades». */
    cdQty(item) {
        const qty = Number(item.qty_available || 0);
        const uom = (item.uom_name || "").trim();
        const names = UNIT_NAMES[uom.toLowerCase()];
        const shown = Number.isInteger(qty) ? String(qty) : qty.toFixed(2);
        if (names) {
            return `${shown} ${qty === 1 ? names[0] : names[1]}`;
        }
        return `${shown} ${uom.toLowerCase()}`.trim();
    },
});

// Vendidos & Resurtido: el mismo diseño (colores tranquilos, claro y oscuro) cuando el Catálogo nuevo está encendido.
patch(GemSoldCatalogAction.prototype, {
    setup() {
        super.setup(...arguments);
        this.cdUi = Boolean(session.corpdiam_vault_ui);
    },
});
