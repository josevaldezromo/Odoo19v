from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class CorpdiamSaleCommission(models.Model):
    _name = "corpdiam.sale.commission"
    _description = "Comisión de Venta por Línea"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(string="Referencia", required=True, tracking=True)
    sale_line_id = fields.Many2one(
        "sale.order.line",
        string="Línea de Venta",
        required=True,
        ondelete="restrict",
        index=True,
    )
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta",
        related="sale_line_id.order_id",
        store=True,
        readonly=True,
    )
    product_id = fields.Many2one(
        "product.product",
        string="Producto",
        related="sale_line_id.product_id",
        store=True,
        readonly=True,
    )
    categ_id = fields.Many2one(
        "product.category",
        string="Categoría",
        related="sale_line_id.product_id.categ_id",
        store=True,
        readonly=True,
    )
    salesperson_id = fields.Many2one(
        "res.users",
        string="Vendedor",
        required=True,
        index=True,
        tracking=True,
        ondelete="restrict",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        index=True,
        default=lambda self: self.env.company,
        ondelete="restrict",
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="Moneda",
        compute="_compute_currency_id",
        store=True,
        readonly=False,
    )
    invoice_id = fields.Many2one(
        "account.move",
        string="Factura / Nota de Crédito",
        required=True,
        index=True,
        ondelete="restrict",
    )
    bracket_id = fields.Many2one(
        "corpdiam.commission.bracket",
        string="Tramo Aplicado",
        ondelete="set null",
        groups="corpdiam_commissions.group_commissions_finance",
    )
    gross_margin = fields.Monetary(
        string="Margen Bruto",
        currency_field="currency_id",
        default=0.0,
    )
    bank_fee = fields.Monetary(
        string="Comisión Bancaria",
        currency_field="currency_id",
        default=0.0,
    )
    net_margin = fields.Monetary(
        string="Margen Neto",
        currency_field="currency_id",
        default=0.0,
    )
    applied_rate_pct = fields.Float(
        string="Tasa Aplicada (%)",
        digits=(16, 4),
        default=0.0,
    )
    commission_amount = fields.Monetary(
        string="Comisión Vendedor",
        currency_field="currency_id",
        default=0.0,
        tracking=True,
    )
    commission_type = fields.Selection(
        [
            ("commission", "Comisión"),
            ("refund", "Devolución"),
        ],
        string="Tipo",
        required=True,
        default="commission",
        index=True,
    )
    state = fields.Selection(
        [
            ("calculated", "Calculada"),
            ("approved", "Aprobada"),
            ("paid", "Pagada"),
            ("cancelled_refund", "Anulada por Devolución"),
        ],
        string="Estado",
        required=True,
        default="calculated",
        index=True,
        tracking=True,
    )
    related_commission_id = fields.Many2one(
        "corpdiam.sale.commission",
        string="Comisión Original",
        ondelete="set null",
        index=True,
    )
    refund_commission_ids = fields.One2many(
        "corpdiam.sale.commission",
        "related_commission_id",
        string="Devoluciones Relacionadas",
    )
    date = fields.Date(
        string="Fecha",
        required=True,
        index=True,
        default=fields.Date.context_today,
    )
    refund_ratio = fields.Float(
        string="Proporción Devuelta",
        digits=(16, 6),
        default=0.0,
        copy=False,
    )

    @api.depends("invoice_id.currency_id", "sale_line_id.currency_id", "company_id.currency_id")
    def _compute_currency_id(self):
        for rec in self:
            rec.currency_id = (
                rec.invoice_id.currency_id
                or rec.sale_line_id.currency_id
                or rec.company_id.currency_id
            )

    def _check_finance_access(self):
        if not self.env.is_superuser() and not self.env.user.has_group(
            "corpdiam_commissions.group_commissions_finance"
        ):
            raise AccessError(
                _("Solo usuarios del grupo Finanzas o Administrador de Comisiones pueden realizar esta acción.")
            )

    def action_approve(self):
        """Approve selected calculated commissions."""
        self._check_finance_access()
        to_approve = self.filtered(lambda r: r.state == "calculated")
        if to_approve:
            to_approve.write({"state": "approved"})
        return True

    def action_mark_paid(self):
        """Mark calculated or approved commissions as paid."""
        self._check_finance_access()
        to_pay = self.filtered(lambda r: r.state in ("calculated", "approved"))
        if to_pay:
            to_pay.write({"state": "paid"})
        return True

    # ------------------------------------------------------------------
    # Transactional calculation engine (Sections 8.4.2, A.8, A.9, A.10)
    # ------------------------------------------------------------------

    @api.model
    def _is_sale_line_delivered(self, sale_line):
        """Return True when the sale line has active outgoing stock moves and all of them are done."""
        delivery_moves = sale_line.move_ids.filtered(
            lambda m: m.state != "cancel" and m.location_id.usage != "customer"
        )
        return bool(delivery_moves) and all(m.state == "done" for m in delivery_moves)

    @api.model
    def _get_salesperson_job(self, salesperson, company):
        """Resolve hr.job for salesperson within the invoice company."""
        if not salesperson:
            return self.env["hr.job"]
        employee = salesperson.with_company(company).employee_id
        if not employee:
            employee = self.env["hr.employee"].sudo().search(
                [("user_id", "=", salesperson.id), ("company_id", "=", company.id)],
                limit=1,
            )
        if not employee:
            employee = salesperson.sudo().employee_ids[:1]
        return employee.job_id

    @api.model
    def _get_invoice_journal_payments(self, move):
        """Return list of (account.journal, amount_in_move_currency) for reconciled payments."""
        entries = []
        seen_payment_ids = set()
        company_currency = move.company_id.currency_id
        conv_date = move.invoice_date or move.date or fields.Date.context_today(move)

        receivable_lines = move.line_ids.filtered(
            lambda l: l.account_type in ("asset_receivable", "liability_payable")
        )
        partials = receivable_lines.matched_credit_ids | receivable_lines.matched_debit_ids
        for partial in partials:
            is_debit_side = partial.debit_move_id.move_id == move
            counterpart_line = partial.credit_move_id if is_debit_side else partial.debit_move_id
            counterpart_move = counterpart_line.move_id

            payment = counterpart_move.origin_payment_id
            if not payment:
                payment = self.env["account.payment"].sudo().search(
                    [("move_id", "=", counterpart_move.id)],
                    limit=1,
                )

            journal = False
            if payment:
                journal = payment.journal_id
                seen_payment_ids.add(payment.id)
            elif counterpart_move.statement_line_id:
                journal = counterpart_move.statement_line_id.journal_id

            if not journal:
                continue

            amt = partial.debit_amount_currency if is_debit_side else partial.credit_amount_currency
            src_curr = partial.debit_currency_id if is_debit_side else partial.credit_currency_id
            if src_curr and src_curr != move.currency_id:
                amt = company_currency._convert(partial.amount, move.currency_id, move.company_id, conv_date)
            entries.append((journal, amt))

        for payment in move.matched_payment_ids.filtered(
            lambda p: p.id not in seen_payment_ids and p.state in ("in_process", "paid")
        ):
            amt = payment.amount
            if payment.currency_id != move.currency_id:
                amt = payment.currency_id._convert(
                    amt,
                    move.currency_id,
                    move.company_id,
                    payment.date or conv_date,
                )
            entries.append((payment.journal_id, amt))

        return entries

    @api.model
    def _compute_line_amounts(self, move, sale_line):
        """Return (price_subtotal, total_cost) for sale_line in move's currency."""
        company = move.company_id.sudo()
        conv_date = move.invoice_date or move.date or fields.Date.context_today(move)
        sol_currency = sale_line.currency_id or company.currency_id

        price = sale_line.price_subtotal
        if sol_currency != move.currency_id:
            price = sol_currency._convert(price, move.currency_id, company, conv_date)

        purchase_price = getattr(sale_line, "purchase_price", 0.0) or 0.0
        if purchase_price:
            unit_cost = purchase_price
            cost_currency = sol_currency
        else:
            unit_cost = sale_line.product_id.with_company(company).standard_price
            cost_currency = sale_line.product_id.with_company(company).cost_currency_id or company.currency_id

        total_cost = unit_cost * sale_line.product_uom_qty
        if cost_currency != move.currency_id:
            total_cost = cost_currency._convert(total_cost, move.currency_id, company, conv_date)
        return price, total_cost

    @api.model
    def _create_commissions_for_paid_invoices(self, invoices):
        """Calculate and create commissions for paid customer invoices with completed deliveries."""
        Bracket = self.env["corpdiam.commission.bracket"].sudo()
        BankCommission = self.env["corpdiam.bank.commission"].sudo()

        for move in invoices.sudo():
            company = move.company_id.sudo()
            if (
                not company.commissions_enabled
                or move.state != "posted"
                or move.move_type != "out_invoice"
                or move.payment_state != "paid"
            ):
                continue

            journal_payments = self._get_invoice_journal_payments(move)
            bank_rules_by_journal = {}
            for journal, _amt in journal_payments:
                if journal.id not in bank_rules_by_journal:
                    bank_rules_by_journal[journal.id] = BankCommission.search(
                        [("journal_id", "=", journal.id)],
                        limit=1,
                    )

            currency = move.currency_id or company.currency_id
            commission_date = move.invoice_date or move.date or fields.Date.context_today(move)

            for inv_line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
                sol = inv_line.sale_line_ids[:1]
                if not sol or sol.is_downpayment:
                    continue

                if self.sudo().search_count(
                    [
                        ("sale_line_id", "=", sol.id),
                        ("commission_type", "=", "commission"),
                    ]
                ):
                    continue

                if not self._is_sale_line_delivered(sol):
                    continue

                price, total_cost = self._compute_line_amounts(move, sol)
                gross_margin = price - total_cost

                line_share = (price / move.amount_untaxed) if move.amount_untaxed else 0.0
                bank_fee = 0.0
                for journal, paid_amt in journal_payments:
                    bank_rule = bank_rules_by_journal.get(journal.id)
                    if bank_rule:
                        bank_fee += bank_rule._compute_line_bank_fee(move, paid_amt, line_share)

                net_margin = gross_margin - bank_fee

                salesperson = sol.order_id.user_id or move.invoice_user_id or move.user_id
                if not salesperson:
                    continue

                bracket = self.env["corpdiam.commission.bracket"]
                rate_pct = 0.0
                commission_amount = 0.0
                if net_margin > 0.0 and price > 0.0:
                    net_margin_pct = (net_margin / price) * 100.0
                    job = self._get_salesperson_job(salesperson, company)
                    bracket = Bracket._find_matching_bracket(
                        company,
                        job,
                        sol.product_id.categ_id,
                        net_margin_pct,
                    )
                    rate_pct = bracket.rate_pct if bracket else 0.0
                    commission_amount = net_margin * (rate_pct / 100.0)

                self.sudo().create(
                    {
                        "name": f"{sol.order_id.name} - {sol.product_id.display_name}",
                        "sale_line_id": sol.id,
                        "salesperson_id": salesperson.id,
                        "company_id": company.id,
                        "currency_id": currency.id,
                        "invoice_id": move.id,
                        "bracket_id": bracket.id if bracket else False,
                        "gross_margin": currency.round(gross_margin),
                        "bank_fee": currency.round(bank_fee),
                        "net_margin": currency.round(net_margin),
                        "applied_rate_pct": rate_pct,
                        "commission_amount": currency.round(commission_amount),
                        "commission_type": "commission",
                        "state": "calculated",
                        "date": commission_date,
                    }
                )

    @api.model
    def _resolve_refund_sale_line(self, move, inv_line):
        """Find the sale.order.line linked to a credit note line (direct or via reversed invoice)."""
        sol = inv_line.sale_line_ids[:1]
        if sol:
            return sol
        if move.reversed_entry_id and inv_line.product_id:
            candidate_sols = move.reversed_entry_id.invoice_line_ids.filtered(
                lambda l: l.product_id == inv_line.product_id and l.sale_line_ids
            ).mapped("sale_line_ids")
            if len(candidate_sols) == 1:
                return candidate_sols
        return self.env["sale.order.line"]

    @api.model
    def _compute_refund_ratios(self, move, inv_line, sale_line, original_commission):
        """Compute (current_ratio, cumulative_ratio) capped to avoid over-reversing."""
        qty_returned = abs(inv_line.quantity)
        if (
            inv_line.product_uom_id
            and sale_line.product_uom_id
            and inv_line.product_uom_id != sale_line.product_uom_id
        ):
            qty_returned = inv_line.product_uom_id._compute_quantity(qty_returned, sale_line.product_uom_id)

        qty_original = sale_line.product_uom_qty or 1.0
        if qty_returned < qty_original - 1e-6:
            current_ratio = qty_returned / qty_original
        elif sale_line.price_subtotal and abs(inv_line.price_subtotal) < abs(sale_line.price_subtotal) - 0.01:
            current_ratio = abs(inv_line.price_subtotal) / abs(sale_line.price_subtotal)
        else:
            current_ratio = qty_returned / qty_original

        existing_refunds = self.sudo().search(
            [
                ("related_commission_id", "=", original_commission.id),
                ("commission_type", "=", "refund"),
            ]
        )
        already_ratio = sum(refund.refund_ratio for refund in existing_refunds)

        remaining_ratio = max(0.0, 1.0 - already_ratio)
        applied_ratio = min(current_ratio, remaining_ratio)
        cumulative_ratio = min(already_ratio + applied_ratio, 1.0)
        return applied_ratio, cumulative_ratio

    @api.model
    def _create_refunds_for_credit_notes(self, credit_notes):
        """Generate proportional negative commission reversals for posted customer credit notes."""
        for move in credit_notes.sudo():
            company = move.company_id.sudo()
            if (
                not company.commissions_enabled
                or move.state != "posted"
                or move.move_type != "out_refund"
            ):
                continue

            refund_date = move.invoice_date or move.date or fields.Date.context_today(move)

            for inv_line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
                sol = self._resolve_refund_sale_line(move, inv_line)
                if not sol or sol.is_downpayment:
                    continue

                original = self.sudo().search(
                    [
                        ("sale_line_id", "=", sol.id),
                        ("commission_type", "=", "commission"),
                    ],
                    limit=1,
                )
                if not original:
                    continue

                already_for_move = self.sudo().search_count(
                    [
                        ("related_commission_id", "=", original.id),
                        ("invoice_id", "=", move.id),
                        ("commission_type", "=", "refund"),
                    ]
                )
                if already_for_move:
                    continue

                ratio, cumulative_ratio = self._compute_refund_ratios(move, inv_line, sol, original)
                if ratio <= 0.0:
                    continue

                currency = original.currency_id or move.currency_id or company.currency_id
                self.sudo().create(
                    {
                        "name": _("Devolución - %s") % original.name,
                        "sale_line_id": sol.id,
                        "salesperson_id": original.salesperson_id.id,
                        "company_id": original.company_id.id,
                        "currency_id": currency.id,
                        "invoice_id": move.id,
                        "bracket_id": original.bracket_id.id if original.bracket_id else False,
                        "gross_margin": currency.round(-original.gross_margin * ratio),
                        "bank_fee": 0.0,
                        "net_margin": currency.round(-original.net_margin * ratio),
                        "applied_rate_pct": original.applied_rate_pct,
                        "commission_amount": currency.round(-original.commission_amount * ratio),
                        "commission_type": "refund",
                        "state": "approved",
                        "related_commission_id": original.id,
                        "refund_ratio": ratio,
                        "date": refund_date,
                    }
                )
                if cumulative_ratio >= 1.0 - 1e-6:
                    original.write({"state": "cancelled_refund"})
