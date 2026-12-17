# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from ..models.request import MIN_REASON, REENTRY_KINDS


class WorkshopReentryWizard(models.TransientModel):
    """La vendedora pide la reentrada de una pieza entregada: se arma sola la cotización del cliente
    ligada al mismo folio (se cobra: va a Taller por precio; garantía: $0 y se confirma sola)."""
    _name = 'workshop.reentry.wizard'
    _description = 'Pedir reentrada'

    folio_id = fields.Many2one(
        'folio.folio', string='Folio de la pieza', required=True,
        domain="[('is_final_stage', '=', True)]",
        help='La pieza ya entregada. Busca por folio, por ejemplo D00123.')
    folio_cover = fields.Image(related='folio_id.cover_image')
    folio_description = fields.Text(related='folio_id.description')
    partner_id = fields.Many2one('res.partner', string='Cliente', required=True,
                                 compute='_compute_partner_id', store=True, readonly=False, precompute=True)
    kind = fields.Selection(REENTRY_KINDS, string='¿Qué pasó?', required=True, default='customer')
    product_tmpl_id = fields.Many2one(
        'product.template', string='Servicio', required=True,
        domain="[('workshop_kind', '=', 'service'), ('sale_ok', '=', True)]",
        help='Por ejemplo: cambio de talla, reparación, rodinado.')
    reason = fields.Text(string='Motivo', required=True,
                         help='Qué pide el cliente o qué falla tiene la pieza (mínimo 20 caracteres).')
    reason_length = fields.Integer(compute='_compute_reason_length')
    photo_ids = fields.Many2many('ir.attachment', 'workshop_reentry_wizard_photo_rel', 'wizard_id', 'attachment_id',
                                 string='Fotos de cómo está la pieza')
    is_express = fields.Boolean(string='Exprés')
    commitment_date = fields.Date(string='Fecha compromiso')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        values.setdefault('folio_id', self.env.context.get('default_folio_id'))
        return values

    @api.depends('folio_id')
    def _compute_partner_id(self):
        for wizard in self:
            sold = wizard.folio_id.sudo().quote_request_ids.sale_order_id[:1]
            wizard.partner_id = sold.partner_id or wizard.partner_id

    @api.depends('reason')
    def _compute_reason_length(self):
        for wizard in self:
            wizard.reason_length = len((wizard.reason or '').strip())

    def _check(self):
        folio = self.folio_id
        company = folio.company_id
        if not company.sudo().workshop_reentry_enabled:
            raise UserError(_('%s no pide reentradas desde Ventas (Ajustes > Taller).', company.name))
        if company not in self.env.user.company_ids:
            raise UserError(_('El folio %s es de otra empresa.', folio.code))
        if not folio.is_final_stage:
            raise UserError(_('El folio %(code)s todavía no se entrega (está en «%(stage)s»).',
                              code=folio.code, stage=folio.stage_id.name))
        if folio._reentry_open_request():
            raise UserError(_('El folio %(code)s ya tiene una reentrada en curso (%(request)s).',
                              code=folio.code, request=folio._reentry_open_request().name))
        if self.reason_length < MIN_REASON:
            raise UserError(_('Escribe el motivo con más detalle (mínimo %s caracteres).', MIN_REASON))
        if not self.photo_ids:
            raise UserError(_('Sube al menos una foto de cómo está la pieza.'))

    def action_request(self):
        self.ensure_one()
        self._check()
        folio = self.folio_id
        variant = self.product_tmpl_id._create_product_variant(self.product_tmpl_id._get_first_possible_combination())
        order = self.env['sale.order'].with_company(folio.company_id).create({
            'partner_id': self.partner_id.id, 'company_id': folio.company_id.id,
            'origin': _('Reentrada de %s', folio.code),
        })
        warranty = self.kind == 'workshop'
        specs = _('Reentrada del folio %(code)s · %(service)s', code=folio.code, service=self.product_tmpl_id.name)
        line = self.env['sale.order.line'].create({
            'order_id': order.id, 'product_id': variant.id, 'product_uom_qty': 1,
            'name': '%s\n%s' % (specs, self.reason.strip()),
            **({'price_unit': 0.0} if warranty else {}),
        })
        request = self.env['workshop.quote.request'].sudo().create({
            'sale_line_id': line.id, 'specs': specs, 'notes': self.reason.strip(),
            'photo_ids': [Command.set(self.photo_ids.ids)], 'is_express': self.is_express,
            'commitment_date': self.commitment_date, 'folio_id': folio.id,
            'is_reentry': True, 'reentry_kind': self.kind,
        })
        self.photo_ids.sudo().write({'res_model': request._name, 'res_id': request.id})
        if warranty:
            # Garantía: Taller no cobra y el cliente tampoco; la cotización en $0 se confirma sola.
            request.write({'state': 'quoted', 'requested_date': fields.Datetime.now(),
                           'quoted_date': fields.Datetime.now()})
            order.with_context(skip_price_validity=True).action_confirm()
        else:
            request.with_user(self.env.user).action_send_to_workshop()
        folio.sudo().message_post(body=_('%(user)s pidió una reentrada (%(kind)s): %(reason)s · venta %(order)s.',
                                         user=self.env.user.name, kind=dict(REENTRY_KINDS)[self.kind],
                                         reason=self.reason.strip(), order=order.name))
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': order.id, 'view_mode': 'form',
                'name': _('Reentrada de %s', folio.code)}
