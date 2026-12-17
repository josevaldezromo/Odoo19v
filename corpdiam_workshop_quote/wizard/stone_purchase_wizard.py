# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class WorkshopStonePurchaseWizard(models.TransientModel):
    """No hay la piedra en existencia: la encargada la pide a la empresa del grupo que compra
    (Corpdiam). Queda una solicitud de compra (compra en borrador) de su empresa a Corpdiam; al
    confirmarla, la regla entre empresas crea la venta en Corpdiam y su entrega llega como
    recepción. Cuando llegue, se registra en el sobre."""
    _name = 'workshop.stone.purchase.wizard'
    _description = 'Pedir piedras a la empresa que compra'

    request_id = fields.Many2one('workshop.quote.request', required=True, readonly=True, ondelete='cascade')
    company_id = fields.Many2one(related='request_id.company_id')
    supplier_company_id = fields.Many2one('res.company', string='Pedir a', required=True)
    line_ids = fields.One2many('workshop.stone.purchase.wizard.line', 'wizard_id', string='Qué se necesita')
    note = fields.Text(string='Nota para Compras')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        request = self.env['workshop.quote.request'].browse(res.get('request_id') or self.env.context.get('default_request_id'))
        if request:
            res.setdefault('supplier_company_id', request.sudo().company_id.workshop_supplier_company_id.id)
        if 'line_ids' in fields_list and not res.get('line_ids'):
            res['line_ids'] = [Command.create({'quantity': 1})]
        return res

    def action_apply(self):
        self.ensure_one()
        request = self.request_id
        request._check_material_reviewer()
        company = request.company_id.sudo()
        supplier = self.supplier_company_id.sudo()
        if supplier == company:
            raise UserError(_('Elige otra empresa del grupo: no se le puede pedir a la misma empresa.'))
        lines = self.line_ids.filtered('product_id')
        if not lines:
            raise UserError(_('Agrega al menos una piedra con su cantidad.'))
        if any(line.quantity <= 0 for line in lines):
            raise UserError(_('La cantidad debe ser más de 0.'))
        folio = request.folio_id.sudo()
        vals = {
            'partner_id': supplier.partner_id.id,
            'company_id': company.id,
            'user_id': self.env.user.id,
            'origin': ' '.join(filter(None, [folio.code, request.sale_order_name])),
            'note': Markup('<p>%s</p><p>%s</p>') % (
                _('Piedras para el folio %(code)s (venta %(order)s).', code=folio.code, order=request.sale_order_name),
                self.note or ''),
            'order_line': [Command.create({
                'product_id': line.product_id.id, 'product_qty': line.quantity,
                'name': line.description or line.product_id.display_name,
            }) for line in lines],
        }
        PO = self.env['purchase.order'].sudo().with_company(company).with_context(allowed_company_ids=company.ids)
        vals.update(PO._workshop_studio_sale_vals(request.sale_order_id))
        order = PO.create(vals)
        what = ', '.join('%g %s' % (line.quantity, line.description or line.product_id.display_name) for line in lines)
        body = _('Se pidieron a %(supplier)s: %(what)s (solicitud de compra %(po)s). Cuando lleguen, regístralas '
                 'en el sobre.', supplier=supplier.name, what=what, po=order.name)
        folio.message_post(body=body, author_id=self.env.user.partner_id.id)
        request.sudo().message_post(body=body, author_id=self.env.user.partner_id.id)
        if not request.material_note:
            request.sudo().material_note = _('Pedido a %(supplier)s: %(what)s (%(po)s)',
                                             supplier=supplier.name, what=what, po=order.name)
        if self.env.user.has_group('purchase.group_purchase_user'):
            return {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'res_id': order.id,
                    'view_mode': 'form', 'target': 'current'}
        return {'type': 'ir.actions.act_window_close'}


class WorkshopStonePurchaseWizardLine(models.TransientModel):
    _name = 'workshop.stone.purchase.wizard.line'
    _description = 'Piedra por pedir'

    wizard_id = fields.Many2one('workshop.stone.purchase.wizard', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Piedra', domain=[('purchase_ok', '=', True)])
    description = fields.Char(string='Detalle', help='Por ejemplo: oval 1 ct, G, VS1, IGI.')
    quantity = fields.Float(string='Cantidad', digits='Product Unit', default=1.0)
