from odoo import _, api, fields, models
from odoo.exceptions import UserError

PEDIMENTO_STATE_SELECTION = [
    ("draft", "En Trámite"),
    ("validated", "Validado SAT"),
    ("closed", "Archivado"),
]


class CorpdiamCustomsPedimento(models.Model):
    _name = "corpdiam.customs.pedimento"
    _description = "Pedimento Aduanal SAT"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "pedimento_date desc, id desc"

    name = fields.Char(string="Número de Pedimento SAT", required=True, index=True, tracking=True)
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    pedimento_date = fields.Date(string="Fecha Pedimento", required=True, default=fields.Date.context_today, tracking=True)
    customs_office = fields.Char(string="Aduana (ej. AICM / MTY / Laredo)", tracking=True)
    customs_broker_id = fields.Many2one("res.partner", string="Agente Aduanal", tracking=True)
    shipment_ids = fields.Many2many(
        "corpdiam.gem.shipment",
        "corpdiam_pedimento_shipment_rel",
        "pedimento_id",
        "shipment_id",
        string="Guías de Tráfico Ligadas",
    )
    vendor_bill_id = fields.Many2one(
        "account.move",
        string="Factura Agente Aduanal",
        domain=[("move_type", "=", "in_invoice")],
        tracking=True,
    )
    igi_amount_mxn = fields.Float(string="IGI (MXN)", digits="Product Price")
    iva_amount_mxn = fields.Float(string="IVA Importación (MXN)", digits="Product Price")
    dta_amount_mxn = fields.Float(string="DTA / Prevalidación (MXN)", digits="Product Price")
    broker_fee_mxn = fields.Float(string="Honorarios Agente (MXN)", digits="Product Price")
    total_customs_mxn = fields.Float(string="Total Aduana (MXN)", compute="_compute_total_customs", store=True)
    state = fields.Selection(PEDIMENTO_STATE_SELECTION, string="Estado", required=True, default="draft", index=True, tracking=True)
    notes = fields.Text(string="Notas")

    @api.depends("igi_amount_mxn", "iva_amount_mxn", "dta_amount_mxn", "broker_fee_mxn")
    def _compute_total_customs(self):
        for rec in self:
            rec.total_customs_mxn = round(
                (rec.igi_amount_mxn or 0.0)
                + (rec.iva_amount_mxn or 0.0)
                + (rec.dta_amount_mxn or 0.0)
                + (rec.broker_fee_mxn or 0.0),
                2,
            )

    def action_validate(self):
        self.write({"state": "validated"})
        for rec in self:
            for sh in rec.shipment_ids:
                sh.sudo().message_post(
                    body=_("🏛️ Pedimento SAT <b>%s</b> validado y ligado a esta guía (Total aduana: $%.2f MXN).")
                    % (rec.name, rec.total_customs_mxn)
                )

    def action_close(self):
        self.write({"state": "closed"})

    def _serialize_pedimento(self):
        self.ensure_one()
        st_labels = dict(PEDIMENTO_STATE_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "pedimento_date": self.pedimento_date.isoformat() if self.pedimento_date else "",
            "customs_office": self.customs_office or "",
            "broker_name": self.customs_broker_id.display_name if self.customs_broker_id else "—",
            "shipment_names": [s.name for s in self.shipment_ids],
            "vendor_bill_name": self.vendor_bill_id.name if self.vendor_bill_id else "",
            "igi_amount_mxn": round(self.igi_amount_mxn or 0.0, 2),
            "iva_amount_mxn": round(self.iva_amount_mxn or 0.0, 2),
            "dta_amount_mxn": round(self.dta_amount_mxn or 0.0, 2),
            "broker_fee_mxn": round(self.broker_fee_mxn or 0.0, 2),
            "total_customs_mxn": self.total_customs_mxn,
            "state": self.state,
            "state_label": st_labels.get(self.state, self.state),
        }

    @api.model
    def action_pedimentos_data(self, search=""):
        company_ids = self.env.companies.ids
        recs = self.search([("company_id", "in", company_ids)], order="pedimento_date desc, id desc", limit=100)
        q = (search or "").strip().lower()
        if q:
            recs = recs.filtered(
                lambda r: q in (r.name or "").lower()
                or q in (r.customs_office or "").lower()
                or q in (r.customs_broker_id.display_name or "").lower()
                or any(q in (s.name or "").lower() for s in r.shipment_ids)
            )
        return [r._serialize_pedimento() for r in recs[:80]]

    @api.model
    def action_create_pedimento(self, payload):
        payload = payload or {}
        num = (payload.get("name") or "").strip()
        if not num:
            raise UserError(_("Captura el número de Pedimento SAT."))
        vals = {
            "name": num,
            "pedimento_date": payload.get("pedimento_date") or fields.Date.context_today(self),
            "customs_office": (payload.get("customs_office") or "").strip() or False,
            "customs_broker_id": int(payload["customs_broker_id"]) if payload.get("customs_broker_id") else False,
            "igi_amount_mxn": float(payload.get("igi_amount_mxn") or 0.0),
            "iva_amount_mxn": float(payload.get("iva_amount_mxn") or 0.0),
            "dta_amount_mxn": float(payload.get("dta_amount_mxn") or 0.0),
            "broker_fee_mxn": float(payload.get("broker_fee_mxn") or 0.0),
            "notes": (payload.get("notes") or "").strip() or False,
        }
        if payload.get("shipment_id"):
            vals["shipment_ids"] = [(6, 0, [int(payload["shipment_id"])])]
        rec = self.create(vals)
        return rec._serialize_pedimento()

    @api.model
    def action_pedimento_validate(self, ped_id):
        rec = self.browse(int(ped_id))
        if not rec.exists():
            raise UserError(_("Pedimento no encontrado."))
        rec.action_validate()
        return rec._serialize_pedimento()
