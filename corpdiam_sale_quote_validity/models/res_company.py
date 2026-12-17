# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

DEFAULT_LEGEND = (
    'Precio sujeto a la cotización del oro y del diamante. Esta cotización es válida por '
    '{horas} horas, hasta el {vence}. Después de esa fecha el precio se debe volver a calcular.'
)


class ResCompany(models.Model):
    _inherit = 'res.company'

    quote_validity_hours = fields.Integer(
        string='Vigencia de cotizaciones (horas)', default=24,
        help='Horas que se respeta el precio de una cotización. 0 = sin vigencia por horas.')
    quote_validity_legend = fields.Text(
        string='Leyenda de vigencia', default=DEFAULT_LEGEND, translate=True,
        help='Se imprime en la cotización. {horas} se cambia por las horas de vigencia y '
             '{vence} por la fecha y hora en que vence.')
