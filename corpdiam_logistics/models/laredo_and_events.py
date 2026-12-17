from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _infer_sister_company_from_lot(lot):
    """Infer sister company code (CORP, DIDI, BORN, DC) from Itzel's official folio nomenclature."""
    folio = (lot.name or "").strip().upper()
    if folio.startswith("DC"):
        return "DC"
    if folio.startswith(("DM", "D", "T")):
        return "DIDI"
    if folio.startswith(("BM", "B")):
        return "BORN"
    if folio.startswith(("V-", "F", "M", "J")):
        return "CORP"
    cname = (lot.company_id.name or "").upper()
    if "DIDI" in cname:
        return "DIDI"
    if "BORN" in cname:
        return "BORN"
    return "CORP"


class CorpdiamLogisticsHoliday(models.Model):
    _name = "corpdiam.logistics.holiday"
    _description = "Calendario de Festivos y Días Sin Entrega (USA / India / MX)"
    _order = "date asc"

    name = fields.Char(string="Nombre del Festivo", required=True)
    date = fields.Date(string="Fecha", required=True, index=True)
    country_hub = fields.Selection([
        ("usa", "USA"),
        ("india", "India"),
        ("mx", "México"),
    ], string="País / Origen", required=True, default="mx", index=True)
    order_cutoff_date = fields.Date(string="Fecha Límite Pedido (Ventas)")
    notes = fields.Char(string="Notas")


class CorpdiamLogisticsEvent(models.Model):
    _name = "corpdiam.logistics.event"
    _description = "Evento de Paquetería / Festivo (Recorrido Masivo de ETAs)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Evento / Incidente", required=True, tracking=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)
    carrier = fields.Selection([
        ("all", "Todas las Paqueterías"),
        ("fedex", "FedEx"),
        ("ups", "UPS"),
        ("dhl", "DHL"),
        ("usps", "USPS"),
    ], string="Paquetería Afectada", default="all", required=True)
    origin_hub = fields.Selection([
        ("all", "Todos los Orígenes"),
        ("usa", "USA"),
        ("india", "India"),
        ("hk", "Hong Kong"),
        ("mx", "México"),
    ], string="Origen Afectado", default="all", required=True)
    date_from = fields.Date(string="Desde", required=True, default=fields.Date.context_today)
    date_to = fields.Date(string="Hasta", required=True, default=fields.Date.context_today)
    shift_days = fields.Integer(string="Días a Recorrer ETA MTY", default=2, required=True)
    affected_shipment_ids = fields.Many2many("corpdiam.gem.shipment", string="Guías Afectadas")
    state = fields.Selection([("draft", "Borrador"), ("applied", "Aplicado")], default="draft", tracking=True)
    notes = fields.Text(string="Mensaje para Ventas y Compras")

    def action_apply_event(self):
        Shipment = self.env["corpdiam.gem.shipment"]
        for rec in self:
            domain = [
                ("company_id", "=", rec.company_id.id),
                ("state", "in", ("draft", "in_transit", "customs")),
                ("eta_monterrey", ">=", rec.date_from),
                ("eta_monterrey", "<=", rec.date_to),
            ]
            if rec.carrier != "all":
                domain.append(("carrier", "=", rec.carrier))
            if rec.origin_hub != "all":
                domain.append(("origin_hub", "=", rec.origin_hub))
            ships = Shipment.search(domain)
            for sh in ships:
                new_eta = sh.eta_monterrey + timedelta(days=rec.shift_days or 2)
                sh.write({
                    "eta_monterrey": new_eta,
                    "delay_reason": "carrier_incident",
                })
                sh.message_post(
                    body=_("⚠️ Evento <b>%s</b>: ETA Monterrey recorrido +%d día(s) a <b>%s</b>. %s")
                    % (rec.name, rec.shift_days, new_eta.isoformat(), rec.notes or "")
                )
            rec.write({"affected_shipment_ids": [(6, 0, ships.ids)], "state": "applied"})
            rec.message_post(body=_("✅ Evento aplicado a %d guía(s) activa(s).") % len(ships))
        return True


class CorpdiamTransportUnit(models.Model):
    _name = "corpdiam.transport.unit"
    _description = "Unidad de Transporte (Liberación Aduana DICEX)"
    _order = "name asc"

    name = fields.Char(string="Unidad / Descripción", required=True)
    plates = fields.Char(string="Placas", required=True)
    driver_name = fields.Char(string="Operador", required=True)
    driver_phone = fields.Char(string="Teléfono Operador")
    caat = fields.Char(string="CAAT")
    gafete = fields.Char(string="Gafete")
    tag_number = fields.Char(string="TAG")
    folio_transport = fields.Char(string="Folio Transporte")
    carta_porte = fields.Char(string="Carta Porte (CCP)")
    active = fields.Boolean(default=True)


class CorpdiamLaredoDelivery(models.Model):
    _name = "corpdiam.laredo.delivery"
    _description = "Entrega de Transporte Laredo → Monterrey (1.5% + Mínimo por Empresa)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "delivery_date desc, id desc"

    name = fields.Char(string="Folio Entrega", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    delivery_date = fields.Date(string="Fecha Entrega MTY (Mié / Vie)", required=True, default=fields.Date.context_today, index=True, tracking=True)
    rate_pct = fields.Float(string="% Transporte", default=1.5, digits=(5, 2))
    min_wednesday_usd = fields.Float(string="Mínimo Miércoles (USD)", default=200.0)
    min_friday_usd = fields.Float(string="Mínimo Viernes (USD)", default=150.0)
    applied_minimum = fields.Boolean(string="Se Aplicó Mínimo", compute="_compute_totals", store=True)

    shipment_ids = fields.Many2many(
        "corpdiam.gem.shipment",
        "corpdiam_laredo_delivery_ship_rel",
        "delivery_id",
        "shipment_id",
        string="Guías en esta Entrega",
    )
    line_ids = fields.One2many("corpdiam.laredo.delivery.line", "delivery_id", string="Piezas y Prorrateo")

    total_piece_cost_usd = fields.Float(string="Valor Total Piezas (USD)", compute="_compute_totals", store=True)
    total_transport_usd = fields.Float(string="Total Transporte (USD)", compute="_compute_totals", store=True)
    total_corp_usd = fields.Float(string="CORPDIAM (Brenda) USD", compute="_compute_totals", store=True)
    total_didi_usd = fields.Float(string="DIDIAMANT (Erick) USD", compute="_compute_totals", store=True)
    total_born_usd = fields.Float(string="BORNMIINE (Erick) USD", compute="_compute_totals", store=True)
    total_dc_usd = fields.Float(string="DIDI CDMX USD", compute="_compute_totals", store=True)

    state = fields.Selection([
        ("draft", "Programada"),
        ("notified", "Efectivo Solicitado"),
        ("paid", "Pagado al Transporte"),
    ], string="Estado", default="draft", required=True, tracking=True)
    cash_paid_by = fields.Char(string="Entregó Efectivo")
    cash_paid_date = fields.Datetime(string="Fecha Pago Efectivo", readonly=True)
    cash_receipt_note = fields.Text(string="Comprobante / Notas de Efectivo")

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.laredo.delivery") or "LAR-0001"
        return super().create(vals_list)

    @api.depends("line_ids.piece_cost_usd", "line_ids.transport_usd", "line_ids.sister_company", "delivery_date", "min_wednesday_usd", "min_friday_usd", "rate_pct")
    def _compute_totals(self):
        for rec in self:
            lines = rec.line_ids
            raw_cost = sum(lines.mapped("piece_cost_usd"))
            raw_trans = sum(lines.mapped("transport_usd"))
            # Determine applicable minimum (Wed=2 -> 200, Fri=4 -> 150)
            wd = rec.delivery_date.weekday() if rec.delivery_date else 2
            day_min = rec.min_friday_usd if wd == 4 else rec.min_wednesday_usd
            rec.total_piece_cost_usd = round(raw_cost, 2)
            rec.total_transport_usd = round(raw_trans, 2)
            rec.applied_minimum = bool(lines and (raw_cost * ((rec.rate_pct or 1.5) / 100.0)) < day_min)
            rec.total_corp_usd = round(sum(lines.filtered(lambda l: l.sister_company == "CORP").mapped("transport_usd")), 2)
            rec.total_didi_usd = round(sum(lines.filtered(lambda l: l.sister_company == "DIDI").mapped("transport_usd")), 2)
            rec.total_born_usd = round(sum(lines.filtered(lambda l: l.sister_company == "BORN").mapped("transport_usd")), 2)
            rec.total_dc_usd = round(sum(lines.filtered(lambda l: l.sister_company == "DC").mapped("transport_usd")), 2)

    def action_populate_and_calculate(self):
        """Pull all active USA Laredo shipments matching delivery_date and calculate 1.5% + minimum proration."""
        Shipment = self.env["corpdiam.gem.shipment"]
        for rec in self:
            if not rec.shipment_ids:
                ships = Shipment.search([
                    ("company_id", "=", rec.company_id.id),
                    ("state", "in", ("draft", "in_transit", "customs", "lpe", "received")),
                    ("eta_monterrey", "=", rec.delivery_date),
                    ("origin_hub", "=", "usa"),
                ])
                if ships:
                    rec.shipment_ids = [(6, 0, ships.ids)]

            rec.line_ids.unlink()
            lots_data = []
            for sh in rec.shipment_ids:
                for lot in sh.lot_ids:
                    cost_usd = (lot.standard_price or 0.0) / (sh.exchange_rate or 20.0) if (lot.standard_price or 0.0) > 0 else 0.0
                    lots_data.append((sh, lot, round(cost_usd, 2)))

            if not lots_data:
                return True

            rate = (rec.rate_pct or 1.5) / 100.0
            total_val = sum(x[2] for x in lots_data)
            raw_total_trans = total_val * rate
            wd = rec.delivery_date.weekday() if rec.delivery_date else 2
            day_min = rec.min_friday_usd if wd == 4 else rec.min_wednesday_usd
            use_min = raw_total_trans < day_min

            new_lines = []
            for sh, lot, cost_usd in lots_data:
                if use_min:
                    share = (cost_usd / total_val) if total_val > 0 else (1.0 / len(lots_data))
                    t_usd = round(day_min * share, 2)
                else:
                    t_usd = round(cost_usd * rate, 2)
                new_lines.append((0, 0, {
                    "shipment_id": sh.id,
                    "lot_id": lot.id,
                    "sister_company": _infer_sister_company_from_lot(lot),
                    "piece_cost_usd": cost_usd,
                    "transport_usd": t_usd,
                }))
            rec.write({"line_ids": new_lines})
        return True

    def action_notify_cash_responsibles(self):
        for rec in self:
            rec.write({"state": "notified"})
            rec.message_post(
                body=_(
                    "💵 Aviso de Efectivo para Transporte Laredo (<b>%s</b>): "
                    "CORPDIAM (Brenda): <b>$%.2f USD</b> · DIDIAMANT + BORNMIINE (Erick): <b>$%.2f USD</b> "
                    "(DIDI: $%.2f / BORN: $%.2f / CDMX: $%.2f) · Total: <b>$%.2f USD</b>."
                )
                % (
                    rec.delivery_date.isoformat(),
                    rec.total_corp_usd,
                    rec.total_didi_usd + rec.total_born_usd + rec.total_dc_usd,
                    rec.total_didi_usd,
                    rec.total_born_usd,
                    rec.total_dc_usd,
                    rec.total_transport_usd,
                )
            )

    def action_mark_cash_paid(self, paid_by="", note=""):
        for rec in self:
            rec.write({
                "state": "paid",
                "cash_paid_by": (paid_by or self.env.user.name).strip(),
                "cash_paid_date": fields.Datetime.now(),
                "cash_receipt_note": (note or "").strip() or rec.cash_receipt_note,
            })
            rec.message_post(body=_("✅ Pago en efectivo al transporte registrado ($%.2f USD).") % rec.total_transport_usd)

    def _serialize_laredo(self):
        self.ensure_one()
        st_labels = {"draft": "Programada", "notified": "Efectivo Solicitado", "paid": "Pagado"}
        return {
            "id": self.id,
            "name": self.name,
            "delivery_date": self.delivery_date.isoformat() if self.delivery_date else "",
            "rate_pct": self.rate_pct,
            "applied_minimum": bool(self.applied_minimum),
            "piece_count": len(self.line_ids),
            "shipment_count": len(self.shipment_ids),
            "total_piece_cost_usd": self.total_piece_cost_usd,
            "total_transport_usd": self.total_transport_usd,
            "total_corp_usd": self.total_corp_usd,
            "total_didi_usd": self.total_didi_usd,
            "total_born_usd": self.total_born_usd,
            "total_dc_usd": self.total_dc_usd,
            "erick_total_usd": round(self.total_didi_usd + self.total_born_usd + self.total_dc_usd, 2),
            "state": self.state,
            "state_label": st_labels.get(self.state, self.state),
            "lines": [
                {
                    "id": ln.id,
                    "shipment_name": ln.shipment_id.name if ln.shipment_id else "",
                    "lot_name": ln.lot_id.name if ln.lot_id else "",
                    "cert_number": ln.lot_id.gem_cert_number if ln.lot_id else "",
                    "sister_company": ln.sister_company,
                    "piece_cost_usd": ln.piece_cost_usd,
                    "transport_usd": ln.transport_usd,
                }
                for ln in self.line_ids
            ],
        }

    @api.model
    def action_laredo_deliveries_data(self):
        recs = self.search([("company_id", "in", self.env.companies.ids)], order="delivery_date desc, id desc", limit=40)
        return [r._serialize_laredo() for r in recs]

    @api.model
    def action_laredo_generate_for_date(self, date_str, min_wed=200.0, min_fri=150.0, rate_pct=1.5):
        if not date_str:
            raise UserError(_("Selecciona la fecha de entrega en Monterrey."))
        existing = self.search([("company_id", "=", self.env.company.id), ("delivery_date", "=", date_str)], limit=1)
        if existing:
            rec = existing
            rec.write({"min_wednesday_usd": float(min_wed or 200.0), "min_friday_usd": float(min_fri or 150.0), "rate_pct": float(rate_pct or 1.5)})
        else:
            rec = self.create({
                "delivery_date": date_str,
                "min_wednesday_usd": float(min_wed or 200.0),
                "min_friday_usd": float(min_fri or 150.0),
                "rate_pct": float(rate_pct or 1.5),
            })
        rec.action_populate_and_calculate()
        return rec._serialize_laredo()

    @api.model
    def action_laredo_transition(self, rec_id, action_name):
        rec = self.browse(int(rec_id))
        if not rec.exists():
            raise UserError(_("Entrega Laredo no encontrada."))
        if action_name == "notify":
            rec.action_notify_cash_responsibles()
        elif action_name == "paid":
            rec.action_mark_cash_paid()
        elif action_name == "recalc":
            rec.action_populate_and_calculate()
        return rec._serialize_laredo()


class CorpdiamLaredoDeliveryLine(models.Model):
    _name = "corpdiam.laredo.delivery.line"
    _description = "Pieza en Entrega de Transporte Laredo"

    delivery_id = fields.Many2one("corpdiam.laredo.delivery", required=True, ondelete="cascade", index=True)
    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía")
    lot_id = fields.Many2one("stock.lot", string="Pieza / Folio", required=True)
    sister_company = fields.Selection([
        ("CORP", "Corpdiam"),
        ("DIDI", "Didiamant"),
        ("BORN", "Bornmiine"),
        ("DC", "Didiamant CDMX"),
    ], string="Empresa", required=True, default="CORP")
    piece_cost_usd = fields.Float(string="Costo Pieza (USD)", digits=(12, 2))
    transport_usd = fields.Float(string="Transporte (USD)", digits=(12, 2))
