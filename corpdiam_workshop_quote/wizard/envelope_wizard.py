# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.stock_material import STONE_CUTS


class WorkshopEnvelopeWizard(models.TransientModel):
    """La encargada del material registra las piedras que mete al sobre. Cada vez que registra
    queda un traslado «Material a Taller» validado (Existencias → En Taller). Se puede registrar
    por partes: si una piedra todavía no llega, se anota y se registra cuando llegue."""
    _name = 'workshop.envelope.wizard'
    _description = 'Piedras del sobre para Taller'

    request_id = fields.Many2one('workshop.quote.request', required=True, readonly=True, ondelete='cascade')
    folio_code = fields.Char(related='request_id.folio_code')
    company_id = fields.Many2one(related='request_id.company_id')
    company_material = fields.Text(related='request_id.company_material', string='Lo que pide la cotización')
    stock_location_id = fields.Many2one('stock.location', compute='_compute_stock_location')
    already_text = fields.Text(string='Ya está en el sobre', compute='_compute_already_text')
    line_ids = fields.One2many('workshop.envelope.wizard.line', 'wizard_id', string='Piedras que entran ahora')
    still_missing = fields.Boolean(string='Todavía falta alguna piedra por llegar')
    missing_note = fields.Text(string='¿Qué falta?')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        request = self.env['workshop.quote.request'].browse(res.get('request_id') or self.env.context.get('default_request_id'))
        if request.material_note:
            res.update(still_missing=True, missing_note=request.material_note)
        return res

    @api.depends('company_id')
    def _compute_stock_location(self):
        for wizard in self:
            company = wizard.company_id.sudo()
            wizard.stock_location_id = company._workshop_stock_location() if company else False

    @api.depends('request_id')
    def _compute_already_text(self):
        for wizard in self:
            stones = wizard.request_id._envelope_stones() if wizard.request_id.folio_id else []
            wizard.already_text = '\n'.join(
                '• %g %s %s%s%s' % (qty, uom, name, (' · S/N %s' % lot) if lot else '', (' · %s' % cut) if cut else '')
                for name, lot, cut, qty, uom in stones) or False

    def action_apply(self):
        self.ensure_one()
        request = self.request_id
        request._check_material_reviewer()
        if request.state not in ('material', 'won', 'accepted'):
            raise UserError(_('El sobre se arma cuando la venta ya se confirmó.'))
        if self.still_missing and not (self.missing_note or '').strip():
            raise UserError(_('Escribe qué piedra falta por llegar.'))
        lines = self.line_ids.filtered('product_id')
        if not lines and not self.still_missing:
            raise UserError(_('Agrega las piedras que entran al sobre (o marca que todavía falta alguna).'))
        items, problems = [], []
        for line in lines:
            problems += line._problems()
            items.append((line.product_id, line.lot_id, line.quantity))
        if problems:
            raise UserError(_('Revisa las piedras:\n%s', '\n'.join(problems)))
        for line in lines.filtered(lambda l: l.lot_id and l.stone_cut and l.lot_id.stone_cut != l.stone_cut):
            line.lot_id.sudo().stone_cut = line.stone_cut
        if items:
            request.folio_id.sudo()._workshop_envelope_move(items)
        request.sudo().material_note = (self.missing_note or '').strip() if self.still_missing else False
        return {'type': 'ir.actions.act_window_close'}


class WorkshopEnvelopeWizardLine(models.TransientModel):
    _name = 'workshop.envelope.wizard.line'
    _description = 'Piedra del sobre'

    wizard_id = fields.Many2one('workshop.envelope.wizard', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='wizard_id.company_id')
    product_id = fields.Many2one(
        'product.product', string='Piedra', domain="[('is_storable', '=', True), "
                                                   "('company_id', 'in', [company_id, False])]")
    needs_serial_cut = fields.Boolean(compute='_compute_needs_serial_cut')
    tracking = fields.Selection(related='product_id.tracking')
    lot_id = fields.Many2one(
        'stock.lot', string='Nº de serie',
        domain="[('product_id', '=', product_id), ('company_id', 'in', [company_id, False]), "
               "('quant_ids.location_id', 'child_of', parent.stock_location_id), ('quant_ids.quantity', '>', 0)]")
    stone_cut = fields.Selection(STONE_CUTS, string='Corte')
    quantity = fields.Float(string='Cantidad', digits='Product Unit', default=1.0)
    uom_name = fields.Char(related='product_id.uom_id.name', string='Unidad')
    available_qty = fields.Float(string='En existencia', compute='_compute_available', digits='Product Unit')

    @api.depends('product_id', 'company_id')
    def _compute_needs_serial_cut(self):
        for line in self:
            product = line.product_id.with_company(line.company_id or self.env.company)
            line.needs_serial_cut = bool(product) and product._workshop_needs_serial_cut()

    @api.onchange('lot_id')
    def _onchange_lot(self):
        if self.lot_id.stone_cut:
            self.stone_cut = self.lot_id.stone_cut

    @api.onchange('product_id')
    def _onchange_product(self):
        if self.lot_id and self.lot_id.product_id != self.product_id:
            self.lot_id = False
        if self.tracking == 'serial':
            self.quantity = 1

    @api.depends('product_id', 'lot_id', 'wizard_id.stock_location_id')
    def _compute_available(self):
        Quant = self.env['stock.quant'].sudo()
        for line in self:
            location = line.wizard_id.stock_location_id
            line.available_qty = Quant._get_available_quantity(
                line.product_id, location, lot_id=line.lot_id or None, strict=False) if line.product_id and location else 0

    def _problems(self):
        self.ensure_one()
        name = self.product_id.display_name
        problems = []
        if self.quantity <= 0:
            problems.append(_('• %s: la cantidad debe ser más de 0', name))
        if (self.needs_serial_cut or self.tracking != 'none') and not self.lot_id:
            problems.append(_('• %s: elige su número de serie', name))
        if self.needs_serial_cut and not (self.stone_cut or self.lot_id.stone_cut):
            problems.append(_('• %s: elige el corte', name))
        if self.tracking == 'serial' and self.quantity != 1:
            problems.append(_('• %s: con número de serie va de una en una', name))
        return problems
