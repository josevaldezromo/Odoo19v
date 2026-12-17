from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CorpdiamBankCommission(models.Model):
    _name = "corpdiam.bank.commission"
    _description = "Comisión Bancaria por Diario"
    _order = "name, id"

    name = fields.Char(string="Nombre", required=True)
    journal_id = fields.Many2one(
        "account.journal",
        string="Diario Contable",
        required=True,
        ondelete="restrict",
        domain="[('type', 'in', ('bank', 'cash', 'credit'))]",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        related="journal_id.company_id",
        store=True,
        readonly=True,
    )
    apply_tax = fields.Boolean(
        string="Aplica IVA (+16%)",
        default=False,
        help="Si está activo, suma el IVA configurado en la empresa (16% por defecto) sobre la comisión bancaria.",
    )
    fee_pct = fields.Float(
        string="Comisión (%)",
        digits=(16, 4),
        default=0.0,
        help="Porcentaje cobrado por el banco/terminal sobre el monto cobrado.",
    )
    usd_currency_id = fields.Many2one(
        "res.currency",
        string="Moneda USD",
        default=lambda self: self.env.ref("base.USD", raise_if_not_found=False),
        readonly=True,
    )
    fixed_fee_usd = fields.Monetary(
        string="Monto Fijo (USD)",
        currency_field="usd_currency_id",
        default=0.0,
        help="Monto fijo en USD (convertido a moneda de la factura) cuando no aplica porcentaje.",
    )
    active = fields.Boolean(string="Activo", default=True)

    @api.constrains("fee_pct", "fixed_fee_usd")
    def _check_non_negative_fees(self):
        for rec in self:
            if rec.fee_pct < 0.0:
                raise ValidationError(_("El porcentaje de comisión bancaria no puede ser negativo."))
            if rec.fixed_fee_usd < 0.0:
                raise ValidationError(_("El monto fijo en USD no puede ser negativo."))

    def _compute_line_bank_fee(self, move, paid_amount_in_move_currency, line_share):
        """Calculate proportional bank fee for an invoice line in move's currency."""
        self.ensure_one()
        if line_share <= 0.0:
            return 0.0

        company = move.company_id.sudo()
        tax_rate = company.commissions_bank_tax_rate
        if tax_rate is False or tax_rate is None:
            tax_rate = 16.0
        tax_multiplier = (1.0 + (tax_rate / 100.0)) if self.apply_tax else 1.0

        fee = 0.0
        if self.fee_pct:
            paid_line = paid_amount_in_move_currency * line_share
            fee += paid_line * (self.fee_pct / 100.0) * tax_multiplier
        elif self.fixed_fee_usd:
            usd = self.usd_currency_id or self.env.ref("base.USD", raise_if_not_found=False)
            conv_date = move.invoice_date or move.date or fields.Date.context_today(move)
            if usd and move.currency_id:
                fixed_converted = usd._convert(
                    self.fixed_fee_usd,
                    move.currency_id,
                    company,
                    conv_date,
                )
            else:
                fixed_converted = self.fixed_fee_usd
            fee += (fixed_converted * line_share) * tax_multiplier
        return fee
