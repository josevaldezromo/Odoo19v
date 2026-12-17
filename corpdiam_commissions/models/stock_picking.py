from odoo import models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _process_commissions_on_delivery(self):
        done_outgoing = self.sudo().filtered(
            lambda p: p.picking_type_id.code == "outgoing"
            and p.state == "done"
            and p.company_id.sudo().commissions_enabled
        )
        if not done_outgoing:
            return
        sale_orders = done_outgoing.mapped("sale_id") | done_outgoing.mapped("move_ids.sale_line_id.order_id")
        if not sale_orders:
            return
        paid_invoices = sale_orders.mapped("invoice_ids").filtered(
            lambda m: m.state == "posted"
            and m.move_type == "out_invoice"
            and m.payment_state == "paid"
            and m.company_id.sudo().commissions_enabled
        )
        if paid_invoices:
            self.env["corpdiam.sale.commission"].sudo().with_context(
                skip_corpdiam_commission_hooks=True
            )._create_commissions_for_paid_invoices(paid_invoices)

    def _action_done(self):
        res = super()._action_done()
        if not self.env.context.get("skip_corpdiam_commission_hooks"):
            self._process_commissions_on_delivery()
        return res

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get("skip_corpdiam_commission_hooks") and vals.get("state") == "done":
            self._process_commissions_on_delivery()
        return res
