from odoo import models


class AccountPartialReconcile(models.Model):
    _inherit = "account.partial.reconcile"

    def create(self, vals_list):
        partials = super().create(vals_list)
        if not self.env.context.get("skip_corpdiam_commission_hooks"):
            paid_invoices = (partials.debit_move_id | partials.credit_move_id).move_id.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_invoice"
                and m.payment_state == "paid"
                and m.company_id.sudo().commissions_enabled
            )
            if paid_invoices:
                self.env["corpdiam.sale.commission"].sudo().with_context(
                    skip_corpdiam_commission_hooks=True
                )._create_commissions_for_paid_invoices(paid_invoices)
        return partials


class AccountMove(models.Model):
    _inherit = "account.move"

    def _invoice_paid_hook(self):
        res = super()._invoice_paid_hook()
        if not self.env.context.get("skip_corpdiam_commission_hooks"):
            paid_invoices = self.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_invoice"
                and m.payment_state == "paid"
                and m.company_id.sudo().commissions_enabled
            )
            if paid_invoices:
                self.env["corpdiam.sale.commission"].sudo().with_context(
                    skip_corpdiam_commission_hooks=True
                )._create_commissions_for_paid_invoices(paid_invoices)
        return res

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        if not self.env.context.get("skip_corpdiam_commission_hooks"):
            Commission = self.env["corpdiam.sale.commission"].sudo().with_context(
                skip_corpdiam_commission_hooks=True
            )
            paid_invoices = posted.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_invoice"
                and m.payment_state == "paid"
                and m.company_id.sudo().commissions_enabled
            )
            if paid_invoices:
                Commission._create_commissions_for_paid_invoices(paid_invoices)

            credit_notes = posted.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_refund"
                and m.company_id.sudo().commissions_enabled
            )
            if credit_notes:
                Commission._create_refunds_for_credit_notes(credit_notes)
        return posted

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get("skip_corpdiam_commission_hooks"):
            return res

        Commission = self.env["corpdiam.sale.commission"].sudo().with_context(
            skip_corpdiam_commission_hooks=True
        )
        if "payment_state" in vals or "matched_payment_ids" in vals:
            paid_invoices = self.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_invoice"
                and m.payment_state == "paid"
                and m.company_id.sudo().commissions_enabled
            )
            if paid_invoices:
                Commission._create_commissions_for_paid_invoices(paid_invoices)

        if vals.get("state") == "posted":
            credit_notes = self.filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_refund"
                and m.company_id.sudo().commissions_enabled
            )
            if credit_notes:
                Commission._create_refunds_for_credit_notes(credit_notes)
        return res


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("skip_corpdiam_commission_hooks") and (
            vals.get("state") == "paid" or "is_matched" in vals
        ):
            paid_invoices = self.sudo().mapped("reconciled_invoice_ids").filtered(
                lambda m: m.state == "posted"
                and m.move_type == "out_invoice"
                and m.payment_state == "paid"
                and m.company_id.sudo().commissions_enabled
            )
            if paid_invoices:
                self.env["corpdiam.sale.commission"].sudo().with_context(
                    skip_corpdiam_commission_hooks=True
                )._create_commissions_for_paid_invoices(paid_invoices)
        return res
