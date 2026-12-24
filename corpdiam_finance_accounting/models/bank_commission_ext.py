from odoo import _, api, fields, models


class CorpdiamBankCommissionExt(models.Model):
    _inherit = "corpdiam.bank.commission"

    has_iva = fields.Boolean(
        string="Ruta con IVA",
        default=False,
        help="Indica si esta ruta bancaria causa IVA (según tabla de Comisiones Bancarias CORPDIAM).",
    )
    outbound_fee_pct = fields.Float(
        string="Comisión Egreso (%)",
        digits=(16, 4),
        default=0.0,
        help="Porcentaje de comisión bancaria en egresos/pagos.",
    )
    outbound_fixed_fee_usd = fields.Monetary(
        string="Flat USD Egreso",
        currency_field="usd_currency_id",
        default=0.0,
        help="Comisión fija en USD por transferencia/egreso.",
    )
    expense_account_id = fields.Many2one(
        "account.account",
        string="Cuenta Gasto Comisiones",
        help="Cuenta SAT de gasto bancario (ej. 701.10.001 Comisiones bancarias).",
    )

    def compute_fee_mxn(self, amount_mxn, direction="inbound", fx_rate=None, conv_date=None):
        """Calculate bank commission in MXN. Percentage already includes IVA per CORPDIAM policy."""
        self.ensure_one()
        company = self.company_id.sudo() or self.env.company.sudo()
        pct = self.fee_pct if direction == "inbound" else self.outbound_fee_pct
        flat_usd = self.fixed_fee_usd if direction == "inbound" else self.outbound_fixed_fee_usd

        fee = 0.0
        if pct and amount_mxn > 0:
            fee += amount_mxn * (pct / 100.0)
        if flat_usd:
            if fx_rate and fx_rate > 0:
                fee += flat_usd * fx_rate
            else:
                usd = self.usd_currency_id or self.env.ref("base.USD", raise_if_not_found=False)
                mxn = company.currency_id
                dt = conv_date or fields.Date.context_today(self)
                if usd and mxn and usd != mxn:
                    fee += usd._convert(flat_usd, mxn, company, dt)
                else:
                    fee += flat_usd
        return round(fee, 2)


class ResCompanyFinanceAccounting(models.Model):
    _inherit = "res.company"

    ic_cxc_financial_account_id = fields.Many2one(
        "account.account",
        string="Cuenta CxC Financiera Intercompañía",
        help="Cuenta SAT para registrar derechos de cobro por pagos realizados por cuenta de otra empresa del grupo (ej. 106.03.001).",
    )
    ic_cxp_financial_account_id = fields.Many2one(
        "account.account",
        string="Cuenta CxP Financiera Intercompañía",
        help="Cuenta SAT para registrar obligaciones por pagos hechos por una empresa hermana (ej. 202.05.001).",
    )
    comm_bank_expense_account_id = fields.Many2one(
        "account.account",
        string="Cuenta Gasto Comisiones Bancarias",
        help="Cuenta SAT para pólizas de comisión bancaria (ej. 701.10.001).",
    )
    comm_sales_expense_account_id = fields.Many2one(
        "account.account",
        string="Cuenta Gasto Comisiones Vendedoras",
        help="Cuenta SAT para devengo de comisiones de vendedoras (ej. 601.74.01).",
    )
    comm_sales_payable_account_id = fields.Many2one(
        "account.account",
        string="Cuenta Provisión Comisiones por Pagar",
        help="Cuenta SAT de pasivo para provisión de comisiones a vendedoras (ej. 205.06.001).",
    )
