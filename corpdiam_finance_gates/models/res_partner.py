from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    finance_gates_exempt = fields.Boolean(
        string="Exento de compuertas financieras (Crédito/Confianza)",
        default=False,
        copy=False,
        tracking=True,
        help="Si está activo, las ventas de este cliente quedan exentas de bloqueos de compra y entrega "
             "(clientes con línea de crédito o confianza autorizada por Finanzas).",
    )
    finance_gates_exempt_note = fields.Char(
        string="Motivo / Límite de exención",
        copy=False,
        help="Referencia interna de por qué este cliente está exento de compuertas financieras.",
    )
