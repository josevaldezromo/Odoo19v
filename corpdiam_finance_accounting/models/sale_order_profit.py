from markupsafe import escape
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class SaleOrderProfitAccounting(models.Model):
    _inherit = "sale.order"

    gem_client_shipping_mxn = fields.Monetary(
        string="Envío al Cliente (UPS/DHL)",
        currency_field="currency_id",
        default=0.0,
        tracking=True,
        help="Costo de guía/envío asegurado al cliente. Se prorratea proporcionalmente al costo de cada pieza.",
    )
    gem_other_adjustments_mxn = fields.Monetary(
        string="Otros Ajustes Autorizados",
        currency_field="currency_id",
        default=0.0,
        tracking=True,
    )
    gem_bank_fee_mxn = fields.Monetary(
        string="Comisiones Bancarias Atribuibles",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_commission_rate_pct = fields.Float(
        string="Tasa Comisión Aplicada (%)",
        digits=(6, 2),
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_seller_commission_mxn = fields.Monetary(
        string="Comisión Vendedora",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_final_net_profit_mxn = fields.Monetary(
        string="Utilidad Neta Final",
        currency_field="currency_id",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_final_net_margin_pct = fields.Float(
        string="Margen Neto Final (%)",
        digits=(6, 2),
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_commission_eligibility = fields.Selection(
        [
            ("not_eligible", "No Elegible (Pago/Entrega pendiente)"),
            ("provisional", "Provisional (Factura prov. sin liquidar)"),
            ("eligible", "Elegible para Corte"),
            ("posted", "Póliza Devengada"),
        ],
        string="Elegibilidad Comisión",
        compute="_compute_gem_profit_and_payments",
        store=True,
    )
    gem_commission_move_id = fields.Many2one(
        "account.move",
        string="Póliza de Comisiones",
        copy=False,
        readonly=True,
    )

    def _get_commission_tier_rate(self, gem_kind, margin_pct):
        """Ticket 01675 & 01677 exact commission brackets by category and margin %."""
        if margin_pct <= 0:
            return 0.0
        if gem_kind == "diamond_nat":
            return 2.0 if margin_pct > 10.0 else 1.0
        # Lab diamonds, melees, jewelry, gems
        if margin_pct > 20.0:
            return 3.0
        if margin_pct > 15.0:
            return 2.0
        if margin_pct > 10.0:
            return 1.0
        return 0.0

    def _compute_order_bank_fees_mxn(self):
        """Compute total attributable bank commissions from reconciled payments on posted customer invoices."""
        self.ensure_one()
        BankComm = self.env["corpdiam.bank.commission"].sudo()
        invs = self.invoice_ids.sudo().filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice")
        total_fee = 0.0
        seen_partials = set()
        for inv in invs:
            rec_lines = inv.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable")
            for rl in rec_lines:
                for part in (rl.matched_credit_ids | rl.matched_debit_ids):
                    if part.id in seen_partials:
                        continue
                    seen_partials.add(part.id)
                    cp = part.credit_move_id if part.debit_move_id == rl else part.debit_move_id
                    mv = cp.move_id
                    if not mv or mv.id == inv.id:
                        continue
                    bc = BankComm.search([("journal_id", "=", mv.journal_id.id), ("active", "=", True)], limit=1)
                    if bc:
                        total_fee += bc.compute_fee_mxn(part.amount or 0.0, direction="inbound", conv_date=mv.date)
        return round(total_fee, 2)

    @api.depends(
        "amount_untaxed",
        "amount_total",
        "gem_client_shipping_mxn",
        "gem_other_adjustments_mxn",
        "gem_commission_move_id",
        "order_line.product_uom_qty",
        "order_line.price_subtotal",
        "order_line.gem_lot_id.standard_price",
        "order_line.gem_lot_id.gem_operative_cost_mxn",
        "order_line.gem_lot_id.gem_fx_cost_status",
        "order_line.gem_lot_id.gem_kind",
        "order_line.product_id.standard_price",
        "invoice_ids.state",
        "invoice_ids.amount_total",
        "invoice_ids.amount_residual",
        "picking_ids.state",
    )
    def _compute_gem_profit_and_payments(self):
        for order in self:
            prod_lines = order.order_line.filtered(lambda l: not l.display_type and l.product_id)
            line_data = []
            total_piece_cost = 0.0
            has_provisional_fx = False

            for ln in prod_lines:
                qty = ln.product_uom_qty or 0.0
                lot = ln.gem_lot_id.sudo() if ln.gem_lot_id else False
                if lot and (getattr(lot, "gem_operative_cost_mxn", 0.0) or 0.0) > 0:
                    unit_cost = lot.gem_operative_cost_mxn
                elif lot and (lot.standard_price or 0.0) > 0:
                    unit_cost = lot.standard_price
                else:
                    unit_cost = ln.product_id.sudo().standard_price or 0.0
                if lot and getattr(lot, "gem_fx_cost_status", False) == "provisional":
                    has_provisional_fx = True
                lcost = round(unit_cost * qty, 2)
                total_piece_cost += lcost
                line_data.append({
                    "line": ln,
                    "sale_net": ln.price_subtotal or 0.0,
                    "cost": lcost,
                    "kind": lot.gem_kind if lot else "diamond_lab",
                })

            bank_fee = order._compute_order_bank_fees_mxn()
            shipping = order.gem_client_shipping_mxn or 0.0
            other_adj = order.gem_other_adjustments_mxn or 0.0
            base_sale = order.amount_untaxed or 0.0

            # Prorate shipping by piece cost (Ticket 01678 exact rule), bank fee & adj by sale net
            total_commission = 0.0
            weighted_rate_num = 0.0
            for item in line_data:
                cost_share = (item["cost"] / total_piece_cost) if total_piece_cost > 0 else (1.0 / max(len(line_data), 1))
                sale_share = (item["sale_net"] / base_sale) if base_sale > 0 else (1.0 / max(len(line_data), 1))
                l_ship = shipping * cost_share
                l_bank = bank_fee * sale_share
                l_adj = other_adj * sale_share
                l_margin = item["sale_net"] - item["cost"] - l_ship - l_bank - l_adj
                l_margin_pct = (l_margin / item["sale_net"] * 100.0) if item["sale_net"] > 0 else 0.0
                rate = order._get_commission_tier_rate(item["kind"], l_margin_pct)
                comm = round(max(0.0, l_margin) * (rate / 100.0), 2)
                total_commission += comm
                weighted_rate_num += rate * item["sale_net"]

            total_costs = round(total_piece_cost + shipping + bank_fee + other_adj, 2)
            op_profit = round(base_sale - total_costs, 2)
            final_profit = round(op_profit - total_commission, 2)

            order.gem_real_cost_mxn = round(total_piece_cost, 2)
            order.gem_bank_fee_mxn = bank_fee
            order.gem_net_profit_mxn = op_profit
            order.gem_net_margin_pct = round((op_profit / base_sale * 100.0), 2) if base_sale > 0 else 0.0
            order.gem_commission_rate_pct = round((weighted_rate_num / base_sale), 2) if base_sale > 0 else 0.0
            order.gem_seller_commission_mxn = round(total_commission, 2)
            order.gem_final_net_profit_mxn = final_profit
            order.gem_final_net_margin_pct = round((final_profit / base_sale * 100.0), 2) if base_sale > 0 else 0.0

            posted_invs = order.invoice_ids.sudo().filtered(lambda m: m.state == "posted" and m.move_type == "out_invoice")
            paid = sum(max(0.0, (m.amount_total or 0.0) - (m.amount_residual or 0.0)) for m in posted_invs)
            order.gem_paid_amount_mxn = round(paid, 2)

            # Eligibility: 100% paid + outgoing delivery done (Ticket 01677)
            fully_paid = bool(order.amount_total > 0 and paid >= (order.amount_total - 0.5))
            delivered = bool(order.picking_ids.sudo().filtered(lambda p: p.picking_type_code == "outgoing" and p.state == "done"))
            if order.gem_commission_move_id and order.gem_commission_move_id.state == "posted":
                order.gem_commission_eligibility = "posted"
            elif fully_paid and delivered:
                order.gem_commission_eligibility = "provisional" if has_provisional_fx else "eligible"
            else:
                order.gem_commission_eligibility = "not_eligible"

    def action_post_commission_journal_entry(self):
        """Ticket 01677: Generate accounting journal entry for seller commission accrual & bank fee."""
        self.ensure_one()
        if self.gem_commission_move_id and self.gem_commission_move_id.state == "posted":
            raise UserError(_("Esta orden ya tiene su póliza de comisiones contabilizada (%s).") % self.gem_commission_move_id.name)
        if self.gem_commission_eligibility not in ("eligible", "provisional"):
            raise UserError(_("La orden %s aún no es elegible para comisión (requiere liquidación total y entrega confirmada).") % self.name)
        if self.gem_seller_commission_mxn <= 0:
            raise UserError(_("El monto de comisión a vendedora es $0.00; no se requiere póliza."))

        comp = self.company_id.sudo()
        Account = self.env["account.account"].with_company(comp).sudo()
        exp_acc = comp.comm_sales_expense_account_id or Account.search([("code", "=like", "601.74%")], limit=1)
        pay_acc = comp.comm_sales_payable_account_id or Account.search([("code", "=like", "205.06%")], limit=1)
        if not exp_acc or not pay_acc:
            raise UserError(_("Configura las cuentas SAT de Gasto de Comisiones (601.74) y Provisión por Pagar (205.06) en la empresa %s.") % comp.name)

        journal = self.env["account.journal"].sudo().search([("company_id", "=", comp.id), ("type", "=", "general")], limit=1)
        if not journal:
            raise UserError(_("No se encontró un diario de Operaciones Varias en %s.") % comp.name)

        amt = round(self.gem_seller_commission_mxn, 2)
        seller_partner = self.user_id.partner_id if self.user_id else False
        mv = self.env["account.move"].with_company(comp).sudo().create({
            "move_type": "entry",
            "date": fields.Date.context_today(self),
            "journal_id": journal.id,
            "ref": f"Comisión Vendedora {self.name} ({self.user_id.name or ''})",
            "line_ids": [
                (0, 0, {
                    "account_id": exp_acc.id,
                    "partner_id": seller_partner.id if seller_partner else False,
                    "name": f"Comisión sobre margen {self.name} ({self.gem_commission_rate_pct:.1f}%)",
                    "debit": amt,
                    "credit": 0.0,
                }),
                (0, 0, {
                    "account_id": pay_acc.id,
                    "partner_id": seller_partner.id if seller_partner else False,
                    "name": f"Provisión comisión por pagar {self.name}",
                    "debit": 0.0,
                    "credit": amt,
                }),
            ],
        })
        mv.action_post()
        self.write({"gem_commission_move_id": mv.id})
        self.message_post(body=_("📒 Póliza de provisión de comisión contabilizada: <b>%s</b> ($%s MXN).") % (mv.name, f"{amt:,.2f}"))
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": mv.id,
            "view_mode": "form",
        }
