# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WorkshopMaterialWizard(models.TransientModel):
    """Taller pide más material a la empresa, o registra una parte usada, el sobrante que
    devuelve o lo que se perdió. Todo queda como traslado interno en Inventario."""
    _name = 'workshop.material.wizard'
    _description = 'Material de la empresa en Taller'

    folio_id = fields.Many2one('folio.folio', required=True, readonly=True)
    mode = fields.Selection(
        [('request', 'Pedir más material'), ('used', 'Usado en la pieza'),
         ('return', 'Devolver sobrante a la empresa'), ('lost', 'Se perdió / se rompió')],
        string='¿Qué pasó?', required=True, default='return')
    product_id = fields.Many2one('product.product', string='Material',
                                 domain=[('is_storable', '=', True)],
                                 help='Si no sabes cuál es en Inventario, déjalo vacío y descríbelo abajo.')
    description = fields.Char(string='Qué se necesita', help='Por ejemplo: 4 melees redondos 1.2 mm G-H.')
    lot_ref = fields.Integer()
    lot_name = fields.Char(string='Nº de serie / lote', readonly=True)
    quantity = fields.Float(string='Cantidad', digits='Product Unit', default=1.0)
    max_quantity = fields.Float(string='En Taller', digits='Product Unit', readonly=True)
    uom_name = fields.Char(related='product_id.uom_id.name', string='Unidad')
    note = fields.Text(string='Justificación')

    @api.onchange('mode')
    def _onchange_mode(self):
        if self.mode != 'request' and self.max_quantity:
            self.quantity = self.max_quantity

    def action_apply(self):
        self.ensure_one()
        if self.quantity <= 0:
            raise UserError(_('La cantidad debe ser más de 0.'))
        if self.mode == 'request':
            return self._request_more()
        self.folio_id._workshop_material_move(
            self.mode, [(self.product_id, self.env['stock.lot'].sudo().browse(self.lot_ref), self.quantity)],
            note=self.note)
        return {'type': 'ir.actions.act_window_close'}

    def _request_more(self):
        """Traslado «Material a Taller» por validar: la encargada lo entrega y lo valida."""
        folio = self.folio_id
        folio._check_workshop_material_user()
        if not (self.note or '').strip():
            raise UserError(_('Escribe la justificación: por qué se necesita más material para esta pieza.'))
        if not self.product_id and not (self.description or '').strip():
            raise UserError(_('Elige el material o describe qué se necesita.'))
        company = folio.company_id.sudo()
        company._workshop_material_setup()
        source = company._workshop_stock_location()
        dest = company.workshop_location_id
        what = self.product_id.display_name if self.product_id else self.description
        vals = {
            'picking_type_id': company.workshop_picking_type_id.id,
            'location_id': source.id, 'location_dest_id': dest.id,
            'folio_id': folio.id, 'workshop_kind': 'extra',
            'workshop_note': self.note,
            'origin': ' / '.join(filter(None, [folio.code, folio.sale_order_name])),
            'note': Markup('<p>%s</p><p>%s %s</p>') % (
                _('Taller pide: %(qty)g %(what)s', qty=self.quantity, what=what),
                _('Justificación:'), self.note),
        }
        if self.product_id:
            vals['move_ids'] = [Command.create({
                'product_id': self.product_id.id, 'product_uom_qty': self.quantity,
                'product_uom': self.product_id.uom_id.id,
                'location_id': source.id, 'location_dest_id': dest.id,
            })]
        picking = self.env['stock.picking'].sudo().with_company(company).with_context(
            allowed_company_ids=company.ids).create(vals)
        if picking.move_ids:
            picking.action_confirm()
        request = folio._workshop_request()
        body = _('Taller pide más material para el folio %(code)s: %(qty)g %(what)s.\nJustificación: %(note)s\n'
                 'Entrégalo y valida el traslado %(picking)s (Inventario > Traslados > Interno).',
                 code=folio.code, qty=self.quantity, what=what, note=self.note, picking=picking.name)
        manager = company.workshop_material_user_id or (request.user_id if request else self.env['res.users'])
        if manager:
            picking.activity_schedule('mail.mail_activity_data_todo', user_id=manager.id,
                                      summary=_('Material adicional · folio %s', folio.code), note=body)
        folio.sudo().message_post(body=body)
        if request:
            request._post_notice(body, request._material_partners() | request._seller_partners())
        return {'type': 'ir.actions.act_window_close'}
