from odoo import _, fields, models
from odoo.exceptions import AccessError


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    def create(self, vals_list):
        partials = super().create(vals_list)
        if not self.env.context.get("skip_finance_gate_payment_hooks"):
            affected_moves = (partials.debit_move_id | partials.credit_move_id).move_id.filtered(
                lambda m: m.state == "posted"
                and m.is_invoice(include_receipts=True)
                and m.company_id.sudo().finance_gates_enabled
            )
            if affected_moves:
                affected_moves.with_context(skip_finance_gate_payment_hooks=True)._handle_finance_payment_reconciliation(
                    partials=partials
                )
        return partials


class AccountMove(models.Model):
    _inherit = "account.move"

    finance_vendor_notified_paid_amount = fields.Monetary(
        string="Monto pagado notificado a Compras",
        currency_field="currency_id",
        copy=False,
        default=0.0,
    )
    finance_gates_enabled = fields.Boolean(
        compute="_compute_finance_gates_invoice_info",
    )
    finance_pending_approval_count = fields.Integer(
        string="Compuertas pendientes",
        compute="_compute_finance_gates_invoice_info",
    )

    def _compute_finance_gates_invoice_info(self):
        for move in self:
            enabled = bool(move.company_id.sudo().finance_gates_enabled)
            move.finance_gates_enabled = enabled
            if not enabled or move.move_type != "out_invoice" or move.state != "posted":
                move.finance_pending_approval_count = 0
                continue
            sale_orders = move._find_related_sale_orders()
            pending = sale_orders.sudo().mapped("finance_approval_request_ids").filtered(
                lambda r: r.request_status in ("new", "pending")
            )
            move.finance_pending_approval_count = len(pending)

    def action_finance_quick_approve_from_invoice(self):
        """Approve pending Finance gate requests linked to this customer invoice in 1 click."""
        self.ensure_one()
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_finance_gates.group_finance_gates_approver"
        ):
            raise AccessError(_("Solo usuarios del grupo Finanzas / Aprobador pueden aprobar compuertas."))
        sale_orders = self._find_related_sale_orders()
        pending = sale_orders.sudo().mapped("finance_approval_request_ids").filtered(
            lambda r: r.request_status in ("new", "pending")
        )
        if pending:
            pending.action_finance_quick_approve()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Compuertas aprobadas"),
                "message": _("Se aprobaron %s compuerta(s) financiera(s) desde la factura %s.")
                % (len(pending), self.name or "-"),
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("skip_finance_gate_payment_hooks") and (
            "matched_payment_ids" in vals or "payment_state" in vals
        ):
            target_moves = self.filtered(
                lambda m: m.state == "posted"
                and m.is_invoice(include_receipts=True)
                and m.company_id.sudo().finance_gates_enabled
                and m.payment_state in ("partial", "in_payment", "paid")
            )
            if target_moves:
                target_moves.with_context(skip_finance_gate_payment_hooks=True)._handle_finance_payment_reconciliation()
        return res

    def _get_finance_paid_amount(self):
        """Compute paid amount of an invoice/bill including Odoo 19 unmatched in-process payments."""
        self.ensure_one()
        paid = max(0.0, self.amount_total - self.amount_residual)
        unposted_payments = self.matched_payment_ids.filtered(
            lambda p: not p.move_id and p.state in ("in_process", "paid")
        )
        if unposted_payments and self.amount_residual > 0.0:
            extra = 0.0
            for pay in unposted_payments:
                amt = pay.amount
                if pay.currency_id != self.currency_id:
                    amt = pay.currency_id._convert(
                        amt,
                        self.currency_id,
                        self.company_id,
                        pay.date or fields.Date.context_today(self),
                    )
                extra += amt
            paid += min(self.amount_residual, extra)
        return paid

    def _find_related_sale_orders(self):
        self.ensure_one()
        sale_orders = self.sudo().line_ids.mapped("sale_line_ids.order_id")
        if not sale_orders and self.invoice_origin:
            tokens = [t.strip() for t in self.invoice_origin.replace(",", " ").split() if t.strip()]
            if tokens:
                sale_orders = self.env["sale.order"].sudo().search([
                    ("name", "in", tokens),
                    ("company_id", "=", self.company_id.id),
                ])
        return sale_orders

    def _find_related_purchase_orders(self):
        self.ensure_one()
        purchase_orders = self.sudo().line_ids.mapped("purchase_line_id.order_id")
        if not purchase_orders and self.invoice_origin:
            tokens = [t.strip() for t in self.invoice_origin.replace(",", " ").split() if t.strip()]
            if tokens:
                purchase_orders = self.env["purchase.order"].sudo().search([
                    ("name", "in", tokens),
                    ("company_id", "=", self.company_id.id),
                ])
        return purchase_orders

    def _handle_finance_payment_reconciliation(self, partials=None):
        """Process customer payment notifications, 8.6.1 gates, and 8.5.1 vendor payment notices."""
        for move in self.sudo():
            if move.state != "posted" or not move.company_id.sudo().finance_gates_enabled:
                continue
            # Trigger fresh evaluation of payment_state/amount_residual after reconciliation.
            payment_state = move.payment_state
            if payment_state not in ("partial", "in_payment", "paid"):
                continue

            if move.move_type in ("out_invoice", "out_refund"):
                move._process_customer_invoice_payment(partials=partials)
            elif move.move_type == "in_invoice":
                move._process_vendor_bill_payment()

    def _process_customer_invoice_payment(self, partials=None):
        self.ensure_one()
        # 1. Notify unnotified customer payments linked to this invoice.
        if self.move_type == "out_invoice":
            if partials:
                move_partials = partials.filtered(
                    lambda p: p.debit_move_id.move_id == self or p.credit_move_id.move_id == self
                )
                for partial in move_partials:
                    counterpart = (
                        partial.credit_move_id if partial.debit_move_id.move_id == self else partial.debit_move_id
                    )
                    payment = counterpart.move_id.origin_payment_id
                    if payment and payment.payment_type == "inbound" and not payment.finance_payment_notified:
                        applied = (
                            partial.debit_amount_currency
                            if partial.debit_move_id.move_id == self
                            else partial.credit_amount_currency
                        )
                        if not applied:
                            applied = partial.amount
                        payment._notify_finance_customer_payment(invoices=self, partial_amount=applied)

            for payment in self.matched_payment_ids.filtered(
                lambda p: p.payment_type == "inbound"
                and p.state in ("in_process", "paid")
                and not p.finance_payment_notified
            ):
                payment._notify_finance_customer_payment(invoices=self)

        # 2. Evaluate cumulative payment gates (Section 8.6.1 / A.14) on linked sale orders.
        sale_orders = self._find_related_sale_orders()
        if sale_orders:
            sale_orders._evaluate_finance_payment_gates()

    def _process_vendor_bill_payment(self):
        """Section 8.5.1 & A.22: notify Buyer and Purchase group with % paid and remaining on PO."""
        self.ensure_one()
        company = self.company_id
        if not company.finance_notify_vendor_payment:
            return
        paid_this_bill = self._get_finance_paid_amount()
        if paid_this_bill <= self.finance_vendor_notified_paid_amount + 0.005:
            return

        purchase_orders = self._find_related_purchase_orders()
        if not purchase_orders:
            return

        compras_partners = company._get_finance_gate_recipients("purchase")
        for po in purchase_orders:
            po_bills = po.invoice_ids.filtered(
                lambda b: b.state == "posted" and b.move_type in ("in_invoice", "in_refund")
            )
            po_paid = 0.0
            for bill in po_bills:
                sign = 1.0 if bill.move_type == "in_invoice" else -1.0
                amt = bill._get_finance_paid_amount()
                if bill.currency_id != po.currency_id:
                    amt = bill.currency_id._convert(
                        amt,
                        po.currency_id,
                        po.company_id,
                        bill.invoice_date or fields.Date.context_today(self),
                    )
                po_paid += sign * amt
            po_paid = max(0.0, po_paid)
            po_total = po.amount_total or self.amount_total or 0.0
            po_remaining = max(0.0, po_total - po_paid)
            pct_paid = (po_paid / po_total * 100.0) if po_total else 0.0
            pct_rem = (po_remaining / po_total * 100.0) if po_total else 0.0

            body = _(
                "Se registró el pago de la factura %(bill)s a %(vendor)s (OC %(po)s): "
                "pagado %(pct_paid).1f%% = $%(paid)s %(curr)s; resta %(pct_rem).1f%% = $%(rem)s %(curr)s."
            ) % {
                "bill": self.name,
                "vendor": self.partner_id.display_name,
                "po": po.name,
                "pct_paid": pct_paid,
                "paid": f"{po_paid:,.2f}",
                "curr": po.currency_id.name,
                "pct_rem": pct_rem,
                "rem": f"{po_remaining:,.2f}",
            }
            recipients = compras_partners | po.user_id.partner_id
            po.sudo().message_post(
                body=body,
                partner_ids=recipients.ids,
                subtype_xmlid="mail.mt_comment",
                message_type="comment",
            )

        self.sudo().write({"finance_vendor_notified_paid_amount": paid_this_bill})
