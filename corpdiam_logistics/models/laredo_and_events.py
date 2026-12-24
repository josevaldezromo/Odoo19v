from markupsafe import Markup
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
    total_corp_usd = fields.Float(string="CORPDIAM USD", compute="_compute_totals", store=True)
    total_didi_usd = fields.Float(string="DIDIAMANT USD", compute="_compute_totals", store=True)
    total_born_usd = fields.Float(string="BORNMINE USD", compute="_compute_totals", store=True)
    total_dc_usd = fields.Float(string="DIDI CDMX USD", compute="_compute_totals", store=True)

    state = fields.Selection([
        ("draft", "Programada"),
        ("notified", "Efectivo Solicitado"),
        ("paid", "Pagado al Transporte"),
    ], string="Estado", default="draft", required=True, tracking=True)
    cash_paid_by = fields.Char(string="Entregó Efectivo")
    cash_paid_date = fields.Datetime(string="Fecha Pago Efectivo", readonly=True)
    internal_bill_id = fields.Many2one("account.move", string="Factura Interna", copy=False, readonly=True)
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

    def _infer_sister_from_company_name(self, cname, text_hint=""):
        s = f"{cname or ''} {text_hint or ''}".lower()
        if "cdmx" in s:
            return "DC"
        if "bornm" in s:
            return "BORN"
        if "didiamant" in s or "didi" in s:
            return "DIDI"
        return "CORP"

    def action_populate_and_calculate(self):
        """Pull all active ETA Laredo shipments matching delivery_date and calculate 1.5% + minimum proration split by company."""
        Shipment = self.env["corpdiam.gem.shipment"]
        SaleLine = self.env["sale.order.line"].sudo()
        for rec in self:
            ships = Shipment.search([
                ("company_id", "=", rec.company_id.id),
                ("state", "in", ("draft", "in_transit", "customs", "lpe", "received")),
                ("eta_monterrey", "=", rec.delivery_date),
                ("eta_hub", "=", "laredo"),
            ])
            if ships:
                rec.shipment_ids = [(6, 0, ships.ids)]

            rec.line_ids.unlink()
            # Each entry: (shipment, lot_or_False, sister_code, description, cost_usd)
            items_data = []
            for sh in rec.shipment_ids:
                if sh.lot_ids:
                    for lot in sh.lot_ids:
                        cost_usd = (lot.standard_price or 0.0) / (sh.exchange_rate or 20.0) if (lot.standard_price or 0.0) > 0 else 0.0
                        items_data.append((sh, lot, _infer_sister_company_from_lot(lot), lot.name or "", round(cost_usd, 2)))
                else:
                    # Pre-reception guides: pull directly from linked PO lines (or vendor bills)
                    pos = sh.purchase_order_ids.sudo()
                    if not pos and sh.vendor_bill_ids:
                        pos = sh.vendor_bill_ids.sudo().mapped("invoice_line_ids.purchase_line_id.order_id")
                    added_from_po = False
                    for po in pos:
                        linked_sols = SaleLine.search([("gem_purchase_order_id", "=", po.id)])
                        default_sister = self._infer_sister_from_company_name(
                            linked_sols[:1].order_id.company_id.name if linked_sols else po.company_id.name
                        )
                        is_mxn = (po.currency_id.name == "MXN") if po.currency_id else False
                        ex_rate = sh.exchange_rate if (sh.exchange_rate and sh.exchange_rate > 0) else 20.0
                        for pl in po.order_line.filtered(lambda l: not l.display_type):
                            sub = abs(float(pl.price_subtotal or 0.0))
                            cost_usd = round(sub / ex_rate, 2) if is_mxn else round(sub, 2)
                            lot = getattr(pl, "gem_restock_source_lot_id", False) or False
                            sis = self._infer_sister_from_company_name("", pl.name) if any(k in (pl.name or "").lower() for k in ("didiamant", "bornm", "cdmx")) else default_sister
                            items_data.append((sh, lot, sis, (pl.name or pl.product_id.display_name)[:100], cost_usd))
                            added_from_po = True
                    if not added_from_po and sh.vendor_bill_ids:
                        _, _, goods_val = sh._extract_bill_costs_from_records(sh.vendor_bill_ids, False)
                        if goods_val > 0:
                            items_data.append((sh, False, "CORP", f"Factura {sh.name}", goods_val))

            if not items_data:
                return True

            rate = (rec.rate_pct or 1.5) / 100.0
            total_val = sum(x[4] for x in items_data)
            raw_total_trans = total_val * rate
            wd = rec.delivery_date.weekday() if rec.delivery_date else 2
            day_min = rec.min_friday_usd if wd == 4 else rec.min_wednesday_usd
            use_min = raw_total_trans < day_min

            new_lines = []
            for sh, lot, sis, desc, cost_usd in items_data:
                if use_min:
                    share = (cost_usd / total_val) if total_val > 0 else (1.0 / len(items_data))
                    t_usd = round(day_min * share, 2)
                else:
                    t_usd = round(cost_usd * rate, 2)
                new_lines.append((0, 0, {
                    "shipment_id": sh.id,
                    "lot_id": lot.id if lot else False,
                    "description": desc,
                    "sister_company": sis,
                    "piece_cost_usd": cost_usd,
                    "transport_usd": t_usd,
                }))
            rec.write({"line_ids": new_lines})
        return True

    def action_notify_cash_responsibles(self):
        Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else False
        for rec in self:
            rec.write({"state": "notified"})
            min_txt = " (Mínimo aplicado)" if rec.applied_minimum else ""
            rec.message_post(
                body=Markup(
                    "💵 Aviso a Finanzas · Transporte Laredo 1.5%% (<b>%s</b>)%s: "
                    "CORPDIAM: <b>$%.2f USD</b> · DIDIAMANT: <b>$%.2f USD</b> · BORNMINE: <b>$%.2f USD</b> · CDMX: <b>$%.2f USD</b> · "
                    "Total Transporte: <b>$%.2f USD</b>."
                )
                % (
                    rec.delivery_date.isoformat(),
                    min_txt,
                    rec.total_corp_usd,
                    rec.total_didi_usd,
                    rec.total_born_usd,
                    rec.total_dc_usd,
                    rec.total_transport_usd,
                )
            )
            if Notif is not False:
                fin_users = Notif._get_role_users("finance", company=rec.company_id)
                grp_sys = self.env.ref("base.group_system", raise_if_not_found=False)
                if grp_sys:
                    fin_users |= grp_sys.sudo().user_ids.filtered(lambda u: u.active and not u.share)
                Notif.notify_users(
                    fin_users,
                    title=f"Transporte Laredo 1.5% · {rec.name} ({rec.delivery_date.isoformat()})",
                    body=(
                        f"Total Transporte: ${rec.total_transport_usd:,.2f} USD{min_txt} · "
                        f"CORPDIAM: ${rec.total_corp_usd:,.2f} | DIDIAMANT: ${rec.total_didi_usd:,.2f} | "
                        f"BORNMINE: ${rec.total_born_usd:,.2f} | CDMX: ${rec.total_dc_usd:,.2f} · "
                        f"Haz clic para abrir la Nota de Pago."
                    ),
                    category="finance",
                    level="warning",
                    icon="fa-file-text-o",
                    res_model="corpdiam.laredo.delivery",
                    res_id=rec.id,
                    action_tag=f"/corpdiam/laredo/{rec.id}/nota_pago",
                    company=rec.company_id,
                    include_actor=True,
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
            "internal_bill_id": self.internal_bill_id.id if self.internal_bill_id else False,
            "internal_bill_name": (self.internal_bill_id.name if self.internal_bill_id and self.internal_bill_id.name != "/" else (f"Borrador #{self.internal_bill_id.id}" if self.internal_bill_id else "")),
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


    @api.model
    def action_laredo_create_internal_invoice(self, delivery_id):
        """Generate (or return existing) draft Internal Expense Invoice (account.move) for Laredo 1.5% transport split by company."""
        rec = self.sudo().browse(int(delivery_id or 0))
        if not rec.exists():
            raise UserError(_("Entrega Laredo no encontrada."))
        if rec.internal_bill_id and rec.internal_bill_id.state != "cancel":
            return {
                "ok": True,
                "bill_id": rec.internal_bill_id.id,
                "bill_name": rec.internal_bill_id.name if rec.internal_bill_id.name != "/" else f"Borrador #{rec.internal_bill_id.id}",
                "already_existed": True,
            }
        if (rec.total_transport_usd or 0.0) <= 0:
            rec.action_populate_and_calculate()
        if (rec.total_transport_usd or 0.0) <= 0:
            raise UserError(_("El total de transporte de %s es $0 USD. Verifica las guías ETA Laredo de esa fecha antes de generar la factura interna.") % rec.name)

        comp = rec.company_id
        Partner = self.env["res.partner"].sudo()
        partner = Partner.search([("name", "=", "Transporte Laredo 1.5% (Interno)")], limit=1)
        if not partner:
            partner = Partner.create({
                "name": "Transporte Laredo 1.5% (Interno)",
                "supplier_rank": 1,
                "is_company": True,
                "company_id": False,
            })

        usd = self.env["res.currency"].sudo().search([("name", "=", "USD")], limit=1) or comp.currency_id
        journal = self.env["account.journal"].sudo().search([
            ("company_id", "=", comp.id),
            ("type", "=", "purchase"),
        ], limit=1)
        exp_acc = self.env["account.account"].with_company(comp.id).sudo().search([
            ("company_ids", "in", [comp.id]),
            ("code", "=", "504.01.002"),
        ], limit=1)
        if not exp_acc:
            exp_acc = self.env["account.account"].with_company(comp.id).sudo().search([
                ("company_ids", "in", [comp.id]),
                ("account_type", "in", ("expense_direct_cost", "expense")),
            ], limit=1)

        splits = [
            ("CORPDIAM", rec.total_corp_usd),
            ("DIDIAMANT", rec.total_didi_usd),
            ("BORNMINE", rec.total_born_usd),
            ("DIDIAMANT CDMX", rec.total_dc_usd),
        ]
        inv_lines = []
        min_note = " (Mínimo aplicado)" if rec.applied_minimum else ""
        for label, amt in splits:
            if (amt or 0.0) > 0:
                lvals = {
                    "name": f"Transporte Laredo {rec.rate_pct or 1.5}% · {label} · {rec.name} ({rec.delivery_date}){min_note}",
                    "quantity": 1.0,
                    "price_unit": round(float(amt), 2),
                    "tax_ids": [(5, 0, 0)],
                }
                if exp_acc:
                    lvals["account_id"] = exp_acc.id
                inv_lines.append((0, 0, lvals))

        guides_str = ", ".join(rec.shipment_ids.mapped("name")) or "—"
        bill_vals = {
            "move_type": "in_invoice",
            "partner_id": partner.id,
            "company_id": comp.id,
            "currency_id": usd.id,
            "ref": f"INT-{rec.name}",
            "invoice_origin": rec.name,
            "invoice_date": rec.delivery_date or fields.Date.context_today(self),
            "narration": f"Factura Interna de Gasto Transporte Laredo 1.5% · {rec.name} · Guías: {guides_str} · Piezas: {len(rec.line_ids)} · Base piezas: ${rec.total_piece_cost_usd:,.2f} USD.",
            "invoice_line_ids": inv_lines,
        }
        if journal:
            bill_vals["journal_id"] = journal.id
        bill = self.env["account.move"].with_company(comp.id).sudo().create(bill_vals)
        rec.write({"internal_bill_id": bill.id})
        rec.message_post(body=Markup("🧾 Factura Interna de Gasto generada: <b>%s</b> (Ref: INT-%s · $%.2f USD).") % (bill.name if bill.name != "/" else f"Borrador #{bill.id}", rec.name, rec.total_transport_usd))
        return {
            "ok": True,
            "bill_id": bill.id,
            "bill_name": bill.name if bill.name != "/" else f"Borrador #{bill.id}",
            "already_existed": False,
        }


class CorpdiamLaredoDeliveryLine(models.Model):
    _name = "corpdiam.laredo.delivery.line"
    _description = "Pieza en Entrega de Transporte Laredo"

    delivery_id = fields.Many2one("corpdiam.laredo.delivery", required=True, ondelete="cascade", index=True)
    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía")
    lot_id = fields.Many2one("stock.lot", string="Pieza / Folio", required=False)
    description = fields.Char(string="Descripción / Pieza")
    sister_company = fields.Selection([
        ("CORP", "Corpdiam"),
        ("DIDI", "Didiamant"),
        ("BORN", "Bornmine"),
        ("DC", "Didiamant CDMX"),
    ], string="Empresa", required=True, default="CORP")
    piece_cost_usd = fields.Float(string="Costo Pieza (USD)", digits=(12, 2))
    transport_usd = fields.Float(string="Transporte (USD)", digits=(12, 2))
