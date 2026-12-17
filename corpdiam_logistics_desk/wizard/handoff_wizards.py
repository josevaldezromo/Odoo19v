# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.handoff import PAYMENT_METHODS


class LogisticsReviewWizard(models.TransientModel):
    """Valeria revisa la pieza que terminó Taller: checklist, foto y «Listo para entrega» (o la regresa)."""
    _name = 'logistics.review.wizard'
    _description = 'Revisión de la pieza terminada'

    request_id = fields.Many2one('workshop.quote.request', required=True, readonly=True)
    folio_code = fields.Char(related='request_id.folio_code')
    notes = fields.Text(related='request_id.notes', string='Lo que pidió la vendedora')
    specs = fields.Text(related='request_id.specs', string='Opciones')
    photo_ids = fields.Many2many(related='request_id.photo_ids', string='Fotos de la venta')
    has_engraving = fields.Boolean(compute='_compute_has_engraving')
    check_matches = fields.Boolean(string='Es lo que se pidió (descripción, fotos y opciones)')
    check_size = fields.Boolean(string='Talla y medidas correctas')
    check_stones = fields.Boolean(string='Piedras completas y bien montadas')
    check_finish = fields.Boolean(string='Acabado, pulido y limpieza')
    check_engraving = fields.Boolean(string='Grabado correcto')
    photo = fields.Image(string='Foto de la pieza terminada', max_width=1600, max_height=1600)
    note = fields.Text(string='Nota / qué hay que corregir')

    @api.depends('request_id')
    def _compute_has_engraving(self):
        for wizard in self:
            wizard.has_engraving = bool(wizard.request_id.sudo().folio_id.mark_engraving)

    def action_ready(self):
        self.ensure_one()
        missing = [self._fields[name].string for name in ('check_matches', 'check_size', 'check_stones', 'check_finish')
                   if not self[name]]
        if self.has_engraving and not self.check_engraving:
            missing.append(self._fields['check_engraving'].string)
        if missing:
            raise UserError(_('Para marcarla «Listo para entrega» falta palomear:\n• %s\n\nSi algo no está bien, usa '
                              '«Regresar a Taller».', '\n• '.join(missing)))
        if not self.photo:
            raise UserError(_('Toma la foto de la pieza terminada.'))
        self.request_id._handoff_ready(self.photo, self.note)
        return {'type': 'ir.actions.act_window_close'}

    def action_rework(self):
        self.ensure_one()
        self.request_id._handoff_rework(self.note)
        return {'type': 'ir.actions.act_window_close'}


class LogisticsDeliveryWizard(models.TransientModel):
    """La vendedora entregó la pieza a su clienta: comprobante y liquidación (solo registro)."""
    _name = 'logistics.delivery.wizard'
    _description = 'Entrega a la clienta'

    request_id = fields.Many2one('workshop.quote.request', required=True, readonly=True)
    folio_code = fields.Char(related='request_id.folio_code')
    currency_id = fields.Many2one(related='request_id.currency_id')
    delivered_date = fields.Date(string='Fecha de entrega', required=True, default=fields.Date.context_today)
    proof = fields.Binary(string='Comprobante (foto o PDF)', required=True)
    proof_name = fields.Char()
    payment_method = fields.Selection(PAYMENT_METHODS, string='Liquidación', required=True, default='paid')
    amount = fields.Monetary(string='Cobrado al entregar')
    note = fields.Text(string='Nota')

    def action_confirm(self):
        self.ensure_one()
        if self.payment_method != 'paid' and self.amount <= 0:
            raise UserError(_('Escribe cuánto cobraste al entregar (o elige «Ya estaba liquidada»).'))
        self.request_id._handoff_delivered({
            'delivered_date': self.delivered_date, 'delivery_proof': self.proof,
            'delivery_proof_name': self.proof_name or _('comprobante'),
            'delivery_payment_method': self.payment_method,
            'delivery_amount': self.amount if self.payment_method != 'paid' else 0.0,
            'delivery_note': self.note or False,
        })
        return {'type': 'ir.actions.act_window_close'}


class LogisticsEnvelopeWizard(models.TransientModel):
    """Valeria recibe el sobre de regreso (con lo que Taller haya puesto de más)."""
    _name = 'logistics.envelope.wizard'
    _description = 'Sobre de regreso'

    request_id = fields.Many2one('workshop.quote.request', required=True, readonly=True)
    folio_code = fields.Char(related='request_id.folio_code')
    seller_id = fields.Many2one(related='request_id.user_id', string='Vendedora')
    has_extras = fields.Boolean(string='Traía algo más (sobrantes, piedras, notas de Taller)')
    extras = fields.Text(string='¿Qué traía?')

    def action_confirm(self):
        self.ensure_one()
        if self.has_extras and not (self.extras or '').strip():
            raise UserError(_('Escribe qué traía el sobre.'))
        self.request_id._handoff_envelope_back(self.extras if self.has_extras else False)
        return {'type': 'ir.actions.act_window_close'}
