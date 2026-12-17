# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _workshop_after_close_confirm(self):
        """Costo cerrado y venta de Taller confirmada: factura en borrador para Administración.
        Si algún concepto se factura «al entregar», no se parte la factura: se avisa."""
        res = super()._workshop_after_close_confirm()
        for order in self.filtered(lambda o: o.state == 'sale'):
            # La pieza va en cero (renglón descriptivo): no frena la factura.
            lines = order.order_line.filtered(lambda l: not l.display_type and l.product_uom_qty and l.price_unit)
            pending = lines.filtered(lambda l: l.product_uom_id.compare(l.qty_to_invoice, l.product_uom_qty) < 0)
            if pending:
                order.message_post(body=_('No se creó la factura: estos conceptos se facturan al entregar y aún no se '
                                          'entregan: %s. Créala desde la venta cuando se entregue, o cambia en el '
                                          'producto la política de facturación a «Cantidades pedidas».',
                                          ', '.join(pending.product_id.mapped('display_name'))))
                continue
            try:
                with self.env.cr.savepoint():
                    moves = order._create_invoices()
            except UserError as error:
                order.message_post(body=_('No se pudo crear la factura: %s', error.args[0]))
                continue
            order.message_post(body=_('Factura %s en borrador para Administración (revisa y publica).',
                                      ', '.join(moves.mapped('display_name'))))
            for request in order.sudo().workshop_source_request_ids:
                request.folio_id.message_post(body=_('Factura de Taller en borrador: %(moves)s (venta %(order)s).',
                                                     moves=', '.join(moves.mapped('display_name')), order=order.name))
        return res


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    workshop_cost_rule_id = fields.Many2one('workshop.cost.rule', string='Regla de costeo', readonly=True,
                                            copy=False, index='btree_not_null', ondelete='set null',
                                            help='Renglón puesto por el costeo automático de Taller (se reemplaza al recalcular).')
