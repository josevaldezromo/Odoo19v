import base64
import csv
import io

from odoo import _, fields, models
from odoo.exceptions import UserError

KIND_ALIASES = {
    "001": "diamond_nat",
    "diamante": "diamond_nat",
    "natural": "diamond_nat",
    "diamond_nat": "diamond_nat",
    "lab": "diamond_lab",
    "lab_grown": "diamond_lab",
    "diamond_lab": "diamond_lab",
    "002": "gem",
    "gema": "gem",
    "gem": "gem",
    "003": "melee",
    "melee": "melee",
    "004": "jewelry",
    "joyeria": "jewelry",
    "joyería": "jewelry",
    "jewelry": "jewelry",
}

MASTER_XMLID_BY_KIND = {
    "diamond_nat": "corpdiam_gem_vault.product_master_diamond_natural",
    "diamond_lab": "corpdiam_gem_vault.product_master_diamond_lab",
    "gem": "corpdiam_gem_vault.product_master_gem",
    "melee": "corpdiam_gem_vault.product_master_melee",
    "jewelry": "corpdiam_gem_vault.product_master_jewelry",
}


class CorpdiamGemImportWizard(models.TransientModel):
    _name = "corpdiam.gem.import.wizard"
    _description = "Carga Masiva de Gemas / Inventario Vault (CSV)"

    csv_file = fields.Binary(string="Archivo CSV")
    csv_filename = fields.Char(string="Nombre archivo")
    csv_text = fields.Text(
        string="O pega aquí el CSV",
        help="Columnas: tipo,folio,certificado,lab,forma,quilates,color,claridad,largo_mm,ancho_mm,alto_mm,costo_mxn,precio_oro,ubicacion,cantidad,memo",
    )
    location_id = fields.Many2one(
        "stock.location",
        string="Ubicación de Almacén Destino",
        domain="[('usage', '=', 'internal')]",
        default=lambda self: self._default_location_id(),
        required=True,
    )

    def _default_location_id(self):
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        return wh.lot_stock_id.id if wh else False

    def _get_csv_content(self):
        if self.csv_file:
            return base64.b64decode(self.csv_file).decode("utf-8-sig", errors="replace")
        if self.csv_text and self.csv_text.strip():
            return self.csv_text.strip()
        raise UserError(_("Sube un archivo CSV o pega los renglones en el cuadro de texto."))

    def _parse_float(self, val, default=0.0):
        try:
            s = str(val or "").replace("$", "").replace(",", "").strip()
            return float(s) if s else default
        except ValueError:
            return default

    def action_import_gems(self):
        self.ensure_one()
        raw = self._get_csv_content()
        reader = csv.DictReader(io.StringIO(raw))
        if not reader.fieldnames:
            raise UserError(_("El CSV no contiene encabezados válidos."))

        Lot = self.env["stock.lot"]
        Quant = self.env["stock.quant"].with_context(inventory_mode=True)
        created_count = 0

        for idx, row in enumerate(reader, start=2):
            norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            if not any(norm.values()):
                continue
            tipo_raw = (
                norm.get("tipo")
                or norm.get("producto_id")
                or norm.get("pedido")
                or norm.get("grupo1")
                or norm.get("nat/lab")
                or norm.get("stonetype")
                or "diamond_nat"
            )
            kind = KIND_ALIASES.get(tipo_raw.lower(), "diamond_nat")
            if kind == "diamond_nat" and (norm.get("stonetype") or norm.get("nat/lab") or "").lower() == "lab":
                kind = "diamond_lab"
            tmpl = self.env.ref(MASTER_XMLID_BY_KIND[kind], raise_if_not_found=False)
            if not tmpl or not tmpl.product_variant_id:
                raise UserError(_("Falta producto maestro para el tipo %s.") % kind)
            product = tmpl.product_variant_id

            is_memo = norm.get("memo", "").lower() in ("1", "true", "si", "sí", "memo", "yes")
            cost_mxn = self._parse_float(norm.get("costo_mxn") or norm.get("costo"), 0.0)
            if cost_mxn <= 0:
                cost_usd = self._parse_float(norm.get("costousd") or norm.get("costo usd"), 0.0)
                if cost_usd > 0:
                    cost_mxn = round(cost_usd * 20.0, 2)
            price_oro = self._parse_float(
                norm.get("precio_oro") or norm.get("preciocliente") or norm.get("precio oro (mxn)") or norm.get("precio"),
                0.0,
            )
            # Treat placeholder $1.00 as Por cotizar (0.0)
            if 0 < price_oro <= 1.0:
                price_oro = 0.0
            price_aaa = self._parse_float(norm.get("precio_aaa") or norm.get("precio aaa (mxn)"), 0.0)
            carat = self._parse_float(
                norm.get("quilates") or norm.get("ctw") or norm.get("ct") or norm.get("peso (ct)"),
                0.0,
            )
            qty = self._parse_float(norm.get("cantidad"), carat if kind == "melee" and carat > 0 else 1.0)
            if kind != "melee":
                qty = 1.0

            cert_raw = (norm.get("certificado") or norm.get("numerodecertificado") or "").strip()
            if cert_raw.upper() in ("NA", "N/A", "-", "NONE"):
                cert_raw = ""
            default_lab = "NONE" if kind in ("jewelry", "melee") or not cert_raw else "GIA"
            lab_raw = (norm.get("lab") or default_lab).upper()
            lab_val = lab_raw if lab_raw in ("GIA", "IGI", "HRD", "GCAL", "NONE") else "NONE"

            folio_raw = (
                norm.get("folio")
                or norm.get("stock_id")
                or norm.get("folioventas")
                or norm.get("código inv.")
                or norm.get("codigo inv.")
                or ""
            ).strip()
            desc_raw = (norm.get("descripcion") or norm.get("descripción") or "").strip()
            subfam_raw = (norm.get("subfamilia") or "").strip()
            jewelry_group = subfam_raw if kind == "jewelry" else (norm.get("grupo") or "").strip()
            subfamily_val = (desc_raw[:120] if (kind == "jewelry" and desc_raw) else subfam_raw) or False
            img_ref = (norm.get("imgref") or norm.get("url_foto") or "").strip()
            supplier_sku = (
                norm.get("sku_proveedor")
                or norm.get("foliocotización")
                or norm.get("foliocotizacion")
                or ""
            ).strip()

            lot_vals = {
                "name": folio_raw or "New",
                "product_id": product.id,
                "company_id": self.env.company.id,
                "gem_cert_number": cert_raw or False,
                "gem_lab": lab_val,
                "gem_shape": norm.get("forma") or False,
                "gem_carat": carat,
                "gem_color": norm.get("color") or False,
                "gem_clarity": norm.get("claridad") or norm.get("clarity") or False,
                "gem_cut": norm.get("corte") or False,
                "gem_polish": norm.get("pulido") or norm.get("polish") or False,
                "gem_symmetry": norm.get("simetria") or norm.get("symm") or False,
                "gem_fluorescence": norm.get("fluorescencia") or norm.get("fl") or False,
                "gem_length_mm": self._parse_float(norm.get("largo_mm") or norm.get("lenght") or norm.get("length (mm)")),
                "gem_width_mm": self._parse_float(norm.get("ancho_mm") or norm.get("width") or norm.get("width (mm)")),
                "gem_depth_mm": self._parse_float(norm.get("alto_mm") or norm.get("profundidad_mm") or norm.get("height") or norm.get("depth (mm)")),
                "gem_subfamily": subfamily_val,
                "gem_jewelry_group": jewelry_group or False,
                "gem_metal": norm.get("metal") or False,
                "gem_gold_karat": norm.get("kw") or norm.get("kilates_oro") or False,
                "gem_ring_size": norm.get("talla") or False,
                "gem_stone_origin": norm.get("origen") or False,
                "gem_supplier_sku": supplier_sku or False,
                "gem_image_url": img_ref if img_ref.startswith("http") else False,
                "note": desc_raw or norm.get("comentarios") or "",
                "gem_price_oro": price_oro,
                "gem_price_aaa": price_aaa,
                "gem_memo_price_mxn": price_oro if is_memo else 0.0,
                "gem_is_memo": is_memo,
                "gem_state": "memo" if is_memo else "available",
                "gem_physical_location": norm.get("ubicacion") or norm.get("ubicación") or False,
                "standard_price": cost_mxn,
            }
            lot = Lot.create(lot_vals)

            if qty > 0:
                quant = Quant.create({
                    "product_id": product.id,
                    "location_id": self.location_id.id,
                    "lot_id": lot.id,
                    "inventory_quantity": qty,
                })
                quant.action_apply_inventory()
                if cost_mxn > 0:
                    lot.sudo().write({"standard_price": cost_mxn})
            created_count += 1

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Carga masiva completada"),
                "message": _("Se importaron %s pieza(s) al Catálogo de Gemas con valuación individual.") % created_count,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
