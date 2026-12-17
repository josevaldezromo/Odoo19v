from odoo import _, api, fields, models
from odoo.exceptions import UserError

OUTBOUND_CARRIER_SELECTION = [
    ("fedex", "FedEx"),
    ("ups", "UPS"),
    ("dhl", "DHL"),
    ("estafeta", "Estafeta"),
    ("malca_amit", "Malca-Amit"),
    ("mensajeria", "Mensajería Local"),
    ("entrega_oficina", "Entrega en Oficina"),
]

OUTBOUND_STATE_SELECTION = [
    ("draft", "Preparando"),
    ("shipped", "Enviado"),
    ("delivered", "Entregado"),
    ("incident", "Incidencia"),
    ("cancel", "Cancelado"),
]

TRACKING_URL_TEMPLATES = {
    "fedex": "https://www.fedex.com/fedextrack/?trknbr=%s",
    "ups": "https://www.ups.com/track?tracknum=%s",
    "dhl": "https://www.dhl.com/mx-es/home/rastreo.html?tracking-id=%s",
    "estafeta": "https://cs.estafeta.com/es/Tracking/searchByGet?wayBill=%s",
}


class CorpdiamClientShipment(models.Model):
    _name = "corpdiam.client.shipment"
    _description = "Envío Outbound a Cliente"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Envío", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    sale_order_id = fields.Many2one("sale.order", string="Orden de Venta", index=True, tracking=True)
    partner_id = fields.Many2one("res.partner", string="Cliente", required=True, index=True, tracking=True)
    salesperson_id = fields.Many2one(
        "res.users",
        string="Vendedora",
        default=lambda self: self.env.user,
        tracking=True,
    )
    lot_ids = fields.Many2many(
        "stock.lot",
        "corpdiam_client_shipment_lot_rel",
        "client_shipment_id",
        "lot_id",
        string="Piezas Enviadas",
    )
    carrier = fields.Selection(OUTBOUND_CARRIER_SELECTION, string="Paquetería", required=True, default="fedex", tracking=True)
    tracking_number = fields.Char(string="Número de Guía / Tracking", tracking=True, index=True)
    tracking_url = fields.Char(string="Link de Rastreo", compute="_compute_tracking_url")
    shipping_cost_mxn = fields.Float(string="Costo de Envío (MXN)", digits="Product Price", tracking=True)
    insured_value_mxn = fields.Float(string="Valor Asegurado (MXN)", digits="Product Price")
    destination_city = fields.Char(string="Ciudad / Destino")
    recipient_name = fields.Char(string="Recibió")
    state = fields.Selection(OUTBOUND_STATE_SELECTION, string="Estado", required=True, default="draft", index=True, tracking=True)
    date_shipped = fields.Datetime(string="Fecha Envío", readonly=True, tracking=True)
    date_delivered = fields.Datetime(string="Fecha Entrega", readonly=True, tracking=True)
    delivery_signature = fields.Binary(string="Firma de Entrega")
    delivery_photo = fields.Image(string="Foto de Entrega", max_width=1024, max_height=1024)
    notes = fields.Text(string="Notas")

    @api.depends("carrier", "tracking_number")
    def _compute_tracking_url(self):
        for rec in self:
            tpl = TRACKING_URL_TEMPLATES.get(rec.carrier)
            if tpl and rec.tracking_number:
                rec.tracking_url = tpl % rec.tracking_number.strip()
            else:
                rec.tracking_url = ""

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.client.shipment") or "ENV-0001"
            if vals.get("sale_order_id") and not vals.get("partner_id"):
                so = self.env["sale.order"].browse(int(vals["sale_order_id"]))
                if so.exists():
                    vals["partner_id"] = so.partner_id.id
                    if so.user_id and not vals.get("salesperson_id"):
                        vals["salesperson_id"] = so.user_id.id
        return super().create(vals_list)

    def action_mark_shipped(self):
        now = fields.Datetime.now()
        for rec in self:
            rec.write({"state": "shipped", "date_shipped": now})
            msg = _("📦 Envío a cliente <b>%s</b> despachado vía %s%s (Costo: $%.2f MXN).") % (
                rec.name,
                dict(OUTBOUND_CARRIER_SELECTION).get(rec.carrier, rec.carrier),
                f" · Guía: {rec.tracking_number}" if rec.tracking_number else "",
                rec.shipping_cost_mxn or 0.0,
            )
            rec.message_post(body=msg)
            if rec.sale_order_id:
                rec.sale_order_id.sudo().message_post(body=msg)

    def action_mark_delivered(self, recipient_name=""):
        now = fields.Datetime.now()
        for rec in self:
            vals = {"state": "delivered", "date_delivered": now}
            if (recipient_name or "").strip():
                vals["recipient_name"] = recipient_name.strip()
            rec.write(vals)
            msg = _("✅ Envío <b>%s</b> entregado al cliente%s.") % (
                rec.name,
                f" (Recibió: {rec.recipient_name})" if rec.recipient_name else "",
            )
            rec.message_post(body=msg)
            if rec.sale_order_id:
                rec.sale_order_id.sudo().message_post(body=msg)

    def action_cancel(self):
        self.write({"state": "cancel"})

    def _serialize_client_shipment(self):
        self.ensure_one()
        carrier_labels = dict(OUTBOUND_CARRIER_SELECTION)
        state_labels = dict(OUTBOUND_STATE_SELECTION)
        return {
            "id": self.id,
            "name": self.name,
            "sale_order_id": self.sale_order_id.id if self.sale_order_id else False,
            "sale_order_name": self.sale_order_id.name if self.sale_order_id else "",
            "partner_id": self.partner_id.id,
            "partner_name": self.partner_id.display_name,
            "salesperson_name": self.salesperson_id.name if self.salesperson_id else "",
            "lot_names": [l.name for l in self.lot_ids],
            "lot_count": len(self.lot_ids),
            "carrier": self.carrier,
            "carrier_label": carrier_labels.get(self.carrier, self.carrier),
            "tracking_number": self.tracking_number or "",
            "tracking_url": self.tracking_url or "",
            "shipping_cost_mxn": round(self.shipping_cost_mxn or 0.0, 2),
            "insured_value_mxn": round(self.insured_value_mxn or 0.0, 2),
            "destination_city": self.destination_city or "",
            "recipient_name": self.recipient_name or "",
            "state": self.state,
            "state_label": state_labels.get(self.state, self.state),
            "date_shipped": fields.Datetime.to_string(self.date_shipped)[:16] if self.date_shipped else "",
            "date_delivered": fields.Datetime.to_string(self.date_delivered)[:16] if self.date_delivered else "",
        }

    @api.model
    def action_client_shipments_data(self, state_filter="active", search=""):
        company_ids = self.env.companies.ids
        recs = self.search([("company_id", "in", company_ids)], order="id desc", limit=150)
        filtered = recs
        if state_filter == "active":
            filtered = recs.filtered(lambda r: r.state in ("draft", "shipped", "incident"))
        elif state_filter == "delivered":
            filtered = recs.filtered(lambda r: r.state == "delivered")
        q = (search or "").strip().lower()
        if q:
            filtered = filtered.filtered(
                lambda r: q in (r.name or "").lower()
                or q in (r.tracking_number or "").lower()
                or q in (r.partner_id.display_name or "").lower()
                or q in (r.sale_order_id.name or "").lower()
            )
        kpis = {
            "active_count": len(recs.filtered(lambda r: r.state in ("draft", "shipped", "incident"))),
            "shipped_count": len(recs.filtered(lambda r: r.state == "shipped")),
            "delivered_count": len(recs.filtered(lambda r: r.state == "delivered")),
            "total_cost_mxn": round(sum(recs.filtered(lambda r: r.state != "cancel").mapped("shipping_cost_mxn")), 2),
        }
        return {"shipments": [r._serialize_client_shipment() for r in filtered[:80]], "kpis": kpis}

    @api.model
    def action_create_client_shipment(self, payload):
        payload = payload or {}
        partner_id = int(payload.get("partner_id") or 0)
        so_id = int(payload.get("sale_order_id") or 0)
        if not partner_id and not so_id:
            raise UserError(_("Selecciona el cliente o la orden de venta para crear el envío."))
        vals = {
            "partner_id": partner_id or False,
            "sale_order_id": so_id or False,
            "salesperson_id": int(payload.get("salesperson_id") or self.env.user.id),
            "carrier": payload.get("carrier") or "fedex",
            "tracking_number": (payload.get("tracking_number") or "").strip() or False,
            "shipping_cost_mxn": float(payload.get("shipping_cost_mxn") or 0.0),
            "insured_value_mxn": float(payload.get("insured_value_mxn") or 0.0),
            "destination_city": (payload.get("destination_city") or "").strip() or False,
            "notes": (payload.get("notes") or "").strip() or False,
        }
        if payload.get("lot_id"):
            vals["lot_ids"] = [(6, 0, [int(payload["lot_id"])])]
        rec = self.create(vals)
        if payload.get("ship_now"):
            rec.action_mark_shipped()
        return rec._serialize_client_shipment()

    @api.model
    def action_client_shipment_transition(self, rec_id, action_name, extra=""):
        rec = self.browse(int(rec_id))
        if not rec.exists():
            raise UserError(_("Envío a cliente no encontrado."))
        if action_name == "ship":
            rec.action_mark_shipped()
        elif action_name == "deliver":
            rec.action_mark_delivered(recipient_name=extra)
        elif action_name == "cancel":
            rec.action_cancel()
        else:
            raise UserError(_("Acción no válida."))
        return rec._serialize_client_shipment()

    @api.model
    def action_search_sale_orders(self, query=""):
        q = (query or "").strip()
        domain = [("company_id", "in", self.env.companies.ids), ("state", "in", ("sale", "sent", "draft"))]
        if q:
            domain += ["|", ("name", "ilike", q), ("partner_id.name", "ilike", q)]
        orders = self.env["sale.order"].search(domain, order="id desc", limit=20)
        return [
            {
                "id": o.id,
                "name": o.name,
                "partner_id": o.partner_id.id,
                "partner_name": o.partner_id.display_name,
                "salesperson_id": o.user_id.id if o.user_id else False,
                "salesperson_name": o.user_id.name if o.user_id else "",
            }
            for o in orders
        ]
