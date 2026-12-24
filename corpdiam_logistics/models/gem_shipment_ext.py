from datetime import date, datetime, timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from .laredo_and_events import _infer_sister_company_from_lot

NEXT_SHIPMENT_STAGE = {
    "draft": "in_transit",
    "in_transit": "customs",
    "customs": "lpe",
    "lpe": "received",
}

ORIGIN_TYPE_SELECTION = [
    ("usa_laredo", "USA Informal (PO Box Laredo)"),
    ("usa_formal", "USA Importación Formal (DICEX)"),
    ("india_formal", "India Importación Formal (DICEX)"),
]

ENTRY_TYPE_SELECTION = [
    ("normal", "Normal (Logística)"),
    ("direct_client", "Envío Directo a Cliente"),
    ("carry_on", "Traída en Mano (Carry-on)"),
]

DELAY_REASON_SELECTION = [
    ("not_at_pobox", "No llegó al PO Box"),
    ("late_at_pobox", "Llegó tarde al PO Box"),
    ("carrier_incident", "Incidente de paquetería"),
    ("holiday", "Festivo"),
    ("customs", "Retención / Previo en aduana"),
    ("requested_change", "Cambio solicitado"),
    ("urgency", "Urgencia / Anticipo"),
]

DICEX_STAGE_SELECTION = [
    ("none", "No Aplica"),
    ("in_transit", "En Tránsito"),
    ("at_customs", "En Aduana"),
    ("docs_sent", "Documentos Enviados"),
    ("previo", "En Previo (2-3 días)"),
    ("fees_paid", "Honorarios Pagados"),
    ("released", "Liberada"),
    ("to_office", "En Camino a Oficina"),
]

INBOUND_TRACKING_URLS = {
    "fedex": "https://www.fedex.com/fedextrack/?trknbr=%s",
    "ups": "https://www.ups.com/track?tracknum=%s",
    "dhl": "https://www.dhl.com/mx-es/home/rastreo.html?tracking-id=%s",
}


class CorpdiamGemShipmentLogistics(models.Model):
    _inherit = "corpdiam.gem.shipment"

    # Existing flags + incidents
    is_direct_client = fields.Boolean(string="Envío Directo a Cliente", default=False, tracking=True)
    is_external = fields.Boolean(string="Guía Externa", default=False, tracking=True)
    direct_client_partner_id = fields.Many2one("res.partner", string="Cliente (Envío Directo)")
    incident_ids = fields.One2many("corpdiam.logistics.incident", "shipment_id", string="Incidencias")
    open_incident_count = fields.Integer(string="Incidencias Abiertas", compute="_compute_open_incidents", store=True)

    # Itzel's Full Logistics Fields (ODOO-01..07, 2.1..2.6)
    origin_type = fields.Selection(ORIGIN_TYPE_SELECTION, string="Tipo de Origen", default="usa_laredo", tracking=True)
    entry_type = fields.Selection(ENTRY_TYPE_SELECTION, string="Tipo de Entrada", default="normal", tracking=True)
    sent_without_payment = fields.Boolean(string="Proveedor Envió sin Pago", default=False, tracking=True)
    vendor_bill_ids = fields.Many2many(
        "account.move",
        "corpdiam_shipment_vendor_bill_rel",
        "shipment_id",
        "bill_id",
        string="Facturas de Proveedor",
        domain=[("move_type", "=", "in_invoice")],
    )
    eta_hub = fields.Selection(
        [("laredo", "ETA Laredo"), ("apodaca", "ETA Apodaca")],
        string="Punto ETA",
        default="laredo",
        tracking=True,
    )
    eta_laredo = fields.Date(string="ETA Laredo (PO Box)", tracking=True, index=True)
    initial_eta_monterrey = fields.Date(string="Primer ETA MTY (KPI)", copy=False)
    is_delayed = fields.Boolean(string="Retrasada (Post-19:00)", compute="_compute_is_delayed")
    delay_reason = fields.Selection(DELAY_REASON_SELECTION, string="Motivo de Retraso", tracking=True)
    tracking_url = fields.Char(string="Liga Rastreo", compute="_compute_tracking_url")

    # PO Box ($10 default) + DICEX MXN costs + Advance vs Final
    cost_pobox_usd = fields.Float(string="PO Box Laredo (USD)", default=10.0, digits=(12, 2))
    cost_iva_mxn = fields.Float(string="IVA Pedimento (MXN)", digits=(12, 2))
    cost_broker_mxn = fields.Float(string="Agente Aduanal DICEX (MXN)", digits=(12, 2))
    cost_customs_transport_mxn = fields.Float(string="Transporte Aduana → Oficina (MXN)", digits=(12, 2))
    broker_advance_mxn = fields.Float(string="Anticipo Pagado DICEX (MXN)", digits=(12, 2))
    broker_final_mxn = fields.Float(string="Factura Final DICEX (MXN)", digits=(12, 2))
    broker_credit_balance_mxn = fields.Float(string="Saldo a Favor DICEX (MXN)", digits=(12, 2))

    # DICEX Dossier + Transport Unit + Reception KPIs
    dicex_stage = fields.Selection(DICEX_STAGE_SELECTION, string="Etapa DICEX", default="none", tracking=True)
    transport_unit_id = fields.Many2one("corpdiam.transport.unit", string="Unidad Recolección Aduana", tracking=True)
    dicex_doc_invoice = fields.Boolean(string="Factura Comercial")
    dicex_doc_packing = fields.Boolean(string="Packing List")
    dicex_doc_dog = fields.Boolean(string="Description of Goods")
    dicex_doc_carta_consigna = fields.Boolean(string="Carta Consigna FedEx")
    dicex_doc_ci_dicex = fields.Boolean(string="Carta Instrucciones DICEX")
    dicex_doc_mercancia = fields.Boolean(string="Formato Mercancía General")
    dicex_doc_origen = fields.Boolean(string="Declaración de Origen")
    dicex_doc_vulnerable = fields.Boolean(string="Constancia Act. Vulnerable")
    dicex_doc_manifestacion = fields.Boolean(string="Manifestación de Valor")
    dicex_doc_identificacion = fields.Boolean(string="Identificación de Artículos")
    dicex_doc_regla_318 = fields.Boolean(string="Declaración Regla 3.1.8")
    dicex_doc_pedimento = fields.Boolean(string="Pedimento SAT")
    dicex_doc_anticipo = fields.Boolean(string="Solicitud Anticipo DICEX")
    dicex_doc_factura_dicex = fields.Boolean(string="Factura Final DICEX")

    date_reception_start = fields.Datetime(string="Inicio Recepción", readonly=True)
    date_reception_end = fields.Datetime(string="Fin Recepción", readonly=True)
    reception_hours = fields.Float(string="Horas de Recepción", compute="_compute_reception_hours", store=True)

    @api.depends("incident_ids.state")
    def _compute_open_incidents(self):
        for rec in self:
            rec.open_incident_count = len(rec.incident_ids.filtered(lambda i: i.state != "resolved"))

    @api.depends("carrier", "tracking_number")
    def _compute_tracking_url(self):
        for rec in self:
            tpl = INBOUND_TRACKING_URLS.get(rec.carrier)
            rec.tracking_url = (tpl % rec.tracking_number.strip()) if (tpl and rec.tracking_number) else ""

    @api.depends("eta_monterrey", "state")
    def _compute_is_delayed(self):
        """Req 2.3-01: Mark Delayed ONLY after 19:00 (configurable) on ETA Monterrey day without receipt."""
        cutoff_hour = int(self.env["ir.config_parameter"].sudo().get_param("corpdiam_logistics.delay_cutoff_hour", "19") or 19)
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        today = now.date()
        for rec in self:
            if rec.state in ("received", "cancel") or not rec.eta_monterrey:
                rec.is_delayed = False
            elif today > rec.eta_monterrey:
                rec.is_delayed = True
            elif today == rec.eta_monterrey and now.hour >= cutoff_hour:
                rec.is_delayed = True
            else:
                rec.is_delayed = False

    @api.depends("date_reception_start", "date_reception_end")
    def _compute_reception_hours(self):
        for rec in self:
            if rec.date_reception_start and rec.date_reception_end:
                rec.reception_hours = round(max(0.0, (rec.date_reception_end - rec.date_reception_start).total_seconds() / 3600.0), 2)
            else:
                rec.reception_hours = 0.0

    @api.model
    def _compute_next_mty_delivery_date(self, base_date, origin_type="usa_laredo"):
        """Req 2.2-05 & 2.5-12: Auto-calculate ETA Monterrey skipping holidays.
        - USA Laredo: Pickup Tue/Thu -> Delivery Wed (2) or Fri (4)
        - DICEX Formal: +4 days (previo 2-3d + release day 4-5)
        """
        if not base_date:
            base_date = date.today()
        elif isinstance(base_date, str):
            base_date = fields.Date.from_string(base_date)

        holidays = set(
            self.env["corpdiam.logistics.holiday"].sudo().search([("date", ">=", base_date)]).mapped("date")
        )
        if origin_type in ("usa_formal", "india_formal"):
            target = base_date + timedelta(days=4)
            while target.weekday() in (5, 6) or target in holidays:
                target += timedelta(days=1)
            return target

        # USA Laredo: next Wed (2) or Fri (4) strictly after base_date
        target = base_date + timedelta(days=1)
        for _i in range(14):
            if target.weekday() in (2, 4) and target not in holidays:
                return target
            target += timedelta(days=1)
        return target

    def action_move_next_delivery(self, reason="late_at_pobox"):
        """Req 2.3-03 & 2.3-04: Move ETA MTY to next Wed/Fri delivery with mandatory reason."""
        if reason not in dict(DELAY_REASON_SELECTION):
            raise UserError(_("Selecciona un motivo de retraso válido."))
        reason_lbl = dict(DELAY_REASON_SELECTION).get(reason, reason)
        for rec in self:
            base = rec.eta_monterrey or fields.Date.context_today(self)
            next_dt = self._compute_next_mty_delivery_date(base, rec.origin_type or "usa_laredo")
            vals = {"eta_monterrey": next_dt, "delay_reason": reason}
            if not rec.initial_eta_monterrey and rec.eta_monterrey:
                vals["initial_eta_monterrey"] = rec.eta_monterrey
            rec.write(vals)
            if rec.lot_ids:
                rec.lot_ids.sudo().write({"gem_eta_monterrey": next_dt})
            rec.message_post(
                body=_("📅 Pasada a siguiente entrega: nuevo ETA Monterrey <b>%s</b> (Motivo: %s).")
                % (next_dt.isoformat(), reason_lbl)
            )
        return True

    def _serialize_logistics_shipment(self):
        self.ensure_one()
        stage_labels = dict(self._fields["state"].selection)
        carrier_labels = dict(self._fields["carrier"].selection)
        origin_labels = dict(self._fields["origin_hub"].selection)
        origin_type_labels = dict(ORIGIN_TYPE_SELECTION)
        next_st = NEXT_SHIPMENT_STAGE.get(self.state, "")
        received_lots = len(self.lot_ids.filtered(lambda l: l.gem_transit_state == "received" or l.product_qty > 0.0001))
        sister_cos = sorted({_infer_sister_company_from_lot(l) for l in self.lot_ids})
        return {
            "id": self.id,
            "name": self.name,
            "carrier": self.carrier,
            "carrier_label": carrier_labels.get(self.carrier, self.carrier or ""),
            "tracking_number": self.tracking_number or "",
            "tracking_url": self.tracking_url or "",
            "origin_hub": self.origin_hub,
            "origin_label": origin_labels.get(self.origin_hub, self.origin_hub or ""),
            "origin_type": self.origin_type or "usa_laredo",
            "origin_type_label": origin_type_labels.get(self.origin_type or "usa_laredo", ""),
            "entry_type": self.entry_type or "normal",
            "sent_without_payment": bool(self.sent_without_payment),
            "state": self.state,
            "state_label": stage_labels.get(self.state, self.state),
            "next_state": next_st,
            "next_state_label": stage_labels.get(next_st, "") if next_st else "",
            "eta_hub": self.eta_hub or "laredo",
            "eta_hub_label": "Apodaca" if self.eta_hub == "apodaca" else "Laredo",
            "eta_laredo": self.eta_laredo.isoformat() if self.eta_laredo else "",
            "eta_monterrey": self.eta_monterrey.isoformat() if self.eta_monterrey else "",
            "is_delayed": bool(self.is_delayed),
            "delay_reason": self.delay_reason or "",
            "is_direct_client": bool(self.is_direct_client),
            "is_external": bool(self.is_external),
            "direct_client_name": self.direct_client_partner_id.display_name if self.direct_client_partner_id else "",
            "lot_count": self.lot_count,
            "received_lots": received_lots,
            "po_count": self.po_count,
            "bill_count": len(self.vendor_bill_ids),
            "bill_names": [b.name for b in self.vendor_bill_ids],
            "po_names": [p.name for p in self.purchase_order_ids],
            "sister_companies": sister_cos,
            "total_indirect_usd": self.total_indirect_usd,
            "total_indirect_mxn": self.total_indirect_mxn,
            "cost_pobox_usd": self.cost_pobox_usd,
            "indirect_applied": bool(self.indirect_applied),
            "open_incident_count": self.open_incident_count,
            "dicex_stage": self.dicex_stage or "none",
            "lots": [
                {
                    "id": l.id,
                    "name": l.name,
                    "cert_number": l.gem_cert_number or "",
                    "supplier_sku": l.gem_supplier_sku or "",
                    "shape": l.gem_shape or l.gem_subfamily or "",
                    "carat": l.gem_carat or 0.0,
                    "color": l.gem_color or "",
                    "clarity": l.gem_clarity or "",
                    "sister_company": _infer_sister_company_from_lot(l),
                    "description": f"{l.gem_shape or l.gem_subfamily or l.product_id.display_name} {l.gem_carat or ''}ct {l.gem_color or ''} {l.gem_clarity or ''}".strip(),
                    "received": l.gem_transit_state == "received" or l.product_qty > 0.0001,
                    "cost_mxn": round(l.standard_price or 0.0, 2),
                }
                for l in self.lot_ids
            ],
        }

    @api.model
    def action_logistics_cockpit_data(self, filters=None):
        """Return full Logistics Command Center payload: KPIs, active/history shipments, and incidents."""
        filters = filters or {}
        company_ids = self.env.companies.ids
        all_shipments = self.search([("company_id", "in", company_ids), ("state", "!=", "cancel")], order="id desc", limit=200)

        stage_f = (filters.get("stage") or "active").strip()
        q = (filters.get("search") or "").strip().lower()

        filtered = all_shipments
        if stage_f == "active":
            filtered = filtered.filtered(lambda s: s.state != "received")
        elif stage_f == "delayed":
            filtered = filtered.filtered(lambda s: s.is_delayed)
        elif stage_f == "history":
            filtered = filtered.filtered(lambda s: s.state == "received")
        elif stage_f and stage_f != "all":
            filtered = filtered.filtered(lambda s: s.state == stage_f)

        if q:
            filtered = filtered.filtered(
                lambda s: q in (s.name or "").lower()
                or q in (s.tracking_number or "").lower()
                or any(q in (p.name or "").lower() for p in s.purchase_order_ids)
                or any(q in (l.name or "").lower() or q in (l.gem_cert_number or "").lower() or q in (l.gem_supplier_sku or "").lower() for l in s.lot_ids)
            )

        Incident = self.env["corpdiam.logistics.incident"]
        incidents = Incident.search([("company_id", "in", company_ids)], order="state asc, id desc", limit=100)
        inc_type_labels = dict(Incident._fields["incident_type"].selection)
        inc_sev_labels = dict(Incident._fields["severity"].selection)
        inc_state_labels = dict(Incident._fields["state"].selection)

        active_ships = all_shipments.filtered(lambda s: s.state != "received")
        Loan = self.env["corpdiam.gem.loan"]
        active_loans = Loan.search([("company_id", "in", company_ids), ("state", "in", ("draft", "out"))])
        out_loans = active_loans.filtered(lambda l: l.state == "out")
        outbound_active = self.env["corpdiam.client.shipment"].search_count([
            ("company_id", "in", company_ids),
            ("state", "in", ("draft", "shipped", "incident")),
        ])
        vault_out = self.env["corpdiam.vault.movement"].search_count([
            ("company_id", "in", company_ids),
            ("state", "=", "out"),
        ])
        active_holds = self.env["corpdiam.gem.hold"].search_count([
            ("company_id", "in", company_ids),
            ("state", "=", "active"),
        ])
        pending_handovers = self.env["corpdiam.internal.handover"].search_count([
            ("company_id", "in", company_ids),
            ("state", "=", "pending"),
        ])
        open_deliveries = self.env["corpdiam.delivery.request"].search_count([
            ("company_id", "in", company_ids),
            ("state", "not in", ("delivered", "cancel")),
        ])

        # Count vendor bills without tracking
        linked_bill_ids = set(all_shipments.mapped("vendor_bill_ids").ids)
        all_bills = self.env["account.move"].search([
            ("company_id", "in", company_ids),
            ("move_type", "=", "in_invoice"),
            ("state", "!=", "cancel"),
        ], limit=200)
        no_tracking_bills = all_bills.filtered(lambda b: b.id not in linked_bill_ids)

        kpis = {
            "active_count": len(active_ships),
            "in_transit_count": len(active_ships.filtered(lambda s: s.state == "in_transit")),
            "customs_count": len(active_ships.filtered(lambda s: s.state == "customs")),
            "lpe_count": len(active_ships.filtered(lambda s: s.state == "lpe")),
            "delayed_count": len(active_ships.filtered(lambda s: s.is_delayed)),
            "open_incidents": len(incidents.filtered(lambda i: i.state != "resolved")),
            "total_indirect_mxn": round(sum(s.total_indirect_mxn for s in active_ships), 2),
            "active_loans": len(active_loans),
            "overdue_loans": len(out_loans.filtered(lambda l: l.alert_level in ("warning", "danger"))),
            "outbound_active": outbound_active,
            "vault_out": vault_out,
            "active_holds": active_holds,
            "pending_handovers": pending_handovers,
            "open_deliveries": open_deliveries,
            "no_tracking_bills": len(no_tracking_bills),
            "pending_qc_count": self.env["purchase.order"].with_context(allowed_company_ids=company_ids).action_get_logistics_incoming_pos("", "qc").get("count", 0),
            "pending_receptions_count": self.env["purchase.order"].with_context(allowed_company_ids=company_ids).action_get_logistics_incoming_pos("", "receptions").get("count", 0),
            "pending_partials_count": self.env["purchase.order"].with_context(allowed_company_ids=company_ids).action_get_logistics_incoming_pos("", "partials").get("count", 0),
            "pending_deliveries_count": self.env["stock.picking"].sudo().search_count([
                ("company_id", "in", company_ids),
                ("picking_type_code", "=", "outgoing"),
                ("state", "not in", ("done", "cancel")),
                ("sale_id", "!=", False),
            ]),
        }

        return {
            "shipments": [s._serialize_logistics_shipment() for s in filtered[:100]],
            "incidents": [
                {
                    "id": inc.id,
                    "name": inc.name,
                    "shipment_id": inc.shipment_id.id if inc.shipment_id else False,
                    "shipment_name": inc.shipment_id.name if inc.shipment_id else "—",
                    "lot_name": inc.lot_id.name if inc.lot_id else "",
                    "incident_type": inc.incident_type,
                    "incident_type_label": inc_type_labels.get(inc.incident_type, ""),
                    "severity": inc.severity,
                    "severity_label": inc_sev_labels.get(inc.severity, ""),
                    "state": inc.state,
                    "state_label": inc_state_labels.get(inc.state, ""),
                    "description": inc.description or "",
                    "resolution_note": inc.resolution_note or "",
                    "responsible_name": inc.responsible_id.name if inc.responsible_id else "",
                    "create_date": fields.Datetime.to_string(inc.create_date)[:16] if inc.create_date else "",
                }
                for inc in incidents
            ],
            "kpis": kpis,
            "active_company_name": self.env.company.name,
        }

    # ==================== SIN TRACKING / FACTURAS DE PROVEEDOR (2.1-01..05, 2.2-01..04) ====================
    @api.model
    def action_logistics_bills_data(self, bill_filter="no_tracking", search=""):
        company_ids = self.env.companies.ids
        all_shipments = self.search([("company_id", "in", company_ids), ("state", "!=", "cancel")])
        bill_to_ships = {}
        for sh in all_shipments:
            for b in sh.vendor_bill_ids:
                bill_to_ships.setdefault(b.id, []).append(sh)

        bills = self.env["account.move"].search([
            ("company_id", "in", company_ids),
            ("move_type", "=", "in_invoice"),
            ("state", "!=", "cancel"),
        ], order="invoice_date desc, id desc", limit=150)

        today = fields.Date.context_today(self)
        q = (search or "").strip().lower()
        rows = []
        for b in bills:
            ships = bill_to_ships.get(b.id, [])
            has_tracking = bool(ships)
            is_paid = b.payment_state in ("paid", "in_payment")
            if bill_filter == "no_tracking" and has_tracking:
                continue
            if bill_filter == "paid_no_tracking" and (has_tracking or not is_paid):
                continue
            if q:
                hay = f"{b.name} {b.ref or ''} {b.partner_id.display_name if b.partner_id else ''} {b.invoice_origin or ''}".lower()
                if q not in hay:
                    continue
            ref_date = b.invoice_date or b.create_date.date()
            age_days = max(0, (today - ref_date).days) if ref_date else 0
            line_items = [
                {
                    "id": ln.id,
                    "description": (ln.name or ln.product_id.display_name or "")[:120],
                    "qty": ln.quantity,
                    "price_unit": round(ln.price_unit, 2),
                }
                for ln in b.invoice_line_ids.filtered(lambda l: l.display_type == "product")
            ]
            rows.append({
                "id": b.id,
                "name": b.name,
                "ref": b.ref or b.name,
                "partner_id": b.partner_id.id if b.partner_id else False,
                "partner_name": b.partner_id.display_name if b.partner_id else "—",
                "invoice_origin": b.invoice_origin or "",
                "date": ref_date.isoformat() if ref_date else "",
                "age_days": age_days,
                "alert_10d": age_days >= 10 and not has_tracking,
                "is_paid": is_paid,
                "payment_label": "Pagada" if is_paid else "Sin pagar",
                "amount_total": round(b.amount_total, 2),
                "currency_name": b.currency_id.name if b.currency_id else "MXN",
                "item_count": len(line_items),
                "lines": line_items,
                "has_tracking": has_tracking,
                "shipment_names": [s.name for s in ships],
            })
        return rows[:80]

    @api.model
    def action_logistics_assign_bill_tracking(self, bill_id, payload):
        """Req 2.2-03, 2.1-05, ODOO-06: Assign tracking from Vendor Bill -> creates Guide, auto-calculates ETA MTY, moves linked POs to En Tránsito!"""
        bill = self.env["account.move"].browse(int(bill_id))
        if not bill.exists():
            raise UserError(_("Factura no encontrada."))
        payload = payload or {}
        origin_type = payload.get("origin_type") or "usa_laredo"
        eta_laredo = payload.get("eta_laredo") or False
        eta_mty = payload.get("eta_monterrey") or False
        if eta_laredo and not eta_mty:
            eta_mty = self._compute_next_mty_delivery_date(eta_laredo, origin_type).isoformat()

        entry_type = payload.get("entry_type") or "normal"
        origin_hub = "india" if origin_type == "india_formal" else "usa"
        po_ids = bill.invoice_line_ids.mapped("purchase_line_id.order_id").ids

        eta_hub = payload.get("eta_hub") or "laredo"
        bill_ship, bill_wire, goods_val = self._extract_bill_costs_from_records(bill, self.env["purchase.order"].sudo().browse(po_ids))
        auto_pobox = 10.0 if eta_hub == "laredo" else 0.0
        auto_trans = round(goods_val * 0.015, 2) if eta_hub == "laredo" else 0.0
        ship = self.create({
            "carrier": payload.get("carrier") or "fedex",
            "tracking_number": (payload.get("tracking_number") or "").strip() or False,
            "origin_hub": origin_hub,
            "origin_type": origin_type,
            "entry_type": entry_type,
            "is_direct_client": entry_type == "direct_client",
            "is_external": entry_type == "carry_on" or not (payload.get("tracking_number") or "").strip(),
            "sent_without_payment": bill.payment_state not in ("paid", "in_payment"),
            "eta_hub": eta_hub,
            "eta_laredo": eta_laredo,
            "eta_monterrey": eta_mty,
            "initial_eta_monterrey": eta_mty,
            "cost_shipping_usd": bill_ship,
            "cost_wire_usd": bill_wire,
            "cost_pobox_usd": auto_pobox,
            "cost_transport_usd": auto_trans,
            "vendor_bill_ids": [(6, 0, [bill.id])],
            "purchase_order_ids": [(6, 0, po_ids)],
            "state": "in_transit",
            "date_shipped": fields.Datetime.now(),
        })
        if po_ids:
            self.env["purchase.order"].browse(po_ids).write({"gem_purchase_stage": "in_transit"})
        return ship._serialize_logistics_shipment()

    # ==================== RECEPCIÓN EN LOTE POR GUÍA (2.6-01..07, ODOO-01..04) ====================
    @api.model
    def action_logistics_receive_guide_batch(self, shipment_id, items_payload=None):
        """Receive an entire guide in 1 modal: OK or Incident per piece, cert as serial, block on incident, auto-create Internal Handovers!"""
        ship = self.browse(int(shipment_id))
        if not ship.exists():
            raise UserError(_("Guía no encontrada."))
        now = fields.Datetime.now()
        if not ship.date_reception_start:
            ship.write({"date_reception_start": now})

        items_map = {int(x["lot_id"]): x for x in (items_payload or []) if x.get("lot_id")}
        handover_buckets = {"vale_didi": [], "vale_born": [], "brenda_lpe": [], "seguridad_vault": []}
        ok_count = 0
        inc_count = 0

        for lot in ship.lot_ids:
            cfg = items_map.get(lot.id, {"status": "ok"})
            status = cfg.get("status", "ok")
            # Req ODOO-03: For diamonds with certificate, ensure certificate is recorded as serial/ref
            if (cfg.get("cert_number") or "").strip():
                lot.sudo().write({"gem_cert_number": cfg["cert_number"].strip()})

            if status == "incident":
                inc_count += 1
                lot.sudo().write({"gem_state": "hold", "gem_transit_state": "received"})
                self.env["corpdiam.logistics.incident"].create({
                    "shipment_id": ship.id,
                    "lot_id": lot.id,
                    "incident_type": cfg.get("incident_type") or "damaged",
                    "severity": "high",
                    "description": (cfg.get("incident_note") or f"Incidencia reportada al recibir guía {ship.name}."),
                })
            else:
                ok_count += 1
                lot.sudo().write({"gem_transit_state": "received"})
                sis = _infer_sister_company_from_lot(lot)
                if sis in ("DIDI", "DC"):
                    handover_buckets["vale_didi"].append(lot.id)
                elif sis == "BORN":
                    handover_buckets["vale_born"].append(lot.id)
                elif lot.gem_kind in ("diamond_nat", "diamond_lab") and not lot.gem_reserved_sale_id:
                    handover_buckets["seguridad_vault"].append(lot.id)
                else:
                    handover_buckets["brenda_lpe"].append(lot.id)

        # Auto-create Internal Handovers (Req 2.6-05, 2.6-06, ODOO-04)
        Handover = self.env["corpdiam.internal.handover"]
        created_handovers = []
        for dest, lot_ids in handover_buckets.items():
            if lot_ids:
                ho = Handover.create({"shipment_id": ship.id, "destination": dest, "lot_ids": [(6, 0, lot_ids)]})
                created_handovers.append(ho.name)

        ship.write({"state": "received", "date_received": now, "date_reception_end": now})
        if ship.purchase_order_ids:
            ship.purchase_order_ids.write({"gem_purchase_stage": "received"})
        ship.message_post(
            body=_("✅ Recepción MTY completada: %d pieza(s) OK, %d con incidencia. Entregas internas creadas: %s.")
            % (ok_count, inc_count, ", ".join(created_handovers) or "ninguna")
        )
        return {"ok_count": ok_count, "incident_count": inc_count, "handovers": created_handovers}

    # ==================== DASHBOARDS KPIs (SECCIÓN 5: 10 LOGÍSTICA + 10 INVENTARIO) ====================
    @api.model
    def action_logistics_dashboards_data(self):
        company_ids = self.env.companies.ids
        ships = self.search([("company_id", "in", company_ids), ("state", "!=", "cancel")])
        received_ships = ships.filtered(lambda s: s.state == "received")
        on_time = received_ships.filtered(
            lambda s: (s.date_received.date() <= (s.initial_eta_monterrey or s.eta_monterrey))
            if (s.date_received and (s.initial_eta_monterrey or s.eta_monterrey)) else True
        )
        on_time_pct = round((len(on_time) / len(received_ships)) * 100.0, 1) if received_ships else 100.0
        transit_days = [
            max(0, (s.date_received - s.date_shipped).days)
            for s in received_ships if s.date_received and s.date_shipped
        ]
        avg_transit_days = round(sum(transit_days) / len(transit_days), 1) if transit_days else 0.0
        rec_hours = [s.reception_hours for s in received_ships if s.reception_hours > 0]
        avg_rec_hours = round(sum(rec_hours) / len(rec_hours), 1) if rec_hours else 0.0

        laredo_recs = self.env["corpdiam.laredo.delivery"].search([("company_id", "in", company_ids)])
        laredo_total_usd = round(sum(laredo_recs.mapped("total_transport_usd")), 2)
        laredo_min_days = len(laredo_recs.filtered(lambda r: r.applied_minimum))

        # India partner $10,000 USD accumulator (req 2.5-11)
        india_draft_ships = ships.filtered(lambda s: s.origin_hub == "india" and s.state == "draft")
        india_pending_usd = round(
            sum(
                (l.standard_price or 0.0) / (s.exchange_rate or 20.0)
                for s in india_draft_ships for l in s.lot_ids
            ),
            2,
        )

        # Inventory KPIs (Section 5.2)
        lots = self.env["stock.lot"].search([("company_id", "in", company_ids), ("is_gem_vault", "=", True)])
        avail_lots = lots.filtered(lambda l: l.gem_state == "available")
        today = date.today()
        ages = [max(0, (today - l.create_date.date()).days) for l in avail_lots if l.create_date]
        avg_age_days = round(sum(ages) / len(ages), 1) if ages else 0.0
        capital_mxn = round(sum((l.standard_price or 0.0) + (l.gem_indirect_cost_mxn or 0.0) for l in avail_lots), 2)
        potential_sale_mxn = round(sum((l.gem_price_oro or 0.0) for l in avail_lots), 2)

        return {
            "logistics": {
                "on_time_pct": on_time_pct,
                "avg_transit_days": avg_transit_days,
                "avg_reception_hours": avg_rec_hours,
                "delayed_active": len(ships.filtered(lambda s: s.is_delayed)),
                "open_incidents": self.env["corpdiam.logistics.incident"].search_count([("company_id", "in", company_ids), ("state", "!=", "resolved")]),
                "laredo_total_usd": laredo_total_usd,
                "laredo_min_days": laredo_min_days,
                "outbound_total_mxn": round(sum(self.env["corpdiam.client.shipment"].search([("company_id", "in", company_ids), ("state", "!=", "cancel")]).mapped("shipping_cost_mxn")), 2),
                "india_pending_usd": india_pending_usd,
                "india_ready_10k": india_pending_usd >= 10000.0,
            },
            "inventory": {
                "available_count": len(avail_lots),
                "total_carat": round(sum(avail_lots.mapped("gem_carat")), 2),
                "capital_mxn": capital_mxn,
                "potential_sale_mxn": potential_sale_mxn,
                "potential_margin_mxn": round(max(0.0, potential_sale_mxn - capital_mxn), 2),
                "avg_age_days": avg_age_days,
                "active_loans": self.env["corpdiam.gem.loan"].search_count([("company_id", "in", company_ids), ("state", "=", "out")]),
                "active_holds": self.env["corpdiam.gem.hold"].search_count([("company_id", "in", company_ids), ("state", "=", "active")]),
                "vault_out": self.env["corpdiam.vault.movement"].search_count([("company_id", "in", company_ids), ("state", "=", "out")]),
                "memo_pieces": len(lots.filtered(lambda l: l.gem_is_memo and l.gem_state == "memo")),
            },
        }

    # ==================== EXISTING RPCs PRESERVED ====================
    @api.model
    def action_logistics_move_next_delivery(self, shipment_id, reason="late_at_pobox"):
        ship = self.browse(int(shipment_id))
        if not ship.exists():
            raise UserError(_("Guía no encontrada."))
        ship.action_move_next_delivery(reason=reason)
        return ship._serialize_logistics_shipment()

    @api.model
    def action_logistics_quick_create_shipment(self, payload):
        payload = payload or {}
        origin_type = payload.get("origin_type") or ("india_formal" if payload.get("origin_hub") == "india" else "usa_laredo")
        eta_laredo = payload.get("eta_laredo") or False
        eta_mty = payload.get("eta_monterrey") or False
        if eta_laredo and not eta_mty:
            eta_mty = self._compute_next_mty_delivery_date(eta_laredo, origin_type).isoformat()
        vals = {
            "carrier": payload.get("carrier") or "fedex",
            "tracking_number": (payload.get("tracking_number") or "").strip() or False,
            "origin_hub": payload.get("origin_hub") or ("india" if origin_type == "india_formal" else "usa"),
            "origin_type": origin_type,
            "eta_hub": payload.get("eta_hub") or "laredo",
            "eta_laredo": eta_laredo,
            "eta_monterrey": eta_mty,
            "initial_eta_monterrey": eta_mty,
            "exchange_rate": float(payload.get("exchange_rate") or 20.0),
            "cost_wire_usd": float(payload.get("cost_wire_usd") or 0.0),
            "cost_shipping_usd": float(payload.get("cost_shipping_usd") or 0.0),
            "cost_pobox_usd": float(payload.get("cost_pobox_usd") if payload.get("cost_pobox_usd") is not None else (10.0 if origin_type == "usa_laredo" else 0.0)),
            "cost_transport_usd": float(payload.get("cost_transport_usd") or 0.0),
            "cost_logistics_usd": float(payload.get("cost_logistics_usd") or 0.0),
            "cost_strategy_usd": float(payload.get("cost_strategy_usd") or 0.0),
            "cost_other_mxn": float(payload.get("cost_other_mxn") or 0.0),
            "is_direct_client": bool(payload.get("is_direct_client", False)),
            "is_external": bool(payload.get("is_external", False)),
            "notes": (payload.get("notes") or "").strip() or False,
        }
        ship = self.create(vals)
        return {"id": ship.id, "name": ship.name}

    @api.model
    def action_logistics_advance_shipment(self, shipment_id):
        ship = self.browse(int(shipment_id))
        if not ship.exists():
            raise UserError(_("Guía no encontrada."))
        method_map = {
            "draft": "action_mark_in_transit",
            "in_transit": "action_mark_customs",
            "customs": "action_mark_lpe",
            "lpe": "action_mark_received",
        }
        method_name = method_map.get(ship.state)
        if not method_name:
            return {"state": ship.state}
        getattr(ship, method_name)()
        return {"id": ship.id, "name": ship.name, "state": ship.state}

    @api.model
    def action_logistics_merge_shipments(self, shipment_ids):
        ships = self.browse([int(sid) for sid in (shipment_ids or [])]).exists()
        if len(ships) < 2:
            raise UserError(_("Selecciona al menos 2 guías para unirlas."))
        if any(s.state in ("received", "cancel") for s in ships):
            raise UserError(_("Solo se pueden unir guías activas (no recibidas ni canceladas)."))

        primary = ships[0]
        others = ships[1:]
        all_lots = primary.lot_ids | others.mapped("lot_ids")
        all_pos = primary.purchase_order_ids | others.mapped("purchase_order_ids")
        all_bills = primary.vendor_bill_ids | others.mapped("vendor_bill_ids")

        primary.write({
            "lot_ids": [(6, 0, all_lots.ids)],
            "purchase_order_ids": [(6, 0, all_pos.ids)],
            "vendor_bill_ids": [(6, 0, all_bills.ids)],
            "cost_wire_usd": primary.cost_wire_usd + sum(others.mapped("cost_wire_usd")),
            "cost_shipping_usd": primary.cost_shipping_usd + sum(others.mapped("cost_shipping_usd")),
            "cost_transport_usd": primary.cost_transport_usd + sum(others.mapped("cost_transport_usd")),
            "cost_logistics_usd": primary.cost_logistics_usd + sum(others.mapped("cost_logistics_usd")),
            "cost_strategy_usd": primary.cost_strategy_usd + sum(others.mapped("cost_strategy_usd")),
            "cost_other_mxn": primary.cost_other_mxn + sum(others.mapped("cost_other_mxn")),
        })
        others_names = ", ".join(others.mapped("name"))
        others.action_cancel()
        primary.message_post(body=_("🔗 Guías consolidadas en <b>%s</b>: %s.") % (primary.name, others_names))
        return {"primary_id": primary.id, "primary_name": primary.name, "merged": others_names}

    @api.model
    def action_logistics_split_shipment(self, shipment_id, lot_ids=None, new_tracking=""):
        ship = self.browse(int(shipment_id))
        if not ship.exists():
            raise UserError(_("Guía no encontrada."))
        split_lot_ids = [int(lid) for lid in (lot_ids or []) if int(lid) in ship.lot_ids.ids]
        if not split_lot_ids:
            raise UserError(_("Selecciona al menos una pieza de la guía para separar."))
        if len(split_lot_ids) == len(ship.lot_ids):
            raise UserError(_("Deja al menos una pieza en la guía original al separar."))

        new_ship = self.create({
            "carrier": ship.carrier,
            "tracking_number": (new_tracking or "").strip() or False,
            "origin_hub": ship.origin_hub,
            "origin_type": ship.origin_type,
            "eta_laredo": ship.eta_laredo,
            "eta_monterrey": ship.eta_monterrey,
            "state": ship.state,
            "lot_ids": [(6, 0, split_lot_ids)],
        })
        remaining_ids = [lid for lid in ship.lot_ids.ids if lid not in split_lot_ids]
        ship.write({"lot_ids": [(6, 0, remaining_ids)]})
        ship.message_post(body=_("✂️ Se separaron %d pieza(s) hacia la nueva guía <b>%s</b>.") % (len(split_lot_ids), new_ship.name))
        return {"new_shipment_id": new_ship.id, "new_shipment_name": new_ship.name}

    @api.model
    def action_logistics_toggle_flag(self, shipment_id, flag_name):
        if flag_name not in ("is_direct_client", "is_external"):
            raise UserError(_("Bandera inválida."))
        ship = self.browse(int(shipment_id))
        if not ship.exists():
            raise UserError(_("Guía no encontrada."))
        new_val = not bool(ship[flag_name])
        ship.write({flag_name: new_val})
        return {"id": ship.id, flag_name: new_val}

    @api.model
    def action_logistics_create_incident(self, payload):
        payload = payload or {}
        desc = (payload.get("description") or "").strip()
        if not desc:
            raise UserError(_("Describe la incidencia antes de guardarla."))
        inc = self.env["corpdiam.logistics.incident"].create({
            "shipment_id": int(payload["shipment_id"]) if payload.get("shipment_id") else False,
            "lot_id": int(payload["lot_id"]) if payload.get("lot_id") else False,
            "incident_type": payload.get("incident_type") or "missing_piece",
            "severity": payload.get("severity") or "high",
            "description": desc,
        })
        return {"id": inc.id, "name": inc.name}

    @api.model
    def action_logistics_resolve_incident(self, incident_id, resolution_note=""):
        inc = self.env["corpdiam.logistics.incident"].browse(int(incident_id))
        if not inc.exists():
            raise UserError(_("Incidencia no encontrada."))
        inc.action_resolve(note=(resolution_note or "").strip())
        return {"id": inc.id, "state": inc.state}


    @api.depends(
        "cost_wire_usd", "cost_shipping_usd", "cost_transport_usd",
        "cost_pobox_usd", "cost_logistics_usd", "cost_strategy_usd",
        "cost_other_mxn", "cost_iva_mxn", "cost_broker_mxn", "cost_customs_transport_mxn",
        "exchange_rate",
    )
    def _compute_indirect_totals(self):
        super()._compute_indirect_totals()
        for rec in self:
            pobox = rec.cost_pobox_usd or 0.0
            rate = rec.exchange_rate if rec.exchange_rate and rec.exchange_rate > 0 else 20.0
            if pobox:
                rec.total_indirect_usd = round((rec.total_indirect_usd or 0.0) + pobox, 2)
            mxn_extra = (rec.cost_broker_mxn or 0.0) + (rec.cost_customs_transport_mxn or 0.0)
            usd_base = rec.total_indirect_usd or 0.0
            rec.total_indirect_mxn = round(
                usd_base * rate + (rec.cost_other_mxn or 0.0) + (rec.cost_iva_mxn or 0.0) + mxn_extra,
                2,
            )

    @api.model
    def _extract_bill_costs_from_records(self, bills, pos=None):
        """Extract Shipping, Wire Transfer, and Goods (pieces) subtotal from linked vendor bills / POs."""
        all_bills = bills.sudo() if bills else self.env["account.move"].sudo()
        if pos:
            all_bills |= pos.sudo().mapped("invoice_ids")
        all_bills = all_bills.filtered(lambda b: b.exists() and b.state != "cancel")

        shipping = 0.0
        wire = 0.0
        goods = 0.0
        for b in all_bills:
            for ln in b.invoice_line_ids.filtered(lambda l: not l.display_type):
                nm = (ln.name or "").lower()
                sub = abs(float(ln.price_subtotal or 0.0))
                if "shipping" in nm or "flete" in nm or "envío proveedor" in nm:
                    shipping += sub
                elif "wire" in nm or "transferencia" in nm:
                    wire += sub
                elif "aduana" in nm or "indirecto" in nm or "iva" in nm:
                    continue
                else:
                    goods += sub
        if goods <= 0 and pos:
            for po in pos.sudo():
                for pl in po.order_line.filtered(lambda l: not l.display_type):
                    goods += abs(float(pl.price_subtotal or 0.0))
        return round(shipping, 2), round(wire, 2), round(goods, 2)

    @api.model
    def action_logistics_get_dest_costs(self, shipment_id):
        """Return Costos en Destino payload for a guide (auto-pulling Shipping/Wire from bills + Laredo auto PO Box $10 & 1.5%)."""
        sh = self.sudo().browse(int(shipment_id or 0))
        if not sh.exists():
            raise UserError(_("Guía no encontrada."))
        bill_ship, bill_wire, goods_val = self._extract_bill_costs_from_records(sh.vendor_bill_ids, sh.purchase_order_ids)
        hub = sh.eta_hub or "laredo"
        ship_val = sh.cost_shipping_usd if sh.cost_shipping_usd else bill_ship
        wire_val = sh.cost_wire_usd if sh.cost_wire_usd else bill_wire
        pobox_val = sh.cost_pobox_usd if (hub == "laredo" and sh.cost_pobox_usd) else (10.0 if hub == "laredo" else 0.0)
        auto_trans = round(goods_val * 0.015, 2)
        trans_val = sh.cost_transport_usd if (hub == "laredo" and sh.cost_transport_usd) else (auto_trans if hub == "laredo" else 0.0)
        rate = 0.0
        rate_source = "Manual"
        # 1. Pull actual exchange rate from paid/posted USD vendor bill if present
        all_bills = sh.vendor_bill_ids | sh.purchase_order_ids.mapped("invoice_ids")
        usd_bills = all_bills.filtered(lambda b: b.move_type == "in_invoice" and b.state == "posted" and b.currency_id.name == "USD" and b.amount_total > 0)
        paid_usd = usd_bills.filtered(lambda b: b.payment_state in ("paid", "in_payment", "partial")) or usd_bills
        if paid_usd:
            b0 = paid_usd[0]
            calc_r = abs((b0.amount_total_signed or 0.0) / b0.amount_total)
            if 10.0 < calc_r < 35.0:
                rate = round(calc_r, 4)
                rate_source = "Factura pagada" if b0.payment_state in ("paid", "in_payment") else "Factura USD"
        # 2. Otherwise pull Odoo's daily USD -> MXN exchange rate
        if not rate:
            usd_cur = self.env["res.currency"].sudo().search([("name", "=", "USD")], limit=1)
            mxn_cur = self.env["res.currency"].sudo().search([("name", "=", "MXN")], limit=1)
            if usd_cur and mxn_cur:
                try:
                    daily_r = usd_cur._convert(1.0, mxn_cur, sh.company_id or self.env.company, fields.Date.context_today(self), round=False)
                    if 10.0 < daily_r < 35.0:
                        rate = round(daily_r, 4)
                        rate_source = "Tipo de cambio del día"
                except Exception:
                    pass
        if not rate:
            rate = sh.exchange_rate if (sh.exchange_rate and sh.exchange_rate > 0) else 20.0
        return {
            "id": sh.id,
            "name": sh.name,
            "carrier_label": dict(self._fields["carrier"].selection).get(sh.carrier, sh.carrier or ""),
            "tracking_number": sh.tracking_number or "",
            "eta_hub": hub,
            "goods_value_usd": goods_val,
            "auto_laredo_transport_usd": auto_trans,
            "bill_shipping_usd": bill_ship,
            "bill_wire_usd": bill_wire,
            "exchange_rate": rate,
            "exchange_rate_source": rate_source,
            "cost_shipping_usd": round(ship_val, 2),
            "cost_wire_usd": round(wire_val, 2),
            "cost_pobox_usd": round(pobox_val, 2),
            "cost_transport_usd": round(trans_val, 2),
            "cost_iva_mxn": round(sh.cost_iva_mxn or 0.0, 2),
            "cost_broker_mxn": round(sh.cost_broker_mxn or 0.0, 2),
            "cost_customs_transport_mxn": round(sh.cost_customs_transport_mxn or 0.0, 2),
            "total_indirect_mxn": round(sh.total_indirect_mxn or 0.0, 2),
        }

    @api.model
    def action_logistics_save_dest_costs(self, shipment_id, payload=None):
        """Save Costos en Destino (Laredo auto/editable or Apodaca manual MXN) and recompute indirect totals."""
        sh = self.sudo().browse(int(shipment_id or 0))
        if not sh.exists():
            raise UserError(_("Guía no encontrada."))
        p = payload or {}
        hub = p.get("eta_hub") or sh.eta_hub or "laredo"
        rate = float(p.get("exchange_rate") or sh.exchange_rate or 20.0)
        if rate <= 0:
            rate = 20.0
        vals = {
            "eta_hub": hub,
            "exchange_rate": rate,
            "cost_shipping_usd": float(p.get("cost_shipping_usd") or 0.0),
            "cost_wire_usd": float(p.get("cost_wire_usd") or 0.0),
        }
        if hub == "laredo":
            vals.update({
                "cost_pobox_usd": float(p.get("cost_pobox_usd") or 0.0),
                "cost_transport_usd": float(p.get("cost_transport_usd") or 0.0),
                "cost_iva_mxn": 0.0,
                "cost_broker_mxn": 0.0,
                "cost_customs_transport_mxn": 0.0,
            })
        else:
            vals.update({
                "cost_pobox_usd": 0.0,
                "cost_transport_usd": 0.0,
                "cost_iva_mxn": float(p.get("cost_iva_mxn") or 0.0),
                "cost_broker_mxn": float(p.get("cost_broker_mxn") or 0.0),
                "cost_customs_transport_mxn": float(p.get("cost_customs_transport_mxn") or 0.0),
            })
        sh.write(vals)
        return {
            "ok": True,
            "name": sh.name,
            "total_indirect_usd": sh.total_indirect_usd,
            "total_indirect_mxn": sh.total_indirect_mxn,
            "message": f"Costos destino guardados en {sh.name} ({'ETA Apodaca' if hub == 'apodaca' else 'ETA Laredo'}).",
        }
