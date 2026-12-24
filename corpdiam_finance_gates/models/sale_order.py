from markupsafe import Markup, escape
from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )
    finance_purchase_gate_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )
    finance_partner_exempt = fields.Boolean(
        string="Cliente exento de compuertas (Crédito/Confianza)",
        compute="_compute_finance_partner_exempt",
    )

    def _compute_finance_gates_enabled(self):
        for order in self:
            comp = order.company_id.sudo()
            order.finance_gates_enabled = bool(comp.finance_gates_enabled)
            order.finance_purchase_gate_enabled = bool(comp.finance_gates_enabled and comp.finance_block_unapproved_po)

    @api.depends("partner_id", "partner_id.commercial_partner_id.finance_gates_exempt")
    def _compute_finance_partner_exempt(self):
        for order in self:
            order.finance_partner_exempt = order._is_partner_finance_exempt()

    def _is_partner_finance_exempt(self):
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id.sudo() if self.partner_id else False
        return bool(partner and partner.finance_gates_exempt)
    finance_purchase_authorized = fields.Boolean(
        string="Compra autorizada por Finanzas",
        default=False,
        copy=False,
        tracking=True,
        help="Autorizado por Finanzas tras confirmar pago mínimo para proceder con compras.",
    )
    finance_delivery_authorized = fields.Boolean(
        string="Entrega autorizada por Finanzas",
        default=False,
        copy=False,
        tracking=True,
        help="Autorizado por Finanzas para permitir la validación de entregas de salida.",
    )
    finance_paid_amount = fields.Monetary(
        string="Monto pagado",
        compute="_compute_finance_payment_metrics",
        currency_field="currency_id",
    )
    finance_paid_pct = fields.Float(
        string="% Pagado",
        compute="_compute_finance_payment_metrics",
        digits=(5, 1),
    )
    finance_remaining_amount = fields.Monetary(
        string="Saldo pendiente",
        compute="_compute_finance_payment_metrics",
        currency_field="currency_id",
    )
    finance_approval_request_ids = fields.One2many(
        "approval.request",
        "finance_sale_order_id",
        string="Aprobaciones Financieras",
    )
    finance_approval_count = fields.Integer(
        string="Aprobaciones Fin.",
        compute="_compute_finance_approval_count",
    )
    finance_pending_purchase_req_id = fields.Many2one(
        "approval.request",
        string="Solicitud de compra pendiente",
        compute="_compute_finance_approval_count",
    )
    finance_pending_delivery_req_id = fields.Many2one(
        "approval.request",
        string="Solicitud de entrega pendiente",
        compute="_compute_finance_approval_count",
    )
    finance_has_pending_approval = fields.Boolean(
        string="Tiene aprobación financiera pendiente",
        compute="_compute_finance_approval_count",
    )
    finance_origin_purchase_ids = fields.One2many(
        "purchase.order",
        "finance_origin_sale_order_id",
        string="Órdenes de Compra Vinculadas",
    )
    finance_generated_purchase_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra Generada",
        copy=False,
        help="Orden de Compra principal generada o vinculada a esta venta.",
    )

    @api.depends(
        "amount_total",
        "currency_id",
        "invoice_ids.state",
        "invoice_ids.move_type",
        "invoice_ids.amount_total",
        "invoice_ids.amount_residual",
        "invoice_ids.payment_state",
        "invoice_ids.matched_payment_ids.state",
    )
    def _compute_finance_payment_metrics(self):
        for order in self:
            paid, _total, pct, remaining = order._get_finance_payment_summary()
            order.finance_paid_amount = paid
            order.finance_paid_pct = pct
            order.finance_remaining_amount = remaining

    @api.depends("finance_approval_request_ids", "finance_approval_request_ids.request_status")
    def _compute_finance_approval_count(self):
        for order in self:
            reqs = order.sudo().finance_approval_request_ids
            order.finance_approval_count = len(reqs)
            pending = reqs.filtered(lambda r: r.request_status in ("new", "pending"))
            order.finance_pending_purchase_req_id = pending.filtered(
                lambda r: r.finance_gate_type == "purchase"
            )[:1]
            order.finance_pending_delivery_req_id = pending.filtered(
                lambda r: r.finance_gate_type in ("delivery_stock", "delivery_purchased", "delivery_exception")
            )[:1]
            order.finance_has_pending_approval = bool(pending)

    def _get_invoice_paid_in_order_currency(self, invoice):
        """Compute paid amount of an invoice, including Odoo 19 unmatched in-process payments, in SO currency."""
        self.ensure_one()
        paid_inv_curr = max(0.0, invoice.amount_total - invoice.amount_residual)
        # In Odoo 19, payments without an outstanding account link via matched_payment_ids without a move_id.
        unposted_payments = invoice.matched_payment_ids.filtered(
            lambda p: not p.move_id and p.state in ("in_process", "paid")
        )
        if unposted_payments and invoice.amount_residual > 0.0:
            extra = 0.0
            for pay in unposted_payments:
                amt = pay.amount
                if pay.currency_id != invoice.currency_id:
                    amt = pay.currency_id._convert(
                        amt,
                        invoice.currency_id,
                        invoice.company_id,
                        pay.date or fields.Date.context_today(self),
                    )
                extra += amt
            paid_inv_curr += min(invoice.amount_residual, extra)

        if invoice.currency_id != self.currency_id:
            return invoice.currency_id._convert(
                paid_inv_curr,
                self.currency_id,
                self.company_id,
                invoice.invoice_date or fields.Date.context_today(self),
            )
        return paid_inv_curr

    def _get_finance_payment_summary(self):
        """Return tuple (paid_amount, order_total, paid_pct, remaining_amount) across posted customer invoices."""
        self.ensure_one()
        so_su = self.sudo()
        collected = 0.0
        posted_invoices = so_su.invoice_ids.filtered(
            lambda inv: inv.state == "posted" and inv.move_type in ("out_invoice", "out_refund")
        )
        for inv in posted_invoices:
            sign = 1.0 if inv.move_type == "out_invoice" else -1.0
            collected += sign * so_su._get_invoice_paid_in_order_currency(inv)
        collected = max(0.0, collected)
        total = so_su.amount_total or 0.0
        pct = (collected / total * 100.0) if total > 0.0 else 0.0
        remaining = max(0.0, total - collected)
        return collected, total, pct, remaining

    def _classify_finance_gate_lines(self):
        """Split tangible order lines into in-stock (reserved/done moves) vs to-purchase lines."""
        self.ensure_one()
        products = self.order_line.filtered(
            lambda l: not l.display_type and not l.is_downpayment and l.product_id
        )
        goods = products.filtered(lambda l: l.product_id.type == "consu") or products
        in_stock = self.env["sale.order.line"]
        to_purchase = self.env["sale.order.line"]
        for line in goods:
            moves = line.move_ids.filtered(lambda m: m.state != "cancel")
            if moves and all(m.state in ("assigned", "done") for m in moves):
                in_stock |= line
            else:
                to_purchase |= line
        return in_stock, to_purchase

    def _ensure_approval_request_approvers(self, request):
        """Ensure an approval.request has at least approval_minimum approvers before confirmation."""
        if len(request.approver_ids) >= request.approval_minimum:
            return True
        approvers = self.company_id.sudo()._get_finance_gate_users("approver")
        existing_user_ids = set(request.approver_ids.mapped("user_id").ids)
        cmds = []
        for idx, user in enumerate(approvers):
            if user.id not in existing_user_ids:
                cmds.append((0, 0, {"user_id": user.id, "required": False, "sequence": 20 + idx}))
        if cmds:
            request.sudo().write({"approver_ids": cmds})
        return len(request.approver_ids) >= request.approval_minimum

    def _evaluate_finance_payment_gates(self):
        """Create non-duplicated approval requests when cumulative payment reaches configured thresholds."""
        ApprovalRequest = self.env["approval.request"].sudo()
        for order in self.sudo():
            company = order.company_id.sudo()
            if not company.finance_gates_enabled:
                continue
            collected, total, pct, remaining = order._get_finance_payment_summary()
            if total <= 0.0:
                continue

            in_stock, to_purchase = order._classify_finance_gate_lines()
            gate_specs = []
            if to_purchase:
                if company.finance_block_unapproved_po:
                    gate_specs.append((
                        "compra",
                        "purchase",
                        "purchase",
                        company.finance_gate_purchase_pct,
                        to_purchase,
                    ))
                gate_specs.append((
                    "entrega-100",
                    "delivery_purchased",
                    "delivery",
                    company.finance_gate_delivery_purchased_pct,
                    to_purchase,
                ))
            if in_stock:
                gate_specs.append((
                    "entrega-stock",
                    "delivery_stock",
                    "delivery",
                    company.finance_gate_delivery_stock_pct,
                    in_stock,
                ))

            for gate_key, gate_type, category_kind, threshold, lines in gate_specs:
                if pct < threshold - 0.01:
                    continue
                category = company._get_finance_approval_category(category_kind, create_if_missing=True)
                if not category:
                    order.message_post(
                        body=_(
                            "No se creó la solicitud de compuerta financiera (%s): no existe la categoría configurada en %s."
                        )
                        % (gate_key, company.name)
                    )
                    continue

                title = "%s %s [%s]" % (category.name, order.name, gate_key)
                dup_domain = [
                    ("finance_sale_order_id", "=", order.id),
                    ("request_status", "!=", "cancel"),
                    "|",
                    ("finance_gate_key", "=", gate_key),
                    ("name", "=", title),
                ]
                if ApprovalRequest.search(dup_domain, limit=1):
                    continue
                if gate_key == "entrega-stock" and not to_purchase:
                    # Avoid creating an extra stock delivery request if a 100% delivery gate was already created.
                    if ApprovalRequest.search([
                        ("finance_sale_order_id", "=", order.id),
                        ("finance_gate_key", "=", "entrega-100"),
                        ("request_status", "!=", "cancel"),
                    ], limit=1):
                        continue

                piece_names = ", ".join(lines.mapped("product_id.display_name"))
                reason = Markup(
                    "<p>Pago acumulado <strong>%.1f%%</strong> de la orden <strong>%s</strong>. "
                    "Pendiente: <strong>$%s %s</strong>.<br/>Piezas: %s.</p>"
                ) % (
                    pct,
                    escape(order.name),
                    escape(f"{remaining:,.2f}"),
                    escape(order.currency_id.name),
                    escape(piece_names or "-"),
                )
                req_vals = {
                    "name": title,
                    "category_id": category.id,
                    "company_id": company.id,
                    "request_owner_id": order.user_id.id or self.env.user.id,
                    "finance_sale_order_id": order.id,
                    "finance_gate_type": gate_type,
                    "finance_gate_key": gate_key,
                    "reason": reason,
                }
                if category.has_product != "no":
                    req_vals["product_line_ids"] = [
                        (0, 0, {
                            "product_id": l.product_id.id,
                            "description": l.name or l.product_id.display_name,
                            "quantity": l.product_uom_qty,
                        })
                        for l in lines
                    ]
                req = ApprovalRequest.create(req_vals)
                if order.user_id.partner_id:
                    req.message_subscribe(partner_ids=order.user_id.partner_id.ids)
                if not order._ensure_approval_request_approvers(req):
                    req.unlink()
                    order.message_post(
                        body=_(
                            "No se pudo enviar la solicitud «%s»: configura al menos %s aprobador(es) en la categoría o en Ajustes."
                        )
                        % (category.name, category.approval_minimum)
                    )
                    continue
                req.action_confirm()
                can_auto_authorize = bool(company.finance_auto_authorize_on_payment)
                if can_auto_authorize and company.finance_auto_authorize_only_paid:
                    posted_invs = order.invoice_ids.filtered(
                        lambda inv: inv.state == "posted" and inv.move_type == "out_invoice"
                    )
                    reconciled_paid = sum(max(0.0, inv.amount_total - inv.amount_residual) for inv in posted_invs)
                    reconciled_pct = (reconciled_paid / total * 100.0) if total else 0.0
                    can_auto_authorize = reconciled_pct >= threshold - 0.01

                if can_auto_authorize:
                    req.sudo().approver_ids.write({"status": "approved"})
                    req.sudo()._cancel_activities()
                    req.sudo().message_post(
                        body=_("Auto-autorizado automáticamente por pago confirmado (%.1f%%).") % pct
                    )
                    req.sudo()._process_finance_gate_transitions()
                    order.message_post(
                        body=_(
                            "Pago acumulado %.1f%%: compuerta «%s» auto-autorizada automáticamente (%s)."
                        )
                        % (pct, category.name, piece_names or "-")
                    )
                else:
                    order.message_post(
                        body=_(
                            "Pago acumulado %.1f%%: se envió a Finanzas la solicitud «%s» (%s)."
                        )
                        % (pct, category.name, piece_names or "-")
                    )
                    req._notify_finance_approvers_realtime(
                        title=_("Compuerta %s: %s (%.1f%% pagado)") % (gate_key, order.name, pct),
                        message=_("Cliente: %s · Pagado: %.1f%% · Pendiente: $%s %s · Piezas: %s.")
                        % (
                            order.partner_id.display_name,
                            pct,
                            f"{remaining:,.2f}",
                            order.currency_id.name,
                            piece_names or "-",
                        ),
                        notif_type="warning",
                    )

    def action_view_finance_approvals(self):
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": _("Aprobaciones Financieras"),
            "res_model": "approval.request",
            "view_mode": "list,form",
            "domain": [("finance_sale_order_id", "=", self.id)],
            "context": {"default_finance_sale_order_id": self.id},
        }
        if self.finance_approval_count == 1:
            action["view_mode"] = "form"
            action["res_id"] = self.finance_approval_request_ids.id
        return action

    def _check_finance_approver_group(self):
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden autorizar compuertas."))

    def _soft_reload_notification(self, title, message, notif_type="success"):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": notif_type,
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def action_finance_quick_approve_purchase(self):
        """Approve pending purchase gate (or authorize directly with audit trail) in 1 click."""
        self.ensure_one()
        self._check_finance_approver_group()
        pending = self.sudo().finance_approval_request_ids.filtered(
            lambda r: r.request_status in ("new", "pending") and r.finance_gate_type == "purchase"
        )
        if pending:
            pending.action_finance_quick_approve()
        else:
            self.sudo().write({"finance_purchase_authorized": True})
            self.sudo().message_post(
                body=_("Compra autorizada directamente por Finanzas (%s).") % self.env.user.name,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
            # Release waiting purchase orders just like A.15.
            open_pos = (
                self.env["purchase.order"].sudo().search([
                    ("state", "in", ("draft", "sent", "to approve")),
                    ("finance_origin_sale_order_id", "=", self.id),
                ])
                | self.order_line.mapped("purchase_line_ids.order_id").filtered(
                    lambda p: p.state in ("draft", "sent", "to approve")
                )
            )
            for po in open_pos:
                if not po._get_missing_finance_authorizations() and po.state == "to approve" and po.company_id.sudo().finance_auto_approve_po:
                    po.sudo().with_context(finance_gate_auto_approving=True).button_approve()
        return self._soft_reload_notification(
            _("Compra autorizada"),
            _("Se autorizó la compra de la orden %s.") % self.name,
        )

    def action_finance_quick_approve_delivery(self):
        """Approve pending delivery gate (or authorize delivery directly with audit trail) in 1 click."""
        self.ensure_one()
        self._check_finance_approver_group()
        pending = self.sudo().finance_approval_request_ids.filtered(
            lambda r: r.request_status in ("new", "pending")
            and r.finance_gate_type in ("delivery_stock", "delivery_purchased", "delivery_exception")
        )
        if pending:
            pending.action_finance_quick_approve()
        else:
            self.sudo().write({"finance_delivery_authorized": True})
            pickings = self.sudo().picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing" and p.state not in ("done", "cancel")
            )
            for pk in pickings:
                pk.write({"finance_delivery_authorized": True})
                pk.message_post(body=_("Entrega autorizada directamente por Finanzas (%s).") % self.env.user.name)
            self.sudo().message_post(
                body=_("Entrega autorizada directamente por Finanzas (%s).") % self.env.user.name,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )
        return self._soft_reload_notification(
            _("Entrega autorizada"),
            _("Se autorizó la entrega de la orden %s.") % self.name,
        )

    def action_finance_quick_refuse_pending(self):
        """Refuse pending finance gate requests on this sale order in 1 click."""
        self.ensure_one()
        self._check_finance_approver_group()
        pending = self.sudo().finance_approval_request_ids.filtered(
            lambda r: r.request_status in ("new", "pending")
        )
        if pending:
            pending.action_finance_quick_refuse()
        return self._soft_reload_notification(
            _("Solicitud rechazada"),
            _("Se rechazaron las compuertas pendientes de %s.") % self.name,
            notif_type="warning",
        )

    def action_open_finance_exception_wizard(self):
        """Open intuitive wizard for Sales/Operations to request a Finance exception."""
        self.ensure_one()
        gate_type = self.env.context.get("default_gate_type") or "delivery_exception"
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitar Excepción a Finanzas"),
            "res_model": "corpdiam.finance.exception.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_gate_type": gate_type,
                "default_sale_order_id": self.id,
                "default_single_picking_only": False,
            },
        }

    def action_finance_remind_approvers(self):
        """Re-send realtime notification to Finance approvers for pending requests on this order."""
        self.ensure_one()
        pending = self.sudo().finance_approval_request_ids.filtered(
            lambda r: r.request_status in ("new", "pending")
        )
        if not pending:
            return self._soft_reload_notification(
                _("Sin solicitudes pendientes"),
                _("No hay solicitudes pendientes en Aprobaciones para %s.") % self.name,
                notif_type="info",
            )
        for req in pending:
            req._notify_finance_approvers_realtime(
                title=_("Recordatorio: %s") % req.name,
                message=_("%s solicitó revisar la aprobación pendiente de la orden %s.")
                % (self.env.user.name, self.name),
                notif_type="warning",
            )
        return self._soft_reload_notification(
            _("Recordatorio enviado"),
            _("Se envió un aviso en tiempo real a Finanzas sobre %s.") % self.name,
            notif_type="info",
        )

    def action_confirm(self):
        res = super().action_confirm()
        for order in self:
            if order.company_id.sudo().finance_gates_enabled:
                if order._is_partner_finance_exempt():
                    order.sudo().write({
                        "finance_purchase_authorized": True,
                        "finance_delivery_authorized": True,
                    })
                    pickings = order.sudo().picking_ids.filtered(
                        lambda p: p.picking_type_code == "outgoing" and p.state not in ("done", "cancel")
                    )
                    if pickings:
                        pickings.write({"finance_delivery_authorized": True})
                    note = order.partner_id.commercial_partner_id.sudo().finance_gates_exempt_note
                    order.sudo().message_post(
                        body=_(
                            "Compuertas de Compra y Entrega liberadas automáticamente: cliente %s exento por Finanzas%s."
                        )
                        % (
                            order.partner_id.commercial_partner_id.display_name,
                            f" ({note})" if note else "",
                        )
                    )
                    continue
                collected, _total, _pct, _rem = order._get_finance_payment_summary()
                if collected > 0.0:
                    order._evaluate_finance_payment_gates()
        return res
