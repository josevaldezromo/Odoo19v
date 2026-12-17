from markupsafe import Markup, escape
from odoo import _, api, fields, models
from odoo.exceptions import AccessError


GATE_LABELS = {
    "purchase": "Compra (70%)",
    "delivery_stock": "Entrega Stock",
    "delivery_purchased": "Entrega Comprados",
    "delivery_exception": "Entrega Excepción",
    "po_reapproval": "Re-aprobación OC",
    "payment_proof": "Validación de Pago / Factura",
}


class ApprovalRequest(models.Model):
    _inherit = "approval.request"

    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )

    def _compute_finance_gates_enabled(self):
        for req in self:
            req.finance_gates_enabled = bool(req.company_id.sudo().finance_gates_enabled)
    finance_sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta Relacionada",
        copy=False,
        index=True,
    )
    finance_purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra Relacionada",
        copy=False,
        index=True,
    )
    finance_picking_id = fields.Many2one(
        "stock.picking",
        string="Entrega Relacionada (Puntual)",
        copy=False,
        index=True,
        help="Si se especifica, aprobar esta solicitud libera únicamente esta entrega parcial sin abrir el resto de la orden.",
    )
    finance_gate_type = fields.Selection(
        [
            ("purchase", "Autorización de Compra"),
            ("delivery_stock", "Autorización de Entrega (Stock)"),
            ("delivery_purchased", "Autorización de Entrega (Comprados)"),
            ("delivery_exception", "Autorización de Entrega sin Pago Completo"),
            ("po_reapproval", "Re-aprobación de Compra"),
            ("payment_proof", "Validación de Pago / Factura Borrador"),
        ],
        string="Tipo de Compuerta Financiera",
        copy=False,
    )
    finance_gate_key = fields.Char(
        string="Clave de Compuerta",
        copy=False,
        index=True,
    )
    finance_draft_invoice_id = fields.Many2one(
        "account.move",
        string="Factura Borrador a Confirmar",
        copy=False,
        index=True,
    )
    finance_payment_journal_id = fields.Many2one(
        "account.journal",
        string="Cuenta Bancaria Reportada",
        copy=False,
    )
    finance_payment_amount = fields.Float(
        string="Monto del Comprobante",
        copy=False,
    )
    finance_last_resolved_status = fields.Char(
        string="Último estado resuelto en compuertas",
        copy=False,
    )

    def action_approve(self, approver=None):
        res = super().action_approve(approver=approver)
        self._process_finance_gate_transitions()
        return res

    def action_refuse(self, approver=None):
        res = super().action_refuse(approver=approver)
        self._process_finance_gate_transitions()
        return res

    def _action_force_approval(self):
        res = super()._action_force_approval()
        self._process_finance_gate_transitions()
        return res

    def action_withdraw(self, approver=None):
        res = super().action_withdraw(approver=approver)
        self._process_finance_gate_transitions()
        return res

    def action_draft(self):
        res = super().action_draft()
        self._process_finance_gate_transitions()
        return res

    def write(self, vals):
        res = super().write(vals)
        if "request_status" in vals and not self.env.context.get("skip_finance_gate_resolution"):
            self._process_finance_gate_transitions()
        return res

    def _process_finance_gate_transitions(self):
        """Dispatch approval/refusal actions once per status transition without duplicates."""
        approver_name = self.env.user.name
        for req in self:
            if not req.company_id.sudo().finance_gates_enabled:
                continue
            status = req.request_status
            if status in ("new", "pending", "cancel"):
                if req.finance_last_resolved_status:
                    req.sudo().with_context(skip_finance_gate_resolution=True).write({
                        "finance_last_resolved_status": False,
                    })
                continue
            if status == req.finance_last_resolved_status:
                continue

            req.sudo().with_context(skip_finance_gate_resolution=True).write({
                "finance_last_resolved_status": status,
            })
            if status == "approved":
                req.sudo()._handle_finance_gate_approved(approver_name=approver_name)
            elif status == "refused":
                req.sudo()._handle_finance_gate_refused(approver_name=approver_name)
            if "corpdiam.notification" in self.env:
                Notif = self.env["corpdiam.notification"]
                so = req.finance_sale_order_id
                po = req.finance_purchase_order_id
                targets = req.request_owner_id | (so.user_id if so else self.env["res.users"])
                res_m = "sale.order" if so else ("purchase.order" if po else "approval.request")
                res_i = so.id if so else (po.id if po else req.id)
                if status == "approved":
                    Notif.notify_users(
                        targets,
                        title=f"Aprobado por Finanzas: {req.name}",
                        body=f"{approver_name} aprobó la solicitud" + (f" de la orden {so.name}." if so else "."),
                        category="finance",
                        level="success",
                        icon="fa-check-circle",
                        res_model=res_m,
                        res_id=res_i,
                        company=req.company_id,
                    )
                    if so and getattr(so, "finance_purchase_authorized", False) and req.finance_gate_type == "payment_proof":
                        c_users = Notif._get_role_users("purchases", company=req.company_id)
                        Notif.notify_users(
                            c_users,
                            title=f"Compra Liberada (Pago Aprobado): {so.name}",
                            body=f"{approver_name} validó pago en {so.name} ({so.partner_id.name}). Ya puedes comprar piezas.",
                            category="purchases",
                            level="success",
                            icon="fa-shopping-cart",
                            res_model="sale.order",
                            res_id=so.id,
                            company=req.company_id,
                        )
                    if so and getattr(so, "finance_delivery_authorized", False) and req.finance_gate_type == "payment_proof":
                        l_users = Notif._get_role_users("logistics", company=req.company_id)
                        Notif.notify_users(
                            l_users,
                            title=f"Entrega Liberada (100% Pagado): {so.name}",
                            body=f"{so.name} ({so.partner_id.name}) fue liquidada al 100% y aprobada por {approver_name}.",
                            category="logistics",
                            level="success",
                            icon="fa-truck",
                            res_model="sale.order",
                            res_id=so.id,
                            company=req.company_id,
                        )
                elif status == "refused":
                    Notif.notify_users(
                        targets,
                        title=f"Rechazado por Finanzas: {req.name}",
                        body=f"{approver_name} rechazó la solicitud" + (f" de la orden {so.name}. Revisa el comprobante." if so else "."),
                        category="finance",
                        level="danger",
                        icon="fa-times-circle",
                        res_model=res_m,
                        res_id=res_i,
                        company=req.company_id,
                    )
            req.sudo()._broadcast_finance_gates_update()

    def _get_finance_target_approvers(self):
        """Return internal active approver users for this request and its company."""
        self.ensure_one()
        company_su = self.company_id.sudo()
        users = self.sudo().approver_ids.mapped("user_id") | company_su._get_finance_gate_users("approver")
        return users.filtered(lambda u: u.active and not u.share and u.partner_id)

    @api.model
    def _broadcast_company_finance_update(self, company):
        """Notify all Finance approvers of a company to refresh Systray counters."""
        company_su = company.sudo()
        if not company_su.finance_gates_enabled:
            return
        users = company_su._get_finance_gate_users("approver").filtered(lambda u: u.active and not u.share)
        for user in users:
            user._bus_send("corpdiam_finance_gates/updated", {"company_id": company_su.id})

    def _broadcast_finance_gates_update(self):
        """Notify all relevant Finance approvers via bus.bus so Systray counters refresh immediately."""
        for req in self.sudo():
            if not req.company_id.sudo().finance_gates_enabled:
                continue
            users = req._get_finance_target_approvers()
            payload = {
                "request_id": req.id,
                "status": req.request_status,
                "gate_type": req.finance_gate_type or "",
            }
            for user in users:
                user._bus_send("corpdiam_finance_gates/updated", payload)

    def _notify_finance_approvers_realtime(self, title=None, message=None, notif_type="warning"):
        """Send instant screen toast (bus.bus) + Discuss inbox alert with 1-click approve/refuse buttons."""
        for req in self.sudo():
            company_su = req.company_id.sudo()
            if not company_su.finance_gates_enabled:
                continue
            req._broadcast_finance_gates_update()
            if not company_su.finance_realtime_notifications_enabled:
                continue

            approvers = req._get_finance_target_approvers().filtered(
                lambda u: u.sudo().finance_gates_realtime_alerts
            )
            if not approvers:
                continue

            gate_label = GATE_LABELS.get(req.finance_gate_type, _("Compuerta Financiera"))
            doc_ref = (
                f"{req.finance_picking_id.name} ({req.finance_sale_order_id.name})"
                if req.finance_picking_id and req.finance_sale_order_id
                else (
                    req.finance_sale_order_id.name
                    if req.finance_sale_order_id
                    else (req.finance_purchase_order_id.name if req.finance_purchase_order_id else req.name)
                )
            )
            notif_title = title or _("Compuerta pendiente (%s): %s") % (gate_label, doc_ref)
            notif_msg = message or _("Tienes una solicitud financiera pendiente de aprobar: %s.") % req.name

            approve_url = f"/corpdiam_finance_gates/request/{req.id}/approve"
            refuse_url = f"/corpdiam_finance_gates/request/{req.id}/refuse"
            view_url = (
                f"/odoo/stock.picking/{req.finance_picking_id.id}"
                if req.finance_picking_id
                else (
                    f"/odoo/sales/{req.finance_sale_order_id.id}"
                    if req.finance_sale_order_id
                    else (
                        f"/odoo/purchase/{req.finance_purchase_order_id.id}"
                        if req.finance_purchase_order_id
                        else f"/odoo/approvals/{req.id}"
                    )
                )
            )
            inbox_body = Markup(
                "<p><strong>%s</strong></p>"
                "<p>%s</p>"
                "<p class='mt-2'>"
                "<a href='%s' class='btn btn-sm btn-success me-2' style='color:#fff;text-decoration:none;'>Aprobar</a>"
                "<a href='%s' class='btn btn-sm btn-danger me-2' style='color:#fff;text-decoration:none;'>Rechazar</a>"
                "<a href='%s' class='btn btn-sm btn-secondary' style='color:#fff;text-decoration:none;'>Abrir documento</a>"
                "</p>"
            ) % (
                escape(notif_title),
                escape(notif_msg),
                approve_url,
                refuse_url,
                view_url,
            )

            target_record = req.finance_sale_order_id or req.finance_purchase_order_id or req
            author_partner = self.env.user.partner_id or self.env.ref("base.partner_root")
            msg = self.env["mail.message"].sudo().create({
                "subject": notif_title,
                "body": inbox_body,
                "model": target_record._name,
                "res_id": target_record.id,
                "message_type": "user_notification",
                "subtype_id": self.env.ref("mail.mt_note").id,
                "author_id": author_partner.id,
                "partner_ids": [(6, 0, approvers.mapped("partner_id").ids)],
            })
            self.env["mail.notification"].sudo().create([
                {
                    "mail_message_id": msg.id,
                    "res_partner_id": u.partner_id.id,
                    "notification_type": "inbox",
                    "notification_status": "sent",
                    "is_read": False,
                }
                for u in approvers
            ])
            for user in approvers:
                user._bus_send(
                    "simple_notification",
                    {
                        "title": notif_title,
                        "message": notif_msg,
                        "type": notif_type,
                        "sticky": True,
                    },
                )

    def _check_finance_approver_access(self):
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden ejecutar esta acción."))

    def action_finance_quick_approve(self):
        """Approve pending finance gate request in 1 click from any view, Systray, or Discuss."""
        self._check_finance_approver_access()
        approver_name = self.env.user.name
        for req in self:
            if req.request_status == "approved":
                continue
            if req.request_status == "new":
                req.sudo().action_confirm()
            own_approver = req.sudo().approver_ids.filtered(
                lambda a: a.user_id == self.env.user and a.status in ("pending", "new")
            )
            if own_approver and req.approval_minimum <= 1:
                req.action_approve(own_approver)
            else:
                req.sudo().approver_ids.write({"status": "approved"})
                req.sudo()._cancel_activities()
                req.sudo().message_post(
                    body=_("Aprobación rápida confirmada por %s.") % approver_name
                )
            req._process_finance_gate_transitions()
        return True

    def action_finance_quick_refuse(self):
        """Refuse pending finance gate request in 1 click from any view, Systray, or Discuss."""
        self._check_finance_approver_access()
        approver_name = self.env.user.name
        for req in self:
            if req.request_status == "refused":
                continue
            own_approver = req.sudo().approver_ids.filtered(
                lambda a: a.user_id == self.env.user and a.status in ("pending", "new")
            )
            if own_approver:
                req.action_refuse(own_approver)
            else:
                req.sudo().approver_ids.write({"status": "refused"})
                req.sudo()._cancel_activities()
                req.sudo().message_post(
                    body=_("Solicitud rechazada en 1 clic por %s.") % approver_name
                )
            req._process_finance_gate_transitions()
        return True

    @api.model
    def get_finance_gates_systray_data(self):
        """Return live pending finance gate approvals for the top-bar Systray widget."""
        if not self.env.user.has_group("corpdiam_finance_gates.group_finance_gates_approver"):
            return {"visible": False, "count": 0, "items": [], "blocked_count": 0, "blocked_items": []}

        active_companies = self.env.companies.sudo().filtered(
            lambda c: c.finance_gates_enabled and c.finance_realtime_notifications_enabled
        )
        if not active_companies:
            return {"visible": False, "count": 0, "items": [], "blocked_count": 0, "blocked_items": []}

        domain = [
            ("company_id", "in", active_companies.ids),
            ("request_status", "in", ("new", "pending")),
            "|",
            ("finance_sale_order_id", "!=", False),
            ("finance_purchase_order_id", "!=", False),
        ]
        pending_reqs = self.sudo().search(domain, order="create_date desc, id desc", limit=25)
        items = []
        pending_picking_ids = set()
        pending_full_delivery_so_ids = set()
        pending_purchase_so_ids = set()

        for req in pending_reqs:
            so = req.finance_sale_order_id
            po = req.finance_purchase_order_id
            pk = req.finance_picking_id
            gate_label = GATE_LABELS.get(req.finance_gate_type, req.category_id.name or _("Aprobación"))
            if pk and so:
                pending_picking_ids.add(pk.id)
                _paid, _total, pct, remaining = so._get_finance_payment_summary()
                doc_model = "stock.picking"
                doc_id = pk.id
                doc_name = f"{pk.name} ({so.name})"
                partner_name = so.partner_id.display_name or "-"
                summary_line = _("Entrega puntual · Pagado %.1f%% · Resta $%s %s") % (
                    pct,
                    f"{remaining:,.2f}",
                    so.currency_id.name,
                )
            elif so:
                if req.finance_gate_type == "purchase":
                    pending_purchase_so_ids.add(so.id)
                elif req.finance_gate_type in ("delivery_stock", "delivery_purchased", "delivery_exception"):
                    pending_full_delivery_so_ids.add(so.id)
                _paid, _total, pct, remaining = so._get_finance_payment_summary()
                doc_model = "sale.order"
                doc_id = so.id
                doc_name = so.name
                partner_name = so.partner_id.display_name or "-"
                summary_line = _("Pagado %.1f%% · Resta $%s %s") % (
                    pct,
                    f"{remaining:,.2f}",
                    so.currency_id.name,
                )
            elif po:
                doc_model = "purchase.order"
                doc_id = po.id
                doc_name = po.name
                partner_name = po.partner_id.display_name or "-"
                summary_line = _("Aprobado $%s → Actual $%s %s") % (
                    f"{(po.finance_approved_total or 0.0):,.2f}",
                    f"{po.amount_total:,.2f}",
                    po.currency_id.name,
                )
            else:
                doc_model = "approval.request"
                doc_id = req.id
                doc_name = req.name
                partner_name = req.request_owner_id.name or "-"
                summary_line = req.category_id.name or ""

            import re as _re
            raw_reason = _re.sub(r"<[^>]+>", " ", (req.reason or ""))
            clean_reason = _re.sub(r"\s+", " ", raw_reason).strip()
            att = self.env["ir.attachment"].sudo().search(
                [("res_model", "=", "approval.request"), ("res_id", "=", req.id)],
                order="id desc",
                limit=1,
            )
            if not att and so:
                att = self.env["ir.attachment"].sudo().search(
                    [("res_model", "=", "sale.order"), ("res_id", "=", so.id), ("mimetype", "ilike", "image")],
                    order="id desc",
                    limit=1,
                )
            proof_url = f"/web/content/{att.id}" if att else ""
            proof_name = att.name if att else ""
            pay_amt = round(getattr(req, "finance_payment_amount", 0.0) or 0.0, 2)
            j_rec = getattr(req, "finance_payment_journal_id", False)
            journal_name = (getattr(j_rec, "gem_catalog_label", "") or j_rec.name) if j_rec else ""

            items.append({
                "id": req.id,
                "name": req.name,
                "gate_type": req.finance_gate_type or "other",
                "gate_label": gate_label,
                "doc_model": doc_model,
                "doc_id": doc_id,
                "doc_name": doc_name,
                "partner_name": partner_name,
                "summary_line": summary_line,
                "company_name": req.company_id.name,
                "requester_name": req.request_owner_id.name or "",
                "reason": clean_reason,
                "proof_url": proof_url,
                "proof_name": proof_name,
                "payment_amount": pay_amt,
                "journal_name": journal_name,
                "create_date": req.create_date.strftime("%d/%m %H:%M") if req.create_date else "",
            })

        # Discover blocked documents without a pending formal approval request ("Documentos Frenados").
        blocked_items = []
        blocked_pickings = self.env["stock.picking"].sudo().search(
            [
                ("company_id", "in", active_companies.ids),
                ("picking_type_code", "=", "outgoing"),
                ("state", "in", ("waiting", "confirmed", "assigned")),
                ("sale_id", "!=", False),
                ("finance_delivery_authorized", "=", False),
            ],
            order="scheduled_date asc, id desc",
            limit=30,
        )
        for pk in blocked_pickings:
            so = pk.sale_id.sudo()
            if so.finance_delivery_authorized or so._is_partner_finance_exempt():
                continue
            if pk.id in pending_picking_ids or so.id in pending_full_delivery_so_ids:
                continue
            _paid, _total, pct, remaining = so._get_finance_payment_summary()
            blocked_items.append({
                "key": f"stock.picking:{pk.id}",
                "doc_model": "stock.picking",
                "doc_id": pk.id,
                "doc_name": f"{pk.name} ({so.name})",
                "kind": "delivery",
                "kind_label": _("Entrega frenada"),
                "partner_name": so.partner_id.display_name or "-",
                "company_name": pk.company_id.name,
                "summary_line": _("Pagado %.1f%% · Resta $%s %s") % (
                    pct,
                    f"{remaining:,.2f}",
                    so.currency_id.name,
                ),
            })

        blocked_pos = self.env["purchase.order"].sudo().search(
            [
                ("company_id", "in", active_companies.ids),
                ("state", "in", ("draft", "sent", "to approve")),
            ],
            order="id desc",
            limit=25,
        )
        for po in blocked_pos:
            missing_sos = po._get_missing_finance_authorizations()
            if not missing_sos:
                continue
            if any(so.id in pending_purchase_so_ids for so in missing_sos):
                continue
            first_so = missing_sos[:1]
            _paid, _total, pct, remaining = first_so._get_finance_payment_summary()
            blocked_items.append({
                "key": f"purchase.order:{po.id}",
                "doc_model": "purchase.order",
                "doc_id": po.id,
                "doc_name": f"{po.name} ({', '.join(missing_sos.mapped('name'))})",
                "kind": "purchase",
                "kind_label": _("Compra frenada"),
                "partner_name": po.partner_id.display_name or "-",
                "company_name": po.company_id.name,
                "summary_line": _("Venta %s · Pagado %.1f%% · Resta $%s %s") % (
                    first_so.name,
                    pct,
                    f"{remaining:,.2f}",
                    first_so.currency_id.name,
                ),
            })

        return {
            "visible": True,
            "count": len(items),
            "items": items,
            "blocked_count": len(blocked_items),
            "blocked_items": blocked_items[:20],
        }

    @api.model
    def action_systray_release_blocked(self, model_name, res_id):
        """Release a blocked delivery (single picking) or purchase order in 1 click from the Systray."""
        self._check_finance_approver_access()
        if model_name == "stock.picking":
            pk = self.env["stock.picking"].browse(res_id)
            if pk.exists():
                pk.action_finance_quick_approve_single_picking()
                return True
        elif model_name == "purchase.order":
            po = self.env["purchase.order"].browse(res_id)
            if po.exists():
                po.action_finance_quick_approve_purchase()
                return True
        return False

    def _resolve_sale_gate_kind(self):
        """Determine whether a request authorizes sale purchase or sale delivery."""
        self.ensure_one()
        if self.finance_gate_type == "purchase":
            return "purchase"
        if self.finance_gate_type in ("delivery_stock", "delivery_purchased", "delivery_exception"):
            return "delivery"
        company = self.company_id
        cat = self.category_id
        if cat == company._get_finance_approval_category("purchase", create_if_missing=False):
            return "purchase"
        if cat in (
            company._get_finance_approval_category("delivery", create_if_missing=False),
            company._get_finance_approval_category("delivery_unpaid", create_if_missing=False),
        ):
            return "delivery"
        return False

    def _handle_finance_gate_approved(self, approver_name=""):
        """Handle A.15 (authorize SO purchase/delivery & release POs/pickings) and A.21 (PO re-approval)."""
        self.ensure_one()
        if self.finance_gate_type == "payment_proof":
            inv = self.finance_draft_invoice_id.sudo()
            so = self.finance_sale_order_id.sudo()
            journal = self.finance_payment_journal_id.sudo()
            jname = journal.display_name if journal else "Banco"
            if inv and inv.state == "draft":
                inv.action_post()
                inv.flush_recordset()
                inv.invalidate_recordset(["amount_residual", "payment_state", "state"])

            def _eff_residual(move):
                reconciled = max(0.0, (move.amount_total or 0.0) - (move.amount_residual or 0.0))
                matched = sum(move.matched_payment_ids.filtered(lambda p: p.state in ("in_process", "paid")).mapped("amount"))
                return round(max(0.0, (move.amount_total or 0.0) - max(reconciled, matched)), 2)

            paid_applied = 0.0
            eff_before = _eff_residual(inv) if (inv and inv.state == "posted") else 0.0
            if inv and inv.state == "posted" and eff_before > 0.01 and journal:
                pay_amt = min(float(self.finance_payment_amount or eff_before), eff_before)
                if pay_amt > 0.01:
                    reg = self.env["account.payment.register"].with_company(inv.company_id).sudo().with_context(
                        active_model="account.move",
                        active_ids=inv.ids,
                    ).create({
                        "journal_id": journal.id,
                        "amount": pay_amt,
                        "payment_date": fields.Date.context_today(self),
                        "communication": f"{so.name if so else inv.name} ({jname})",
                    })
                    payments = reg._create_payments()
                    if payments:
                        # Copy uploaded proof attachments from the approval request onto the payment record
                        atts = self.env["ir.attachment"].sudo().search([
                            ("res_model", "=", "approval.request"),
                            ("res_id", "=", self.id),
                        ])
                        for att in atts:
                            att.copy({"res_model": "account.payment", "res_id": payments[0].id})
                        # Validate payment in Odoo 19 so payment -> 'paid' (Pagado) and invoice -> 'paid' ($0 por pagar)
                        for pay in payments:
                            if pay.state == "in_process" and hasattr(pay, "action_validate"):
                                pay.sudo().action_validate()
                        # Auto-close redundant 'Anexar/Verificar comprobante' activities since proof is already attached & approved by Finance
                        acts = self.env["mail.activity"].sudo().search([
                            ("res_model", "=", "account.payment"),
                            ("res_id", "in", payments.ids),
                        ])
                        if acts:
                            acts.action_feedback(feedback=_("Comprobante ya adjuntado y validado por Finanzas (%s).") % (approver_name or self.env.user.name))
                    inv.flush_recordset()
                    inv.invalidate_recordset(["amount_residual", "payment_state", "matched_payment_ids"])
                    paid_applied = pay_amt

            residual_now = _eff_residual(inv) if inv else 0.0
            if inv:
                inv.message_post(
                    body=_(
                        "✅ Comprobante validado por <b>%s</b> (Cuenta: %s). "
                        "Factura confirmada, pago aplicado por <b>$%.2f</b> y conciliado automáticamente. Saldo restante: <b>$%.2f</b>."
                    )
                    % (approver_name or self.env.user.name, jname, paid_applied, residual_now)
                )
            if so:
                # Auto-unlock Finance Purchase (>=70%) and Delivery (100%) gates upon Brenda's payment approval!
                total_amt = (inv.amount_total if inv else so.amount_total) or 0.0
                paid_pct = ((total_amt - residual_now) / total_amt * 100.0) if total_amt > 0 else 0.0
                so_upd = {}
                if paid_pct >= 69.9 and not so.finance_purchase_authorized:
                    so_upd["finance_purchase_authorized"] = True
                if residual_now <= 0.01 and not so.finance_delivery_authorized:
                    so_upd["finance_delivery_authorized"] = True
                if so_upd:
                    so.write(so_upd)
                so.message_post(
                    body=_(
                        "✅ Pago validado y aplicado por Finanzas (<b>%s</b>) · Cuenta: <b>%s</b> · "
                        "Aplicado: <b>$%.2f</b> · Factura: <b>%s</b> · Saldo pendiente: <b>$%.2f</b>."
                    )
                    % (approver_name or self.env.user.name, jname, paid_applied, inv.name if inv else "-", residual_now)
                )
            return
        company = self.company_id
        if not company.finance_gates_enabled:
            return

        if self.finance_sale_order_id:
            gate_kind = self._resolve_sale_gate_kind()
            if gate_kind == "purchase":
                self._approve_sale_purchase_gate(approver_name=approver_name)
            elif gate_kind == "delivery":
                self._approve_sale_delivery_gate(approver_name=approver_name)

        if self.finance_purchase_order_id:
            self._approve_po_reapproval(approver_name=approver_name)

    def _approve_sale_purchase_gate(self, approver_name=""):
        so = self.finance_sale_order_id.sudo()
        company = so.company_id
        so.write({"finance_purchase_authorized": True})

        compras = company._get_finance_gate_recipients("purchase")
        inventario = company._get_finance_gate_recipients("inventory")
        vendedor = so.user_id.partner_id

        open_states = ("draft", "sent", "to approve")
        Po = self.env["purchase.order"].sudo()
        candidates = (
            Po.search([("state", "in", open_states), ("finance_origin_sale_order_id", "=", so.id)])
            | Po.search([("state", "in", open_states), ("origin", "ilike", so.name)])
            | so.finance_generated_purchase_id.filtered(lambda p: p.state in open_states)
        )
        # Also include POs linked via sale_purchase order_line.sale_line_id.
        line_linked_pos = so.order_line.mapped("purchase_line_ids.order_id").filtered(lambda p: p.state in open_states)
        candidates |= line_linked_pos

        released = []
        waiting = []
        for po in candidates:
            linked_sos = po._get_linked_sale_orders()
            if so.id not in linked_sos.ids:
                continue
            missing = po._get_missing_finance_authorizations()
            if missing:
                missing_names = ", ".join(missing.mapped("name"))
                po.message_post(
                    body=_("Finanzas autorizó la compra de %s. Aún falta la autorización de %s.")
                    % (so.name, missing_names)
                )
                waiting.append("%s (falta %s)" % (po.name, missing_names))
                continue

            if po.state == "to approve" and po.company_id.finance_auto_approve_po:
                po.sudo().with_context(finance_gate_auto_approving=True).button_approve()
                po_msg = _("Finanzas autorizó la compra (%s). La orden quedó aprobada.") % ", ".join(
                    linked_sos.mapped("name")
                )
            else:
                po_msg = _("Finanzas autorizó la compra (%s). Compras puede confirmar la orden.") % ", ".join(
                    linked_sos.mapped("name")
                )
            po.message_post(
                body=po_msg,
                partner_ids=(compras | po.user_id.partner_id).ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            released.append(po.name)

        summary = _(
            "Finanzas autorizó la COMPRA de la orden %(so)s (aprobó %(approver)s). Compras liberadas: %(rel)s."
        ) % {
            "so": so.name,
            "approver": approver_name or self.env.user.name,
            "rel": ", ".join(released) or _("ninguna aún"),
        }
        if waiting:
            summary += _(" En espera de otras ventas: %s.") % "; ".join(waiting)
        so.message_post(
            body=summary,
            partner_ids=(compras | vendedor | inventario).ids,
            subtype_xmlid="mail.mt_comment",
            message_type="comment",
        )

    def _approve_sale_delivery_gate(self, approver_name=""):
        so = self.finance_sale_order_id.sudo()
        company = so.company_id
        compras = company._get_finance_gate_recipients("purchase")
        inventario = company._get_finance_gate_recipients("inventory")
        vendedor = so.user_id.partner_id
        requester = self.request_owner_id.partner_id if self.request_owner_id else self.env["res.partner"]

        # Partial / single-picking exception: release ONLY the requested picking.
        if self.finance_picking_id:
            picking = self.finance_picking_id.sudo()
            picking.write({"finance_delivery_authorized": True})
            picking.message_post(
                body=_("Entrega puntual autorizada por Finanzas (aprobó %s).") % (approver_name or self.env.user.name),
                partner_ids=(inventario | requester).ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            so.message_post(
                body=_(
                    "Finanzas autorizó la ENTREGA PUNTUAL %(pk)s de la orden %(so)s (aprobó %(approver)s). "
                    "Las demás entregas parciales siguen protegidas."
                )
                % {
                    "pk": picking.name,
                    "so": so.name,
                    "approver": approver_name or self.env.user.name,
                },
                partner_ids=(inventario | vendedor | requester).ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            return

        so.write({"finance_delivery_authorized": True})

        pickings = so.picking_ids.filtered(
            lambda p: p.picking_type_code == "outgoing" and p.state not in ("done", "cancel")
        )
        for picking in pickings:
            picking.write({"finance_delivery_authorized": True})
            picking.message_post(
                body=_("Entrega autorizada por Finanzas."),
                partner_ids=(inventario | requester).ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )

        summary = _(
            "Finanzas autorizó la ENTREGA de la orden %(so)s (aprobó %(approver)s). Entregas liberadas: %(pks)s."
        ) % {
            "so": so.name,
            "approver": approver_name or self.env.user.name,
            "pks": ", ".join(pickings.mapped("name")) or _("ninguna pendiente"),
        }
        so.message_post(
            body=summary,
            partner_ids=(inventario | vendedor | compras | requester).ids,
            subtype_xmlid="mail.mt_comment",
            message_type="comment",
        )

    def _approve_po_reapproval(self, approver_name=""):
        po = self.finance_purchase_order_id.sudo()
        po._save_finance_approved_snapshot()
        recipients = po.company_id._get_finance_gate_recipients("purchase") | po.user_id.partner_id
        po.message_post(
            body=_("Finanzas re-aprobó la compra (aprobó %s). Nuevo total aprobado: %s %s.")
            % (approver_name or self.env.user.name, f"{po.amount_total:,.2f}", po.currency_id.name),
            partner_ids=recipients.ids,
            subtype_xmlid="mail.mt_comment",
            message_type="comment",
        )

    def _handle_finance_gate_refused(self, approver_name=""):
        self.ensure_one()
        if self.finance_gate_type == "payment_proof":
            so = self.finance_sale_order_id.sudo()
            if so:
                so.message_post(
                    body=_("❌ Comprobante de pago rechazado por Finanzas (<b>%s</b>). La factura permanece en borrador (sin asiento contable).")
                    % (approver_name or self.env.user.name)
                )
            return
        if self.finance_purchase_order_id:
            po = self.finance_purchase_order_id.sudo()
            recipients = po.company_id._get_finance_gate_recipients("purchase") | po.user_id.partner_id
            po.message_post(
                body=_("Finanzas rechazó el cambio de costo (rechazó %s). Revisa el precio o la cantidad con Finanzas.")
                % (approver_name or self.env.user.name),
                partner_ids=recipients.ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
        if self.finance_sale_order_id:
            so = self.finance_sale_order_id.sudo()
            company = so.company_id
            requester = self.request_owner_id.partner_id if self.request_owner_id else self.env["res.partner"]
            recipients = (
                company._get_finance_gate_recipients("purchase")
                | company._get_finance_gate_recipients("inventory")
                | so.user_id.partner_id
                | requester
            )
            so.message_post(
                body=_("Finanzas rechazó la solicitud «%s» (rechazó %s).")
                % (self.name, approver_name or self.env.user.name),
                partner_ids=recipients.ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            if self.finance_picking_id:
                self.finance_picking_id.sudo().message_post(
                    body=_("Finanzas rechazó la excepción de entrega «%s» (rechazó %s).")
                    % (self.name, approver_name or self.env.user.name),
                    partner_ids=(company._get_finance_gate_recipients("inventory") | requester).ids,
                    subtype_xmlid="mail.mt_comment",
                    message_type="comment",
                )


class ApprovalApprover(models.Model):
    _inherit = "approval.approver"

    def write(self, vals):
        res = super().write(vals)
        if "status" in vals and not self.env.context.get("skip_finance_gate_resolution"):
            self.mapped("request_id")._process_finance_gate_transitions()
        return res
