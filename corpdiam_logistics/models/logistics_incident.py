from odoo import _, api, fields, models

INCIDENT_TYPE_SELECTION = [
    ("missing_piece", "Pieza Faltante"),
    ("damaged", "Daño / Defecto"),
    ("wrong_cert", "Certificado Incorrecto"),
    ("customs_hold", "Retención Aduanal"),
    ("carrier_delay", "Retraso de Paquetería"),
    ("other", "Otro"),
]

INCIDENT_SEVERITY_SELECTION = [
    ("low", "Baja"),
    ("medium", "Media"),
    ("high", "Alta"),
    ("critical", "Crítica"),
]

INCIDENT_STATE_SELECTION = [
    ("open", "Abierta"),
    ("in_progress", "En Gestión"),
    ("resolved", "Resuelta"),
]


class CorpdiamLogisticsIncident(models.Model):
    _name = "corpdiam.logistics.incident"
    _description = "Incidencia / Alerta de Logística"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Incidencia", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", string="Empresa", required=True, default=lambda self: self.env.company, index=True)
    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía de Tráfico", index=True, tracking=True, ondelete="cascade")
    lot_id = fields.Many2one("stock.lot", string="Pieza (Folio / Cert.)", index=True, tracking=True)
    purchase_order_id = fields.Many2one("purchase.order", string="Orden de Compra", index=True)
    incident_type = fields.Selection(INCIDENT_TYPE_SELECTION, string="Tipo de Incidencia", required=True, default="missing_piece", tracking=True)
    severity = fields.Selection(INCIDENT_SEVERITY_SELECTION, string="Severidad", required=True, default="high", tracking=True)
    state = fields.Selection(INCIDENT_STATE_SELECTION, string="Estado", required=True, default="open", index=True, tracking=True)
    responsible_id = fields.Many2one("res.users", string="Responsable", default=lambda self: self.env.user, tracking=True)
    description = fields.Text(string="Descripción", required=True)
    resolution_note = fields.Text(string="Resolución / Acciones Tomadas")
    date_resolved = fields.Datetime(string="Fecha Resolución", readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.logistics.incident") or "INC-0001"
        records = super().create(vals_list)
        for rec in records:
            if rec.shipment_id:
                rec.shipment_id.sudo().message_post(
                    body=_("⚠️ Incidencia <b>%s</b> abierta (%s): %s")
                    % (rec.name, dict(INCIDENT_TYPE_SELECTION).get(rec.incident_type, rec.incident_type), rec.description)
                )
        return records

    def action_resolve(self, note=None):
        now = fields.Datetime.now()
        for rec in self:
            vals = {"state": "resolved", "date_resolved": now}
            if note:
                vals["resolution_note"] = note
            rec.write(vals)
            if rec.shipment_id:
                rec.shipment_id.sudo().message_post(
                    body=_("✅ Incidencia <b>%s</b> resuelta%s.")
                    % (rec.name, f": {note}" if note else "")
                )

    def action_reopen(self):
        self.write({"state": "open", "date_resolved": False})
