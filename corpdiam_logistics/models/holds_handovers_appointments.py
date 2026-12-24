from datetime import timedelta
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CorpdiamGemHold(models.Model):
    _name = "corpdiam.gem.hold"
    _description = "Hold / Apartado de Pieza con Vencimiento y Traspaso"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Hold", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    lot_id = fields.Many2one("stock.lot", string="Pieza (Folio / Cert.)", required=True, index=True, tracking=True)
    salesperson_id = fields.Many2one("res.users", string="Vendedora Actual", required=True, default=lambda self: self.env.user, tracking=True)
    hold_type = fields.Selection(
        [("hold", "Hold / Apartado"), ("loan", "Préstamo / Memo")],
        string="Tipo",
        required=True,
        default="hold",
        index=True,
        tracking=True,
    )
    partner_id = fields.Many2one("res.partner", string="Cliente Reservado", tracking=True)
    expiry_alarm_sent = fields.Boolean(string="Alarma Vencimiento Enviada", default=False, copy=False)
    date_start = fields.Date(string="Fecha Inicio", required=True, default=fields.Date.context_today)
    duration_days = fields.Integer(string="Días de Hold", default=10)
    date_expire = fields.Date(string="Fecha Vencimiento", compute="_compute_expire", store=True, tracking=True)
    days_remaining = fields.Integer(string="Días Restantes", compute="_compute_status_days")
    is_expired = fields.Boolean(string="Vencido", compute="_compute_status_days")
    state = fields.Selection([
        ("active", "En Hold"),
        ("released", "Liberado"),
        ("converted", "Vendido"),
        ("expired", "Vencido / Liberado"),
    ], string="Estado", required=True, default="active", index=True, tracking=True)
    transfer_log = fields.Text(string="Historial de Traspasos", readonly=True)
    notes = fields.Text(string="Notas")

    @api.depends("date_start", "duration_days")
    def _compute_expire(self):
        for rec in self:
            rec.date_expire = (rec.date_start + timedelta(days=rec.duration_days or 10)) if rec.date_start else False

    @api.depends("date_expire", "state")
    def _compute_status_days(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.date_expire or rec.state != "active":
                rec.days_remaining = 0
                rec.is_expired = False
            else:
                diff = (rec.date_expire - today).days
                rec.days_remaining = diff
                rec.is_expired = diff <= 0

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.gem.hold") or "HOLD-0001"
        records = super().create(vals_list)
        for rec in records:
            is_loan = rec.hold_type == "loan"
            target_st = "memo" if is_loan else "hold"
            if rec.lot_id and rec.lot_id.gem_state == "available":
                lot_vals = {"gem_state": target_st}
                if is_loan and "gem_is_memo" in rec.lot_id._fields:
                    lot_vals["gem_is_memo"] = True
                rec.lot_id.sudo().write(lot_vals)
            t_lbl = "Préstamo / Memo" if is_loan else "Hold / Apartado"
            client_lbl = rec.partner_id.display_name if rec.partner_id else "Sin cliente especificado"
            msg = _(
                "🔒 <b>%s (%s)</b> registrado<br/>"
                "• <b>Cliente reservado:</b> %s<br/>"
                "• <b>Vendedora:</b> %s<br/>"
                "• <b>Pieza:</b> %s<br/>"
                "• <b>Vence:</b> %s"
            ) % (t_lbl, rec.name, client_lbl, rec.salesperson_id.name, rec.lot_id.name, rec.date_expire or "—")
            rec.message_post(body=msg)
            if rec.lot_id:
                rec.lot_id.sudo().message_post(body=msg)
        return records

    def action_renew(self, extra_days=5):
        for rec in self:
            rec.write({
                "duration_days": (rec.duration_days or 10) + int(extra_days or 5),
                "state": "active",
                "expiry_alarm_sent": False,
            })
            client_lbl = rec.partner_id.display_name if rec.partner_id else "—"
            msg = _("🔄 Hold/Préstamo <b>%s</b> renovado +%d días (Cliente: <b>%s</b> · Nuevo vencimiento: <b>%s</b>).") % (
                rec.name, int(extra_days or 5), client_lbl, rec.date_expire
            )
            rec.message_post(body=msg)
            if rec.lot_id:
                rec.lot_id.sudo().message_post(body=msg)

    def action_release(self):
        for rec in self:
            rec.write({"state": "released"})
            if rec.lot_id and rec.lot_id.gem_state in ("hold", "memo"):
                lot_vals = {"gem_state": "available"}
                if "gem_is_memo" in rec.lot_id._fields:
                    lot_vals["gem_is_memo"] = False
                rec.lot_id.sudo().write(lot_vals)
            client_lbl = rec.partner_id.display_name if rec.partner_id else "—"
            msg = _("🔓 Hold/Préstamo <b>%s</b> liberado (Cliente: %s): pieza <b>%s</b> disponible nuevamente.") % (
                rec.name, client_lbl, rec.lot_id.name
            )
            rec.message_post(body=msg)
            if rec.lot_id:
                rec.lot_id.sudo().message_post(body=msg)

    def action_transfer(self, new_user_id, note=""):
        new_user = self.env["res.users"].browse(int(new_user_id))
        if not new_user.exists():
            raise UserError(_("Selecciona la vendedora destino para traspasar el Hold."))
        now_str = fields.Datetime.to_string(fields.Datetime.now())[:16]
        for rec in self:
            old_name = rec.salesperson_id.name
            client_lbl = rec.partner_id.display_name if rec.partner_id else "—"
            entry = f"[{now_str}] {old_name} → {new_user.name}" + (f" ({note})" if note else "")
            new_log = ((rec.transfer_log + "\n") if rec.transfer_log else "") + entry
            rec.write({"salesperson_id": new_user.id, "transfer_log": new_log})
            msg = _("🤝 Traspaso de Hold/Préstamo <b>%s</b>: <b>%s → %s</b> (Cliente: <b>%s</b>).") % (
                rec.name, old_name, new_user.name, client_lbl
            )
            rec.message_post(body=msg)
            if rec.lot_id:
                rec.lot_id.sudo().message_post(body=msg)

    def action_send_expiry_alarm(self):
        """Notify salesperson (bell + activity + chatter) to confirm with client if Hold/Loan becomes a sale."""
        Notif = self.env["corpdiam.notification"] if "corpdiam.notification" in self.env else None
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        monitor_grp = self.env.ref("corpdiam_logistics.group_gem_holds_monitor", raise_if_not_found=False)
        for rec in self.sudo():
            t_lbl = "Préstamo / Memo" if rec.hold_type == "loan" else "Hold / Apartado"
            client_lbl = rec.partner_id.display_name if rec.partner_id else "Cliente sin especificar"
            title = f"⏰ {t_lbl} Vencido: {rec.lot_id.name}"
            body = (
                f"Venció el tiempo de {t_lbl} ({rec.name}) para el cliente {client_lbl} "
                f"(vencimiento: {rec.date_expire or 'hoy'}). "
                f"Por favor pregunta al cliente si será venta o libera la pieza."
            )
            if Notif is not None:
                Notif.notify_users(
                    rec.salesperson_id,
                    title=title,
                    body=body,
                    category="holds",
                    level="danger",
                    icon="fa-clock-o",
                    action_tag="corpdiam_gem_vault.gem_catalog_action",
                    company=rec.company_id,
                    include_actor=True,
                )
                if monitor_grp:
                    mon_users = monitor_grp.sudo().user_ids.filtered(lambda u: u.active and not u.share and u.id != rec.salesperson_id.id)
                    if mon_users:
                        Notif.notify_users(
                            mon_users,
                            title=f"⏰ Alarma enviada a {rec.salesperson_id.name}: {rec.lot_id.name}",
                            body=f"{t_lbl} ({rec.name}) del cliente {client_lbl} venció ({rec.date_expire}). Se notificó a Ventas.",
                            category="holds",
                            level="warning",
                            icon="fa-bell",
                            res_model="corpdiam.gem.hold",
                            res_id=rec.id,
                            company=rec.company_id,
                        )
            if rec.lot_id and todo_type and rec.salesperson_id:
                rec.lot_id.sudo().activity_schedule(
                    activity_type_id=todo_type.id,
                    user_id=rec.salesperson_id.id,
                    summary=_("⏰ %s vencido — confirmar venta con %s") % (t_lbl, client_lbl),
                    note=body,
                )
            chatter_msg = _(
                "⏰ <b>Alarma de Vencimiento enviada a %s</b><br/>"
                "• <b>%s (%s)</b> · Cliente: <b>%s</b> · Venció: %s<br/>"
                "• Acción requerida: preguntar al cliente si será venta o liberar la pieza."
            ) % (rec.salesperson_id.name, t_lbl, rec.name, client_lbl, rec.date_expire or "hoy")
            rec.message_post(body=chatter_msg)
            if rec.lot_id:
                rec.lot_id.sudo().message_post(body=chatter_msg)
            rec.write({"expiry_alarm_sent": True})
        return True

    @api.model
    def _cron_check_expired_holds(self):
        """Hourly cron: send alarm to Sales when a Hold or Loan reaches/passes its expiration date."""
        today = fields.Date.context_today(self)
        expired_holds = self.sudo().search([
            ("state", "=", "active"),
            ("date_expire", "<=", today),
            ("expiry_alarm_sent", "=", False),
        ])
        if expired_holds:
            expired_holds.action_send_expiry_alarm()

    def _serialize_hold(self):
        self.ensure_one()
        st_labels = {"active": "En Hold", "released": "Liberado", "converted": "Vendido", "expired": "Vencido"}
        return {
            "id": self.id,
            "name": self.name,
            "lot_id": self.lot_id.id,
            "lot_name": self.lot_id.name,
            "cert_number": self.lot_id.gem_cert_number or "",
            "salesperson_id": self.salesperson_id.id,
            "salesperson_name": self.salesperson_id.name,
            "partner_name": self.partner_id.display_name if self.partner_id else "—",
            "date_start": self.date_start.isoformat() if self.date_start else "",
            "date_expire": self.date_expire.isoformat() if self.date_expire else "",
            "days_remaining": self.days_remaining,
            "is_expired": bool(self.is_expired),
            "state": self.state,
            "state_label": st_labels.get(self.state, self.state),
            "transfer_log": self.transfer_log or "",
        }

    @api.model
    def action_holds_data(self, state_filter="active"):
        recs = self.search([("company_id", "in", self.env.companies.ids)], order="id desc", limit=120)
        filtered = recs if state_filter == "all" else recs.filtered(lambda r: r.state == state_filter)
        return [r._serialize_hold() for r in filtered[:80]]

    @api.model
    def action_create_hold(self, payload):
        payload = payload or {}
        lot_id = int(payload.get("lot_id") or 0)
        if not lot_id:
            raise UserError(_("Selecciona la pieza para crear el Hold."))
        rec = self.create({
            "lot_id": lot_id,
            "salesperson_id": int(payload.get("salesperson_id") or self.env.user.id),
            "partner_id": int(payload["partner_id"]) if payload.get("partner_id") else False,
            "duration_days": int(payload.get("duration_days") or 10),
            "notes": (payload.get("notes") or "").strip() or False,
        })
        return rec._serialize_hold()

    @api.model
    def action_hold_transition(self, hold_id, action_name, target_user_id=False):
        rec = self.browse(int(hold_id))
        if not rec.exists():
            raise UserError(_("Hold no encontrado."))
        if action_name == "renew":
            rec.action_renew(10)
        elif action_name == "release":
            rec.action_release()
        elif action_name == "transfer":
            rec.action_transfer(target_user_id)
        return rec._serialize_hold()


class CorpdiamGemWarranty(models.Model):
    _name = "corpdiam.gem.warranty"
    _description = "Garantía de Pieza con Proveedor"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Garantía", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    lot_id = fields.Many2one("stock.lot", string="Pieza (Folio / Cert.)", required=True, tracking=True)
    partner_id = fields.Many2one("res.partner", string="Proveedor", required=True, tracking=True)
    purchase_order_id = fields.Many2one("purchase.order", string="Orden de Compra Origen")
    reason = fields.Text(string="Motivo de Garantía", required=True)
    is_charged_by_vendor = fields.Boolean(string="¿Proveedor Cobra Reparación?", default=False, tracking=True)
    charge_amount_mxn = fields.Float(string="Costo Cobrado (MXN)", digits="Product Price")
    state = fields.Selection([
        ("open", "Abierta"),
        ("with_vendor", "Con Proveedor"),
        ("resolved", "Resuelta"),
    ], string="Estado", default="open", required=True, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.gem.warranty") or "GAR-0001"
        return super().create(vals_list)

    def action_resolve(self):
        self.write({"state": "resolved"})


class CorpdiamInternalHandover(models.Model):
    _name = "corpdiam.internal.handover"
    _description = "Entrega Interna (Vale Didiamant/Bornmiine, Brenda LPE, Seguridad)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Folio Entrega Interna", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    shipment_id = fields.Many2one("corpdiam.gem.shipment", string="Guía Origen", index=True)
    destination = fields.Selection([
        ("vale_didi", "Vale — Didiamant"),
        ("vale_born", "Vale — Bornmiine"),
        ("brenda_lpe", "Caja Listo para Entrega a Cliente (Corpdiam)"),
        ("seguridad_vault", "Seguridad — Resguardo Diamantes"),
        ("cert_archive", "Archivo de Certificados"),
    ], string="Destino Interno", required=True, default="vale_didi", tracking=True)
    lot_ids = fields.Many2many("stock.lot", "corpdiam_handover_lot_rel", "handover_id", "lot_id", string="Piezas")
    receiver_user_id = fields.Many2one("res.users", string="Recibió", tracking=True)
    date_confirmed = fields.Datetime(string="Fecha Confirmación Recibido", readonly=True)
    state = fields.Selection([("pending", "Pendiente de Recoger"), ("confirmed", "Recibido Confirmado")], default="pending", required=True, tracking=True)
    notes = fields.Text(string="Notas")

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.internal.handover") or "ENT-0001"
        return super().create(vals_list)

    def action_confirm_received(self):
        now = fields.Datetime.now()
        for rec in self:
            rec.write({"state": "confirmed", "receiver_user_id": self.env.user.id, "date_confirmed": now})
            rec.message_post(body=_("✅ Entrega interna <b>%s</b> confirmada por <b>%s</b> (%d piezas).") % (rec.name, self.env.user.name, len(rec.lot_ids)))

    @api.model
    def action_handovers_data(self, state_filter="pending"):
        recs = self.search([("company_id", "in", self.env.companies.ids)], order="id desc", limit=100)
        filtered = recs if state_filter == "all" else recs.filtered(lambda r: r.state == state_filter)
        dest_labels = dict(self._fields["destination"].selection)
        return [
            {
                "id": r.id,
                "name": r.name,
                "shipment_name": r.shipment_id.name if r.shipment_id else "—",
                "destination": r.destination,
                "destination_label": dest_labels.get(r.destination, r.destination),
                "lot_names": [l.name for l in r.lot_ids],
                "lot_count": len(r.lot_ids),
                "receiver_name": r.receiver_user_id.name if r.receiver_user_id else "",
                "date_confirmed": fields.Datetime.to_string(r.date_confirmed)[:16] if r.date_confirmed else "",
                "state": r.state,
            }
            for r in filtered[:60]
        ]

    @api.model
    def action_confirm_handover_rpc(self, rec_id):
        rec = self.browse(int(rec_id))
        if not rec.exists():
            raise UserError(_("Entrega interna no encontrada."))
        rec.action_confirm_received()
        return {"id": rec.id, "state": rec.state}


class CorpdiamDeliveryRequest(models.Model):
    _name = "corpdiam.delivery.request"
    _description = "Solicitud de Salida / Agenda de Citas (Ventas → Logística / Brenda / Seguridad)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "appointment_datetime asc, id desc"

    name = fields.Char(string="Folio Salida", required=True, copy=False, readonly=True, default="Nuevo")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    request_type = fields.Selection([
        ("client_appointment", "Cita con Cliente en Oficina"),
        ("dhl_shipping", "Envío por Paquetería (DHL / FedEx)"),
    ], string="Tipo de Salida", required=True, default="client_appointment", tracking=True)
    appointment_datetime = fields.Datetime(string="Fecha y Hora Cita / Despacho", tracking=True)
    sale_order_id = fields.Many2one("sale.order", string="Orden de Venta", index=True, tracking=True)
    partner_id = fields.Many2one("res.partner", string="Cliente", required=True, tracking=True)
    salesperson_id = fields.Many2one("res.users", string="Vendedora", required=True, default=lambda self: self.env.user, tracking=True)
    lot_ids = fields.Many2many("stock.lot", "corpdiam_delivery_req_lot_rel", "req_id", "lot_id", string="Piezas a Preparar")
    dhl_tracking = fields.Char(string="Guía DHL / Paquetería", tracking=True)
    dhl_cost_mxn = fields.Float(string="Costo Guía Salida (MXN)", digits="Product Price", tracking=True)
    insured_value_mxn = fields.Float(string="Monto Asegurado (MXN)", digits="Product Price")
    cost_prorated = fields.Boolean(string="Costo Prorrateado a Piezas", default=False, readonly=True)
    finance_authorized = fields.Boolean(string="Pago Validado / Autorizado Finanzas", default=False, tracking=True)
    state = fields.Selection([
        ("requested", "Solicitada"),
        ("ready", "Lista para Entrega"),
        ("dispatched", "Despachada"),
        ("delivered", "Entregada"),
        ("cancel", "Cancelada"),
    ], string="Estado", required=True, default="requested", index=True, tracking=True)
    notes = fields.Text(string="Notas")

    @api.model_create_multi
    def create(self, vals_list):
        Seq = self.env["ir.sequence"].sudo()
        for vals in vals_list:
            if not vals.get("name") or vals.get("name") == "Nuevo":
                vals["name"] = Seq.next_by_code("corpdiam.delivery.request") or "SAL-0001"
        return super().create(vals_list)

    def action_prorate_dhl_cost(self):
        """Prorate outbound DHL shipping cost across pieces so margin & commissions are accurate (2.9-05)."""
        for rec in self:
            if rec.cost_prorated or not rec.dhl_cost_mxn or not rec.lot_ids:
                continue
            per_piece = round(rec.dhl_cost_mxn / len(rec.lot_ids), 2)
            for lot in rec.lot_ids:
                lot.sudo().write({"gem_indirect_cost_mxn": (lot.gem_indirect_cost_mxn or 0.0) + per_piece})
            rec.write({"cost_prorated": True})
            rec.message_post(body=_("🧮 Costo guía de salida ($%.2f MXN) prorrateado: <b>+$%.2f MXN</b> por pieza.") % (rec.dhl_cost_mxn, per_piece))

    def action_mark_ready(self):
        self.write({"state": "ready"})

    def action_dispatch(self):
        for rec in self:
            if not rec.finance_authorized:
                raise UserError(_("Finanzas debe validar el pago o autorizar la salida antes de despachar %s.") % rec.name)
            if rec.dhl_cost_mxn and not rec.cost_prorated:
                rec.action_prorate_dhl_cost()
            rec.write({"state": "dispatched"})

    def action_deliver(self):
        self.write({"state": "delivered"})

    @api.model
    def action_delivery_requests_data(self, state_filter="open"):
        recs = self.search([("company_id", "in", self.env.companies.ids)], order="appointment_datetime asc, id desc", limit=100)
        filtered = recs.filtered(lambda r: r.state not in ("delivered", "cancel")) if state_filter == "open" else recs
        type_labels = dict(self._fields["request_type"].selection)
        st_labels = dict(self._fields["state"].selection)
        return [
            {
                "id": r.id,
                "name": r.name,
                "request_type": r.request_type,
                "request_type_label": type_labels.get(r.request_type, r.request_type),
                "appointment_datetime": fields.Datetime.to_string(r.appointment_datetime)[:16] if r.appointment_datetime else "",
                "sale_order_name": r.sale_order_id.name if r.sale_order_id else "",
                "partner_name": r.partner_id.display_name,
                "salesperson_name": r.salesperson_id.name,
                "lot_names": [l.name for l in r.lot_ids],
                "dhl_tracking": r.dhl_tracking or "",
                "dhl_cost_mxn": round(r.dhl_cost_mxn or 0.0, 2),
                "cost_prorated": bool(r.cost_prorated),
                "finance_authorized": bool(r.finance_authorized),
                "state": r.state,
                "state_label": st_labels.get(r.state, r.state),
            }
            for r in filtered[:60]
        ]

    @api.model
    def action_create_delivery_request(self, payload):
        payload = payload or {}
        partner_id = int(payload.get("partner_id") or 0)
        if not partner_id:
            raise UserError(_("Selecciona el cliente para la solicitud de salida / cita."))
        vals = {
            "request_type": payload.get("request_type") or "client_appointment",
            "appointment_datetime": payload.get("appointment_datetime") or False,
            "sale_order_id": int(payload["sale_order_id"]) if payload.get("sale_order_id") else False,
            "partner_id": partner_id,
            "salesperson_id": int(payload.get("salesperson_id") or self.env.user.id),
            "dhl_tracking": (payload.get("dhl_tracking") or "").strip() or False,
            "dhl_cost_mxn": float(payload.get("dhl_cost_mxn") or 0.0),
            "insured_value_mxn": float(payload.get("insured_value_mxn") or 0.0),
            "finance_authorized": bool(payload.get("finance_authorized", False)),
            "notes": (payload.get("notes") or "").strip() or False,
        }
        if payload.get("lot_ids"):
            vals["lot_ids"] = [(6, 0, [int(x) for x in payload["lot_ids"] if x])]
        rec = self.create(vals)
        return {"id": rec.id, "name": rec.name}

    @api.model
    def action_delivery_request_transition(self, rec_id, action_name):
        rec = self.browse(int(rec_id))
        if not rec.exists():
            raise UserError(_("Solicitud no encontrada."))
        if action_name == "authorize":
            rec.write({"finance_authorized": True})
        elif action_name == "ready":
            rec.action_mark_ready()
        elif action_name == "dispatch":
            rec.action_dispatch()
        elif action_name == "deliver":
            rec.action_deliver()
        return {"id": rec.id, "state": rec.state}


class StockLotHoldInfo(models.Model):
    _inherit = "stock.lot"

    gem_active_hold_partner_id = fields.Many2one(
        "res.partner",
        string="Cliente en Hold/Préstamo",
        compute="_compute_active_hold_info",
    )
    gem_active_hold_user_id = fields.Many2one(
        "res.users",
        string="Vendedora Hold",
        compute="_compute_active_hold_info",
    )
    gem_active_hold_expire = fields.Date(
        string="Vence Hold",
        compute="_compute_active_hold_info",
    )

    def _compute_active_hold_info(self):
        Hold = self.env["corpdiam.gem.hold"].sudo()
        active_holds = Hold.search([("lot_id", "in", self.ids), ("state", "=", "active")], order="id desc")
        by_lot = {}
        for h in active_holds:
            by_lot.setdefault(h.lot_id.id, h)
        for lot in self:
            h = by_lot.get(lot.id)
            lot.gem_active_hold_partner_id = h.partner_id.id if h and h.partner_id else False
            lot.gem_active_hold_user_id = h.salesperson_id.id if h and h.salesperson_id else False
            lot.gem_active_hold_expire = h.date_expire if h else False
