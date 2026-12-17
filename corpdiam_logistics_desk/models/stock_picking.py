# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

ORIGINS = [('taller', 'De Taller'), ('corpdiam', 'De Corpdiam'), ('supplier', 'De proveedores')]


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    logistics_origin = fields.Selection(
        ORIGINS, string='Llega de', compute='_compute_logistics_origin', store=True, index=True,
        group_expand='_read_group_logistics_origin',
        help='Recepciones: Taller (piezas terminadas), Corpdiam (piedras y piezas de Itzel) o proveedores.')

    def _read_group_logistics_origin(self, values, domain):
        return [key for key, _label in ORIGINS]

    @api.depends('partner_id', 'picking_type_id.code', 'company_id')
    def _compute_logistics_origin(self):
        for picking in self:
            if picking.picking_type_id.code != 'incoming' or not picking.company_id:
                picking.logistics_origin = False
            else:
                picking.logistics_origin = picking.company_id._logistics_partner_origin(picking.partner_id)

    @api.model_create_multi
    def create(self, vals_list):
        pickings = super().create(vals_list)
        pickings._logistics_route_receipts()
        return pickings

    def _logistics_route_receipts(self):
        """Lo que llega de Taller o de Corpdiam entra por su propia recepción (y ubicación), no a Existencias."""
        for picking in self.filtered(lambda p: p.logistics_origin in ('taller', 'corpdiam')
                                     and p.state in ('draft', 'confirmed', 'waiting', 'assigned')):
            company = picking.company_id.sudo()
            if not company.logistics_receipts_enabled:
                continue
            kind = picking.logistics_origin
            picking_type = company.logistics_taller_type_id if kind == 'taller' else company.logistics_corpdiam_type_id
            location = (company.logistics_taller_location_id if kind == 'taller'
                        else company.logistics_corpdiam_location_id)
            if not picking_type or not location or picking.picking_type_id == picking_type:
                continue
            picking.sudo().write({'picking_type_id': picking_type.id, 'location_dest_id': location.id})
            picking.sudo().move_ids.filtered(lambda m: m.state not in ('done', 'cancel')).write(
                {'location_dest_id': location.id, 'picking_type_id': picking_type.id})
            picking.sudo().move_line_ids.filtered(lambda l: l.state not in ('done', 'cancel')).write(
                {'location_dest_id': location.id})
