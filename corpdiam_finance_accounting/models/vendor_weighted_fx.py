from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class StockLotOperativeCost(models.Model):
    _inherit = "stock.lot"

    gem_operative_cost_mxn = fields.Float(
        string="Costo Operativo Efectivo (MXN)",
        digits=(12, 2),
        copy=False,
        help="Costo operativo real calculado con el Tipo de Cambio Promedio Ponderado (Ticket 01683) + costos indirectos, sin alterar el asiento contable histórico.",
    )
    gem_operative_fx_rate = fields.Float(
        string="TC Promedio Aplicado",
        digits=(12, 6),
        copy=False,
    )
    gem_fx_cost_status = fields.Selection(
        [
            ("estimated", "Estimado"),
            ("provisional", "Provisional (Pago Parcial)"),
            ("final", "Definitivo (Factura Liquidada)"),
        ],
        string="Estado Costo TC",
        default="estimated",
        copy=False,
    )
    gem_fx_bill_id = fields.Many2one(
        "account.move",
        string="Factura Proveedor (TC 01683)",
        copy=False,
    )


class CorpdiamVendorFxPayment(models.Model):
    _name = "corpdiam.vendor.fx.payment"
    _description = "Pago con Tipo de Cambio Efectivo a Proveedor (01683)"
    _order = "payment_date asc, id asc"

    move_id = fields.Many2one(
        "account.move",
        string="Factura de Proveedor",
        required=True,
        ondelete="cascade",
        index=True,
        domain="[('move_type', '=', 'in_invoice')]",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa Titular",
        related="move_id.company_id",
        store=True,
        readonly=True,
    )
    paying_company_id = fields.Many2one(
        "res.company",
        string="Empresa Pagadora",
        default=lambda self: self.env.company,
        required=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="Moneda Factura",
        related="move_id.currency_id",
        store=True,
        readonly=True,
    )
    company_currency_id = fields.Many2one(
        "res.currency",
        string="Moneda Funcional",
        related="move_id.company_currency_id",
        store=True,
        readonly=True,
    )
    payment_date = fields.Date(
        string="Fecha de Pago",
        required=True,
        default=fields.Date.context_today,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Diario / Banco",
        domain="[('type', 'in', ('bank', 'cash'))]",
    )
    principal_foreign = fields.Monetary(
        string="Principal Aplicado (Moneda Factura)",
        currency_field="currency_id",
        required=True,
    )
    effective_fx_rate = fields.Float(
        string="TC Efectivo (MXN / Divisa)",
        digits=(12, 6),
        required=True,
        help="Tipo de cambio efectivo real al que se compró o liquidó la divisa en este pago.",
    )
    equivalent_mxn = fields.Monetary(
        string="Equivalente Funcional (MXN)",
        currency_field="company_currency_id",
        compute="_compute_equivalent_mxn",
        store=True,
    )
    bank_fee_mxn = fields.Monetary(
        string="Comisión Bancaria Separada (MXN)",
        currency_field="company_currency_id",
        default=0.0,
        help="Separar comisiones bancarias/transferencia del principal para no distorsionar el TC ponderado.",
    )
    reference = fields.Char(string="Referencia / Comprobante")
    state = fields.Selection(
        [
            ("draft", "Borrador"),
            ("confirmed", "Confirmado por Finanzas"),
            ("cancelled", "Cancelado"),
        ],
        string="Estado",
        default="draft",
        required=True,
    )
    confirmed_by_id = fields.Many2one("res.users", string="Confirmado por", readonly=True)
    confirmed_date = fields.Datetime(string="Fecha Confirmación", readonly=True)

    @api.depends("principal_foreign", "effective_fx_rate")
    def _compute_equivalent_mxn(self):
        for rec in self:
            rec.equivalent_mxn = round((rec.principal_foreign or 0.0) * (rec.effective_fx_rate or 0.0), 2)

    @api.constrains("principal_foreign", "effective_fx_rate")
    def _check_positive_values(self):
        for rec in self:
            if rec.principal_foreign <= 0:
                raise ValidationError(_("El principal aplicado debe ser mayor a 0."))
            if rec.effective_fx_rate <= 0:
                raise ValidationError(_("El tipo de cambio efectivo debe ser mayor a 0 (no se permiten tasas nulas o negativas)."))

    def action_confirm(self):
        for rec in self:
            if rec.state == "confirmed":
                continue
            other_confirmed = sum(
                rec.move_id.fx_payment_ids.filtered(lambda p: p.id != rec.id and p.state == "confirmed").mapped("principal_foreign")
            )
            if other_confirmed + rec.principal_foreign > (rec.move_id.amount_total or 0.0) + 0.05:
                raise UserError(
                    _("El total de pagos confirmados ($%s) excede el saldo de la factura %s ($%s).")
                    % (f"{other_confirmed + rec.principal_foreign:,.2f}", rec.move_id.name, f"{rec.move_id.amount_total:,.2f}")
                )
            rec.write({
                "state": "confirmed",
                "confirmed_by_id": self.env.user.id,
                "confirmed_date": fields.Datetime.now(),
            })
            rec.move_id._apply_weighted_fx_to_lots()
        return True

    def action_cancel(self):
        for rec in self:
            rec.write({"state": "cancelled"})
            rec.move_id._apply_weighted_fx_to_lots()
        return True


class AccountMoveWeightedFx(models.Model):
    _inherit = "account.move"

    fx_payment_ids = fields.One2many(
        "corpdiam.vendor.fx.payment",
        "move_id",
        string="Pagos con TC Efectivo (01683)",
    )
    fx_calc_state = fields.Selection(
        [
            ("pending", "Pendiente"),
            ("partial", "Parcial (TC Provisional)"),
            ("liquidated", "Liquidada (TC Definitivo)"),
        ],
        string="Estado TC Ponderado",
        compute="_compute_weighted_fx_summary",
        store=True,
    )
    fx_total_paid_foreign = fields.Monetary(
        string="Principal Pagado (Divisa)",
        currency_field="currency_id",
        compute="_compute_weighted_fx_summary",
        store=True,
    )
    fx_total_paid_mxn = fields.Monetary(
        string="Costo Efectivo Total (MXN)",
        currency_field="company_currency_id",
        compute="_compute_weighted_fx_summary",
        store=True,
    )
    fx_weighted_avg = fields.Float(
        string="TC Promedio Ponderado",
        digits=(12, 6),
        compute="_compute_weighted_fx_summary",
        store=True,
    )
    fx_accounting_cost_mxn = fields.Monetary(
        string="Costo Contable Inicial (MXN)",
        currency_field="company_currency_id",
        compute="_compute_weighted_fx_summary",
        store=True,
    )
    fx_exchange_diff_mxn = fields.Monetary(
        string="Diferencia Cambiaria Operativa (MXN)",
        currency_field="company_currency_id",
        compute="_compute_weighted_fx_summary",
        store=True,
        help="Diferencia entre Costo Efectivo Total (pagos confirmados) y Costo Contable Inicial, sin duplicar en resultados.",
    )
    fx_closed_date = fields.Datetime(string="Fecha Cierre TC Definitivo", copy=False, readonly=True)

    @api.depends(
        "amount_total",
        "amount_total_signed",
        "fx_payment_ids.state",
        "fx_payment_ids.principal_foreign",
        "fx_payment_ids.effective_fx_rate",
        "fx_payment_ids.equivalent_mxn",
    )
    def _compute_weighted_fx_summary(self):
        for mv in self:
            confirmed = mv.fx_payment_ids.filtered(lambda p: p.state == "confirmed")
            tot_for = sum(confirmed.mapped("principal_foreign"))
            tot_mxn = sum(confirmed.mapped("equivalent_mxn"))
            avg_fx = (tot_mxn / tot_for) if tot_for > 0 else 0.0
            acc_mxn = abs(mv.amount_total_signed or 0.0)

            mv.fx_total_paid_foreign = round(tot_for, 2)
            mv.fx_total_paid_mxn = round(tot_mxn, 2)
            mv.fx_weighted_avg = round(avg_fx, 6)
            mv.fx_accounting_cost_mxn = round(acc_mxn, 2)

            if tot_for <= 0:
                mv.fx_calc_state = "pending"
                mv.fx_exchange_diff_mxn = 0.0
            elif mv.amount_total > 0 and tot_for >= (mv.amount_total - 0.05):
                mv.fx_calc_state = "liquidated"
                mv.fx_exchange_diff_mxn = round(tot_mxn - acc_mxn, 2)
            else:
                mv.fx_calc_state = "partial"
                # Proportional accounting cost vs paid MXN
                prop_acc = acc_mxn * (tot_for / mv.amount_total) if mv.amount_total > 0 else 0.0
                mv.fx_exchange_diff_mxn = round(tot_mxn - prop_acc, 2)

    def _apply_weighted_fx_to_lots(self):
        """Apply weighted average FX to linked Vault lots as operative cost without altering closed accounting entries."""
        self.ensure_one()
        if self.move_type != "in_invoice":
            return 0
        self._compute_weighted_fx_summary()
        if self.fx_weighted_avg <= 0:
            return 0

        status = "final" if self.fx_calc_state == "liquidated" else "provisional"
        if status == "final" and not self.fx_closed_date:
            self.sudo().write({"fx_closed_date": fields.Datetime.now()})

        # Resolve linked PO lines and their received Vault lots
        po_lines = self.invoice_line_ids.mapped("purchase_line_id")
        updated_lots = self.env["stock.lot"]
        affected_sales = self.env["sale.order"]

        for inv_line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product" and l.product_id and not l.product_id.landed_cost_ok):
            po_line = inv_line.purchase_line_id
            if not po_line:
                continue
            lots = po_line.move_ids.sudo().mapped("move_line_ids.lot_id").filtered(lambda lt: lt.is_gem_vault)
            if not lots:
                continue
            # Net unit acquisition cost in bill currency
            qty = inv_line.quantity or len(lots) or 1.0
            unit_foreign = (inv_line.price_subtotal or 0.0) / qty
            base_operative_mxn = round(unit_foreign * self.fx_weighted_avg, 2)
            for lt in lots:
                indirect = lt.sudo().gem_indirect_cost_mxn or 0.0
                new_op_cost = round(base_operative_mxn + indirect, 2)
                prev_cost = lt.sudo().gem_operative_cost_mxn or lt.sudo().standard_price or 0.0
                lt.sudo().write({
                    "gem_operative_cost_mxn": new_op_cost,
                    "gem_operative_fx_rate": self.fx_weighted_avg,
                    "gem_fx_cost_status": status,
                    "gem_fx_bill_id": self.id,
                })
                if abs(new_op_cost - prev_cost) > 0.01:
                    lt.sudo().message_post(
                        body=_(
                            "💱 Costo Operativo (Ticket 01683 - %s) actualizado desde factura <b>%s</b>: "
                            "TC promedio <b>%.6f</b> · Costo anterior: $%s → Nuevo costo operativo: <b>$%s MXN</b> "
                            "(incluye indirectos: $%s MXN)."
                        ) % (status.upper(), self.name, self.fx_weighted_avg, f"{prev_cost:,.2f}", f"{new_op_cost:,.2f}", f"{indirect:,.2f}")
                    )
                updated_lots |= lt
                if lt.gem_sold_sale_id:
                    affected_sales |= lt.gem_sold_sale_id
                if lt.gem_reserved_sale_id:
                    affected_sales |= lt.gem_reserved_sale_id

        # Also check sales referencing these lots in order_line
        if updated_lots:
            affected_sales |= self.env["sale.order.line"].sudo().search([("gem_lot_id", "in", updated_lots.ids)]).mapped("order_id")
            if affected_sales:
                affected_sales.sudo()._compute_gem_profit_and_payments()
        return len(updated_lots)

    def action_recalculate_weighted_fx_lots(self):
        self.ensure_one()
        cnt = self._apply_weighted_fx_to_lots()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("TC Promedio Ponderado Aplicado"),
                "message": _("TC: %.6f (%s) · %d folio(s) actualizados y rentabilidad recalculada.") % (
                    self.fx_weighted_avg, self.fx_calc_state, cnt
                ),
                "type": "success",
                "sticky": False,
            },
        }
