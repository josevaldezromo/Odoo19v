# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WorkshopClientPriceWizard(models.TransientModel):
    """La vendedora pone el precio para su cliente de cada pieza que Taller ya cotizó: ve el
    precio de Taller y, mientras escribe, cuánto gana y si queda abajo del precio de Taller."""
    _name = 'workshop.client.price.wizard'
    _description = 'Precio para el cliente'

    order_id = fields.Many2one('sale.order', required=True, readonly=True, ondelete='cascade')
    currency_id = fields.Many2one(related='order_id.currency_id')
    line_ids = fields.One2many('workshop.client.price.wizard.line', 'wizard_id', string='Piezas')
    amount_workshop = fields.Monetary(string='Total de Taller', compute='_compute_totals')
    amount_client = fields.Monetary(string='Total al cliente', compute='_compute_totals')
    amount_margin = fields.Monetary(string='Tu ganancia', compute='_compute_totals')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        order = self.env['sale.order'].browse(res.get('order_id') or self.env.context.get('default_order_id'))
        if order and 'line_ids' in fields_list:
            res['line_ids'] = [Command.create({
                'sale_line_id': line.id, 'client_price': line.price_unit,
            }) for line in order.order_line.filtered(lambda l: l.workshop_cost and not l.display_type)]
        return res

    @api.depends('line_ids.client_price', 'line_ids.workshop_cost', 'line_ids.quantity')
    def _compute_totals(self):
        for wizard in self:
            wizard.amount_workshop = sum(l.workshop_cost * l.quantity for l in wizard.line_ids)
            wizard.amount_client = sum(l.client_price * l.quantity for l in wizard.line_ids)
            wizard.amount_margin = wizard.amount_client - wizard.amount_workshop

    def action_apply(self):
        self.ensure_one()
        if self.order_id.state not in ('draft', 'sent'):
            raise UserError(_('La cotización ya no está abierta.'))
        empty = self.line_ids.filtered(lambda l: l.client_price <= 0)
        if empty:
            raise UserError(_('Pon el precio para tu cliente de: %s.',
                              ', '.join(empty.mapped('product_name'))))
        for line in self.line_ids:
            line.sale_line_id.price_unit = line.client_price
        return {'type': 'ir.actions.act_window_close'}


class WorkshopClientPriceWizardLine(models.TransientModel):
    _name = 'workshop.client.price.wizard.line'
    _description = 'Precio para el cliente de una pieza'

    wizard_id = fields.Many2one('workshop.client.price.wizard', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    sale_line_id = fields.Many2one('sale.order.line', required=True, readonly=True)
    product_name = fields.Char(related='sale_line_id.product_id.display_name', string='Pieza')
    image = fields.Image(related='sale_line_id.product_id.image_128')
    quantity = fields.Float(related='sale_line_id.product_uom_qty', string='Cantidad')
    workshop_cost = fields.Monetary(related='sale_line_id.workshop_cost', string='Precio de Taller')
    client_price = fields.Monetary(string='Precio para tu cliente')
    margin = fields.Monetary(string='Ganas', compute='_compute_margin')
    margin_percent = fields.Float(string='% sobre Taller', compute='_compute_margin', digits=(5, 0))
    below_cost = fields.Boolean(compute='_compute_margin')

    @api.depends('client_price', 'workshop_cost')
    def _compute_margin(self):
        for line in self:
            line.margin = line.client_price - line.workshop_cost if line.client_price else 0
            line.margin_percent = (line.margin * 100 / line.workshop_cost) if line.client_price and line.workshop_cost else 0
            line.below_cost = bool(line.client_price) and line.client_price < line.workshop_cost
