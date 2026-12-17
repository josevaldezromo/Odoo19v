# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    workshop_mounted = fields.Boolean(
        string='Va montada en la pieza', copy=False, readonly=True,
        help='La piedra del Catálogo entró al sobre de Taller: ya no se entrega suelta. Cuenta como entregada '
             'cuando se entrega la pieza.')

    @api.depends('workshop_mounted')
    def _compute_qty_delivered_method(self):
        super()._compute_qty_delivered_method()
        for line in self.filtered('workshop_mounted'):
            line.qty_delivered_method = 'manual'


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _workshop_vault_mount(self, lots):
        """Las piedras del pedido que entran al sobre ya no se entregan sueltas: se cancela su salida
        (con los pasos previos, si el almacén usa varios) y el renglón queda «montado en la pieza»."""
        self.ensure_one()
        lines = self.sudo().order_line.filtered(
            lambda l: l.gem_lot_id.id in lots and not l.workshop_mounted
            and l.product_uom_id.compare(l.qty_delivered, l.product_uom_qty) < 0)
        if not lines:
            return
        pending = lambda m: m.state not in ('done', 'cancel')  # noqa: E731
        moves = todo = lines.move_ids.filtered(pending)
        while todo:
            todo = todo.move_orig_ids.filtered(pending) - moves
            moves |= todo
        if moves:
            moves._do_unreserve()
            moves._action_cancel()
        lines.write({'workshop_mounted': True})

    def _workshop_vault_mounted_delivered(self):
        """La pieza ya se entregó: sus piedras montadas cuentan como entregadas y salen del Catálogo como vendidas."""
        for order in self.sudo():
            lines = order.order_line.filtered(
                lambda l: l.workshop_mounted and l.product_uom_id.compare(l.qty_delivered, l.product_uom_qty) < 0)
            for line in lines:
                line.qty_delivered = line.product_uom_qty
                lot = line.gem_lot_id
                if not lot or lot.gem_kind == 'melee' or lot.gem_state == 'sold':
                    continue
                lot.write({
                    'gem_state': 'sold',
                    'gem_sold_sale_id': order.id,
                    'gem_sold_date': fields.Datetime.now(),
                    'gem_sold_price_mxn': line.price_unit or lot.gem_price_oro or 0.0,
                    'gem_reserved_sale_id': False,
                })
                lot.message_post(body=_('Vendida: se entregó montada en la pieza de la orden %s.', order.name))


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def _action_done(self):
        res = super()._action_done()
        for picking in self.filtered(lambda p: p.state == 'done' and p.picking_type_code == 'outgoing' and p.sale_id):
            # Sale la pieza (un renglón que no es piedra montada) → sus piedras montadas quedan entregadas.
            if picking.move_ids.filtered(
                    lambda m: m.state == 'done' and m.sale_line_id and not m.sale_line_id.workshop_mounted):
                picking.sale_id._workshop_vault_mounted_delivered()
        return res
