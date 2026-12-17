# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models

from .stock_lot import SHAPE_TO_CUT


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    def _workshop_envelope_move(self, items, note=False):
        self._workshop_vault_release(items)
        return super()._workshop_envelope_move(items, note=note)

    def _workshop_vault_release(self, items):
        """La venta del Catálogo aparta la piedra en su entrega a la clienta. Si esa misma piedra entra al
        sobre de la pieza de esa venta, ya no se entrega suelta: se cancela esa salida y el renglón queda
        «montado en la pieza» (cuenta como entregado al entregar la pieza)."""
        self.ensure_one()
        if not self.company_id.workshop_vault_enabled:
            return
        order = self.sudo()._workshop_request().sale_order_id
        lots = [lot.id for _product, lot, _qty in items if lot]
        if not (order and lots):
            return
        order._workshop_vault_mount(lots)

    def write(self, vals):
        res = super().write(vals)
        if vals.get('stage_id'):
            # «Entregado»: la pieza llegó a la clienta y con ella sus piedras montadas.
            for folio in self.filtered(lambda f: f.stage_id.is_final and f.company_id.workshop_vault_enabled):
                order = folio.sudo()._workshop_request().sale_order_id
                if order:
                    order._workshop_vault_mounted_delivered()
        return res


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    def _workshop_vault_envelope_lines(self):
        """Piedras del Catálogo vendidas en el pedido que todavía no entran a ningún sobre de ese pedido."""
        self.ensure_one()
        request = self.sudo()
        company = request.company_id
        order = request.sale_order_id
        if not (order and company.workshop_vault_enabled):
            return []
        folios = order.workshop_request_ids.folio_id
        given = set(self.env['folio.material.balance'].sudo().search(
            [('folio_id', 'in', folios.ids), ('qty_in', '>', 0)]).mapped('lot_id'))
        lines = []
        for sale_line in order.order_line.filtered('gem_lot_id'):
            lot = sale_line.gem_lot_id
            if lot.id in given or lot.gem_kind == 'jewelry' or lot.company_id not in (company, company.browse()):
                continue
            serial = lot.product_id.tracking == 'serial'
            lines.append({
                'product_id': lot.product_id.id,
                'lot_id': lot.id,
                'quantity': 1.0 if serial else sale_line.product_uom_qty,
                'stone_cut': lot.stone_cut or SHAPE_TO_CUT.get(lot.gem_shape) or False,
            })
        return lines
