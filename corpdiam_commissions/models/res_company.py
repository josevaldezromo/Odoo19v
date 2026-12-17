from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    commissions_enabled = fields.Boolean(
        string="Habilitar Motor de Comisiones por Margen Neto",
        groups="base.group_system",
        default=False,
        help="Activa el cálculo automático de comisiones por margen neto y reversiones por nota de crédito para esta empresa.",
    )
    commissions_bank_tax_rate = fields.Float(
        string="Tasa de IVA para comisiones bancarias (%)",
        groups="base.group_system",
        default=16.0,
        help="Porcentaje de IVA aplicado sobre la comisión bancaria cuando la regla del diario tiene marcado 'Aplica IVA'.",
    )
