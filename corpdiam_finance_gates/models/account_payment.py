from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError


class AccountPayment(models.Model):
    _inherit = "account.payment"

    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_enabled",
    )

    def _compute_finance_gates_enabled(self):
        for payment in self:
            payment.finance_gates_enabled = bool(payment.company_id.sudo().finance_gates_enabled)
    finance_sale_order_ref = fields.Char(
        string="Número de Pedido",
        copy=False,
        readonly=True,
    )
    finance_remaining_balance = fields.Monetary(
        string="Saldo pendiente",
        currency_field="currency_id",
        copy=False,
        readonly=True,
    )
    finance_paid_pct = fields.Float(
        string="% Pagado",
        digits=(5, 1),
        copy=False,
        readonly=True,
        help="Porcentaje que representa este pago respecto al total del pedido o factura.",
    )
    finance_remaining_pct = fields.Float(
        string="% Restante",
        digits=(5, 1),
        copy=False,
        readonly=True,
    )
    finance_payment_notified = fields.Boolean(
        string="Notificación de pago enviada",
        default=False,
        copy=False,
        readonly=True,
    )
    finance_receipt_activity_created = fields.Boolean(
        string="Actividad de comprobante creada",
        default=False,
        copy=False,
        readonly=True,
    )
    finance_pending_approval_count = fields.Integer(
        string="Compuertas pendientes",
        compute="_compute_finance_pending_approval_count",
    )

    def _get_finance_linked_pending_approvals(self):
        self.ensure_one()
        invoices = (self.sudo().reconciled_invoice_ids | self.sudo().invoice_ids).filtered(
            lambda m: m.move_type == "out_invoice" and m.state == "posted"
        )
        if not invoices:
            return self.env["approval.request"]
        sale_orders = self.env["sale.order"]
        for inv in invoices:
            sale_orders |= inv._find_related_sale_orders()
        if not sale_orders:
            return self.env["approval.request"]
        return sale_orders.sudo().mapped("finance_approval_request_ids").filtered(
            lambda r: r.request_status in ("new", "pending")
        )

    def _compute_finance_pending_approval_count(self):
        for payment in self:
            if not payment.company_id.sudo().finance_gates_enabled:
                payment.finance_pending_approval_count = 0
                continue
            payment.finance_pending_approval_count = len(payment._get_finance_linked_pending_approvals())

    def action_finance_quick_approve_from_payment(self):
        """Approve pending Finance gate requests linked to this payment's sale order(s) in 1 click."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden aprobar compuertas."))
        pending = self._get_finance_linked_pending_approvals()
        if pending:
            pending.action_finance_quick_approve()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Compuertas aprobadas"),
                "message": _("Se aprobaron %s compuerta(s) financiera(s) desde el pago %s.")
                % (len(pending), self.name or "-"),
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        payments._create_finance_receipt_activities()
        return payments

    def _create_finance_receipt_activities(self):
        """Section 5.6: create attachment activity and verifier follower/verification activity on customer payments."""
        todo_type = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        for payment in self:
            company = payment.company_id.sudo()
            if not (company.finance_gates_enabled and company.finance_request_payment_receipt):
                continue
            if payment.finance_receipt_activity_created:
                continue
            if (
                payment.payment_type != "inbound"
                or payment.partner_type != "customer"
                or payment.paired_internal_transfer_payment_id
            ):
                continue

            uploader = payment.create_uid if not payment.create_uid.share else self.env.user
            activity_vals = {
                "summary": _("Anexar comprobante de pago"),
                "note": _("Adjunta el comprobante del pago %s del cliente %s.")
                % (payment.name or "-", payment.partner_id.display_name or "-"),
                "user_id": uploader.id,
            }
            if todo_type:
                activity_vals["activity_type_id"] = todo_type.id
            payment.sudo().activity_schedule(**activity_vals)

            verifiers = company._get_finance_gate_users("verifier")
            if verifiers:
                payment.sudo().message_subscribe(partner_ids=verifiers.mapped("partner_id").ids)
                for verifier in verifiers:
                    ver_vals = {
                        "summary": _("Verificar comprobante de pago"),
                        "note": _("Revisa y valida el comprobante anexado para el pago %s (%s).")
                        % (payment.name or "-", payment.partner_id.display_name or "-"),
                        "user_id": verifier.id,
                    }
                    if todo_type:
                        ver_vals["activity_type_id"] = todo_type.id
                    payment.sudo().activity_schedule(**ver_vals)

            payment.sudo().write({"finance_receipt_activity_created": True})

    def action_validate(self):
        res = super().action_validate()
        self._trigger_finance_paid_notifications()
        return res

    def write(self, vals):
        prev_states = {p.id: p.state for p in self} if "state" in vals else {}
        res = super().write(vals)
        if vals.get("state") == "paid":
            newly_paid = self.filtered(lambda p: p.state == "paid" and prev_states.get(p.id) != "paid")
            newly_paid._trigger_finance_paid_notifications()
        return res

    def _trigger_finance_paid_notifications(self):
        for payment in self:
            if (
                payment.company_id.sudo().finance_gates_enabled
                and payment.payment_type == "inbound"
                and not payment.paired_internal_transfer_payment_id
                and not payment.finance_payment_notified
            ):
                invoices = payment.reconciled_invoice_ids or payment.invoice_ids
                if invoices:
                    payment._notify_finance_customer_payment(invoices=invoices)

    def _notify_finance_customer_payment(self, invoices=None, partial_amount=None):
        """Section 8.5 & A.7: compute % paid/remaining, post SO/payment chatter, and notify customer."""
        self.ensure_one()
        company = self.company_id.sudo()
        if not company.finance_gates_enabled:
            return
        if (
            self.payment_type != "inbound"
            or self.paired_internal_transfer_payment_id
            or self.finance_payment_notified
        ):
            return

        target_invoices = (invoices or self.reconciled_invoice_ids or self.invoice_ids).filtered(
            lambda m: m.move_type == "out_invoice" and m.state == "posted"
        )
        if not target_invoices:
            return

        factura = target_invoices[0]
        so = factura.line_ids.mapped("sale_line_ids.order_id")[:1]
        if not so and factura.invoice_origin:
            tokens = [t.strip() for t in factura.invoice_origin.replace(",", " ").split() if t.strip()]
            if tokens:
                so = self.env["sale.order"].sudo().search([
                    ("name", "in", tokens),
                    ("company_id", "=", company.id),
                ], limit=1)

        applied_amt = partial_amount if partial_amount is not None else self.amount
        if so:
            collected, total, _pct_total, remaining = so._get_finance_payment_summary()
            order_ref = so.name
            currency_obj = so.currency_id
            if self.currency_id != currency_obj:
                applied_amt = self.currency_id._convert(
                    applied_amt,
                    currency_obj,
                    company,
                    self.date or fields.Date.context_today(self),
                )
        else:
            total = factura.amount_total or 0.0
            collected = max(0.0, total - factura.amount_residual)
            remaining = max(0.0, total - collected)
            order_ref = factura.invoice_origin or factura.name
            currency_obj = factura.currency_id

        pct_payment = (applied_amt / total * 100.0) if total else 0.0
        pct_remaining = (remaining / total * 100.0) if total else 0.0

        remaining_in_payment_curr = remaining
        if currency_obj != self.currency_id:
            remaining_in_payment_curr = currency_obj._convert(
                remaining,
                self.currency_id,
                company,
                self.date or fields.Date.context_today(self),
            )

        self.sudo().write({
            "finance_sale_order_ref": order_ref,
            "finance_remaining_balance": remaining_in_payment_curr,
            "finance_paid_pct": round(pct_payment, 1),
            "finance_remaining_pct": round(pct_remaining, 1),
            "finance_payment_notified": True,
        })

        concept = factura.invoice_line_ids.filtered(lambda l: not l.display_type)[:1].name or ""
        message_text = _(
            "Se registró el pago de la factura %(inv)s de la orden de venta %(order)s: "
            "pago %(pct_pay).1f%% = $%(amt)s %(curr)s; resta %(pct_rem).1f%% = $%(rem)s %(curr)s."
        ) % {
            "inv": factura.name,
            "order": order_ref,
            "pct_pay": pct_payment,
            "amt": f"{applied_amt:,.2f}",
            "curr": currency_obj.name,
            "pct_rem": pct_remaining,
            "rem": f"{remaining:,.2f}",
        }
        if concept:
            message_text += _(" Concepto: %s.") % concept

        if company.finance_notify_applied_payment:
            if so:
                internal_partners = (
                    company._get_finance_gate_recipients("finance")
                    | company._get_finance_gate_recipients("purchase")
                    | company._get_finance_gate_recipients("inventory")
                    | so.user_id.partner_id
                )
                so.sudo().message_post(
                    body=message_text,
                    subject=_("Pago registrado %s") % so.name,
                    partner_ids=internal_partners.ids,
                    subtype_xmlid="mail.mt_comment",
                    message_type="comment",
                )
                self.sudo().message_post(body=message_text)
            else:
                self.sudo().message_post(
                    body=_("Notificación omitida en Venta (la factura %s no está ligada a una orden de venta). %s")
                    % (factura.name, message_text)
                )

        if company.finance_notify_customer_payment:
            template = company.finance_payment_mail_template_id or self.env.ref(
                "corpdiam_finance_gates.mail_template_payment_confirmation",
                raise_if_not_found=False,
            )
            recipients = factura.partner_id | factura.invoice_user_id.partner_id
            if template and recipients:
                self.sudo().message_post_with_source(
                    template,
                    message_type="comment",
                    subtype_xmlid="mail.mt_comment",
                    partner_ids=[Command.set(recipients.ids)],
                )
