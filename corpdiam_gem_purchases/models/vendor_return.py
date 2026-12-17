from odoo import _, api, fields, models
from odoo.exceptions import UserError

RMA_REASON_SELECTION = [
    ("broken", "Llegó rota / dañada"),
    ("defect", "Defecto de calidad / fabricación"),
    ("wrong_gold_color", "Color de oro incorrecto"),
    ("wrong_spec", "Especificación / Certificado incorrecto"),
    ("other", "Otro"),
]

RMA_RESOLUTION_SELECTION = [
    ("pending", "Por Definir"),
    ("replacement", "Reemplazo de Pieza"),
    ("credit_note", "Nota de Crédito"),
    ("refund", "Reembolso"),
]

RMA_STATE_SELECTION = [
    ("reported", "Reportada"),
    ("ready_to_ship", "Lista para Envío"),
    ("shipped", "Enviada a Proveedor"),
    ("resolved", "Resuelta"),
    ("cancel", "Cancelada"),
]


class CorpdiamVendorReturn(models.Model):
    _name = "corpdiam.vendor.return"
    _description = "Devolución a Proveedor por Defecto / Error (RMA)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Devolución", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    partner_id = fields.Many2one("res.partner", string="Proveedor", required=True, index=True, tracking=True)
    lot_id = fields.Many2one("stock.lot", string="Pieza (Folio / Cert.)", index=True, tracking=True)
    folio_ref = fields.Char(string="Folio / Referencia Pieza", tracking=True)
    purchase_order_id = fields.Many2one("purchase.order", string="Orden de Compra Origen", index=True, tracking=True)
    memo_id = fields.Many2one("corpdiam.vendor.memo", string="Memo Origen", index=True)
    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía de Devolución")

    reason = fields.Selection(RMA_REASON_SELECTION, string="Motivo", required=True, default="defect", tracking=True)
    description = fields.Text(string="Detalle del Defecto / Error", required=True)
    evidence_image = fields.Image(string="Foto Evidencia", max_width=1024, max_height=1024)

    resolution_type = fields.Selection(
        RMA_RESOLUTION_SELECTION,
        string="Resolución Acordada",
        default="pending",
        tracking=True,
    )
    state = fields.Selection(
        RMA_STATE_SELECTION,
        string="Estado",
        required=True,
        default="reported",
        index=True,
        tracking=True,
    )
    tracking_return = fields.Char(string="Tracking de Devolución", tracking=True)
    date_reported = fields.Date(string="Fecha Reporte", default=fields.Date.context_today, readonly=True)
    date_resolved = fields.Date(string="Fecha Resolución", readonly=True)
    resolution_notes = fields.Text(string="Notas de Resolución")
    responsible_id = fields.Many2one("res.users", string="Responsable", default=lambda self: self.env.user, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.vendor.return") or "DEV-0001"
        records = super().create(vals_list)
        for rec in records:
            if rec.purchase_order_id:
                rec.purchase_order_id.sudo().message_post(
                    body=_("↩️ Devolución a proveedor <b>%s</b> abierta (%s): %s")
                    % (rec.name, dict(RMA_REASON_SELECTION).get(rec.reason, rec.reason), rec.description)
                )
        return records

    def action_mark_ready(self):
        self.write({"state": "ready_to_ship"})

    def action_mark_shipped(self, tracking=""):
        for rec in self:
            vals = {"state": "shipped"}
            if (tracking or "").strip():
                vals["tracking_return"] = tracking.strip()
            rec.write(vals)
            if rec.lot_id:
                rec.lot_id.sudo().write({"gem_state": "returned"})
            rec.message_post(
                body=_("📦 Devolución <b>%s</b> enviada a proveedor%s.")
                % (rec.name, f" (Tracking: {rec.tracking_return})" if rec.tracking_return else "")
            )

    def action_resolve(self, resolution_type=None, notes=""):
        today = fields.Date.context_today(self)
        for rec in self:
            vals = {"state": "resolved", "date_resolved": today}
            if resolution_type and resolution_type in dict(RMA_RESOLUTION_SELECTION):
                vals["resolution_type"] = resolution_type
            elif rec.resolution_type == "pending":
                vals["resolution_type"] = "replacement"
            if (notes or "").strip():
                vals["resolution_notes"] = notes.strip()
            rec.write(vals)
            res_label = dict(RMA_RESOLUTION_SELECTION).get(rec.resolution_type, rec.resolution_type)
            rec.message_post(body=_("✅ Devolución <b>%s</b> resuelta vía <b>%s</b>.") % (rec.name, res_label))

    def action_cancel(self):
        self.write({"state": "cancel"})

    def _serialize_return(self):
        self.ensure_one()
        reason_labels = dict(RMA_REASON_SELECTION)
        res_labels = dict(RMA_RESOLUTION_SELECTION)
        state_labels = dict(RMA_STATE_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "partner_id": self.partner_id.id,
            "partner_name": self.partner_id.display_name,
            "lot_id": self.lot_id.id if self.lot_id else False,
            "lot_name": self.lot_id.name if self.lot_id else (self.folio_ref or "—"),
            "po_id": self.purchase_order_id.id if self.purchase_order_id else False,
            "po_name": self.purchase_order_id.name if self.purchase_order_id else "",
            "reason": self.reason,
            "reason_label": reason_labels.get(self.reason, self.reason),
            "description": self.description or "",
            "resolution_type": self.resolution_type,
            "resolution_label": res_labels.get(self.resolution_type, ""),
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "tracking_return": self.tracking_return or "",
            "date_reported": self.date_reported.isoformat() if self.date_reported else "",
            "date_resolved": self.date_resolved.isoformat() if self.date_resolved else "",
            "resolution_notes": self.resolution_notes or "",
            "responsible_name": self.responsible_id.name if self.responsible_id else "",
        }

    @api.model
    def action_purchase_returns_data(self, state_filter="open"):
        company_ids = self.env.companies.ids
        recs = self.search([("company_id", "in", company_ids)], order="id desc", limit=120)
        filtered = recs
        if state_filter == "open":
            filtered = recs.filtered(lambda r: r.state not in ("resolved", "cancel"))
        elif state_filter == "resolved":
            filtered = recs.filtered(lambda r: r.state == "resolved")
        kpis = {
            "open_count": len(recs.filtered(lambda r: r.state not in ("resolved", "cancel"))),
            "shipped_count": len(recs.filtered(lambda r: r.state == "shipped")),
            "resolved_count": len(recs.filtered(lambda r: r.state == "resolved")),
        }
        return {
            "returns": [r._serialize_return() for r in filtered[:80]],
            "kpis": kpis,
        }

    @api.model
    def action_purchase_create_return(self, payload):
        payload = payload or {}
        partner_id = int(payload.get("partner_id") or 0)
        desc = (payload.get("description") or "").strip()
        if not partner_id or not desc:
            raise UserError(_("Selecciona el proveedor y describe el defecto o error de la pieza."))
        rec = self.create({
            "partner_id": partner_id,
            "lot_id": int(payload["lot_id"]) if payload.get("lot_id") else False,
            "folio_ref": (payload.get("folio_ref") or "").strip() or False,
            "purchase_order_id": int(payload["purchase_order_id"]) if payload.get("purchase_order_id") else False,
            "reason": payload.get("reason") or "defect",
            "description": desc,
            "resolution_type": payload.get("resolution_type") or "pending",
        })
        return rec._serialize_return()

    @api.model
    def action_purchase_return_transition(self, return_id, action_name, extra=""):
        rec = self.browse(int(return_id))
        if not rec.exists():
            raise UserError(_("Devolución no encontrada."))
        if action_name == "ready":
            rec.action_mark_ready()
        elif action_name == "ship":
            rec.action_mark_shipped(tracking=extra)
        elif action_name in ("replacement", "credit_note", "refund"):
            rec.action_resolve(resolution_type=action_name, notes=extra)
        elif action_name == "cancel":
            rec.action_cancel()
        else:
            raise UserError(_("Acción de devolución no válida."))
        return rec._serialize_return()
