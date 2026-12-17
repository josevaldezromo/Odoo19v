# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, models


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._workshop_link_customer_order()
        return orders

    # Puente con Studio: Finanzas ya liga compra y venta con dos campos creados en Studio
    # («Orden de venta de origen» en la compra y «Orden de compra generada» en la venta). Sus
    # acciones automáticas (autorizar la compra con el pago del cliente, aprobaciones, proyectos)
    # leen esos campos, así que los llenamos; los módulos no dependen de ellos: si no existen
    # en la base, esto no hace nada. Único lugar del código que toca campos de Studio.
    STUDIO_SALE_ON_PURCHASE = 'x_studio_orden_de_venta_de_origen'
    STUDIO_PURCHASE_ON_SALE = 'x_studio_orden_de_compra_generada'

    @api.model
    def _workshop_studio_sale_vals(self, customer_order):
        """Valores para crear una compra ligada a la venta del cliente."""
        if self.STUDIO_SALE_ON_PURCHASE in self._fields and customer_order:
            return {self.STUDIO_SALE_ON_PURCHASE: customer_order.id}
        return {}

    def _workshop_studio_link(self, customer_order):
        """Liga esta compra con la venta del cliente en los campos de Studio (si existen)."""
        self.ensure_one()
        self.write(self._workshop_studio_sale_vals(customer_order))
        if self.STUDIO_PURCHASE_ON_SALE in customer_order._fields:
            customer_order[self.STUDIO_PURCHASE_ON_SALE] = self

    def _workshop_link_customer_order(self):
        """La compra a Taller que crea la regla entre empresas (al confirmarse la venta de Taller)
        queda ligada a la venta del cliente, como hacía el botón «SdC Taller»: así siguen
        funcionando las reglas de Finanzas (autorizar la compra con el pago del cliente) y la
        vendedora sigue la compra."""
        if 'auto_sale_order_id' not in self._fields:
            return
        Request = self.env['workshop.quote.request'].sudo()
        for order in self.sudo().filtered('auto_sale_order_id'):
            request = Request.search([('workshop_order_id', '=', order.auto_sale_order_id.id)], limit=1)
            customer_order = request.sale_order_id
            if not customer_order:
                continue
            tokens = (order.origin or '').replace(',', ' ').split()
            if customer_order.name not in tokens:
                order.origin = ' '.join(filter(None, [order.origin, customer_order.name, request.folio_id.code]))
            order._workshop_studio_link(customer_order)
            order.message_subscribe(partner_ids=customer_order.user_id.partner_id.ids)
            order.message_post(body=_('Compra a Taller de la venta %(order)s (folio %(folio)s).',
                                      order=customer_order.name, folio=request.folio_id.code))
            customer_order.message_post(body=_('Compra a Taller generada: %s.', order.name))
