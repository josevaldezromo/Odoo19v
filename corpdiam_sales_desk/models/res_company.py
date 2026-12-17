# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    desk_enabled = fields.Boolean(
        string='Mis ventas',
        help='«Nueva venta» en 2 minutos, ficha de cliente, búsqueda por teléfono, pagos con comprobante que confirma '
             'Finanzas y etapas de la venta que se mueven solas. Apagado: Ventas como antes.')
    desk_release_percent = fields.Float(
        string='Pago para liberar (%)', default=70.0,
        help='Con este porcentaje de la venta en pagos confirmados por Finanzas, la venta pasa a «Pago liberado» y se '
             'manda sola al área que le toca (stock, compras o taller).')
    desk_finance_gate_sync = fields.Boolean(
        string='Confirmar pagos autoriza en Finanzas',
        help='Encendido: cuando Finanzas confirma pagos aquí, se marca sola la autorización de compra (con el % de '
             'arriba) y la de entrega (con el 100 %, o con el % si es de stock) en la compuerta de Finanzas que exista. '
             'Apagado: la compuerta sigue igual que hoy y Finanzas la autoriza por su lado.')
    desk_purchase_user_id = fields.Many2one(
        'res.users', string='Compras (pedidos de clientes)',
        help='Quien compra las piezas de los pedidos de clientes (Andrea). Recibe la solicitud de compra y el aviso.')
    desk_purchase_partner_id = fields.Many2one(
        'res.partner', string='Proveedor por omisión',
        help='Proveedor con el que nace la solicitud de compra de un pedido (Compras lo cambia si es otro).')


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        # El botón «Nueva venta» de arriba solo sale en las empresas con «Mis ventas» encendido.
        info = super().session_info()
        if self.env.user._is_internal():
            user = self.env.user
            info['corpdiam_desk_company_ids'] = user.company_ids.filtered(
                lambda c: c.desk_enabled and user._corpdiam_feature_on('sales_desk', c)).ids
        return info
