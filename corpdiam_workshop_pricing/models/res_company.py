# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

DEFAULT_POLICY = ('La presente cotización será aplicable exclusivamente a las especificaciones técnicas, '
                  'características, materiales y dimensiones descritas en este documento. Cualquier modificación '
                  'a las condiciones originalmente cotizadas invalidará el importe establecido y estará sujeta a '
                  'una nueva evaluación de costos y emisión de una cotización actualizada.')
DEFAULT_VALIDITY = ('Los precios establecidos están sujetos a las fluctuaciones del mercado del oro y serán válidos '
                    'únicamente durante el día de emisión de la presente cotización.')


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_price_sheet_enabled = fields.Boolean(
        string='Hoja de cotización (como el Excel)', default=False,
        help='Empresa Taller: la pestaña de precio de cada solicitud se ve como la hoja de Excel, con los '
             'renglones fijos precargados. Apagada, vuelve la pestaña de materiales anterior.')
    workshop_gold_price = fields.Float(
        string='Precio del oro ($/g)', digits='Product Price',
        help='Se precarga en cada cotización nueva. Se actualiza solo con el último precio que Taller usa en una hoja.')
    workshop_gold_price_date = fields.Date(string='Precio del oro del día')
    workshop_quote_delivery_time = fields.Char(string='Tiempo de entrega (de entrada)', default='3-4 semanas')
    workshop_quote_policy = fields.Text(string='Políticas de cotización', default=DEFAULT_POLICY)
    workshop_quote_validity = fields.Text(string='Vigencia y precio del oro', default=DEFAULT_VALIDITY)
    workshop_external_quote_enabled = fields.Boolean(
        string='Cotizador para clientes externos', default=False,
        help='Empresa Taller: Taller cotiza directo a clientes externos (mayoristas como Lorenza) con el mismo '
             '«+ Fabricación», la hoja de precio, el PDF y WhatsApp.')
    workshop_history_print_enabled = fields.Boolean(
        string='Histórico de Taller (como el Excel)', default=True,
        help='Folios > Taller > Histórico: lista con las columnas del Excel de Taller e impresión de los '
             'folios elegidos, con columnas de costo a elegir (solo para quien pone precios).')
