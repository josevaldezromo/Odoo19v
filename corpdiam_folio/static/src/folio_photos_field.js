import { registry } from "@web/core/registry";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { FileModel } from "@web/core/file_viewer/file_model";
import {
    Many2ManyBinaryField,
    many2ManyBinaryField,
} from "@web/views/fields/many2many_binary/many2many_binary_field";

/**
 * Fotos del folio: igual que many2many_binary (subida múltiple, mismos candados), pero
 * al hacer clic en una foto se abre el visor de Odoo (pantalla completa, con flechas
 * para recorrerlas) en lugar de descargarla. El visor tiene su propio botón de descarga.
 */
export class FolioPhotosField extends Many2ManyBinaryField {
    static template = "corpdiam_folio.FolioPhotosField";

    setup() {
        super.setup();
        this.fileViewer = useFileViewer();
    }

    toFileModel(file) {
        return Object.assign(new FileModel(), {
            id: file.id,
            name: file.name,
            mimetype: file.mimetype,
            checksum: file.checksum,
        });
    }

    thumbnailUrl(file) {
        return `/web/image/${file.id}/256x256?unique=${file.checksum || ""}`;
    }

    openPreview(file) {
        const files = this.files.map((f) => this.toFileModel(f));
        this.fileViewer.open(files.find((f) => f.id === file.id), files);
    }
}

export const folioPhotosField = {
    ...many2ManyBinaryField,
    component: FolioPhotosField,
    relatedFields: [...many2ManyBinaryField.relatedFields, { name: "checksum", type: "char" }],
};

registry.category("fields").add("folio_photos", folioPhotosField);
