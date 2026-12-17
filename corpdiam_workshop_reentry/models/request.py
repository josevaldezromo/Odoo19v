# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models

REENTRY_KINDS = [('customer', 'Cambio que pide el cliente (se cobra)'),
                 ('workshop', 'Garantía: falla de Taller (sin costo)')]
MIN_REASON = 20


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    is_reentry = fields.Boolean(string='Reentrada', readonly=True, copy=False, index=True)
    reentry_kind = fields.Selection(REENTRY_KINDS, string='Tipo de reentrada', readonly=True, copy=False)
    reentry_id = fields.Many2one('folio.reentry', string='Reentrada registrada', readonly=True, copy=False)
    reentry_code = fields.Char(string='Código de reentrada', compute='_compute_reentry_code')
    reentry_label = fields.Char(string='Etiqueta de reentrada', compute='_compute_reentry_code')

    @api.depends('is_reentry', 'reentry_id.full_code', 'folio_id.code', 'reentry_kind')
    def _compute_reentry_code(self):
        for request in self:
            code = request.sudo().reentry_id.full_code
            request.reentry_code = code or False
            if not request.is_reentry:
                request.reentry_label = False
            elif code:
                request.reentry_label = _('Reentrada %s', code)
            else:
                request.reentry_label = _('Reentrada de %s', request.sudo().folio_id.code or '')

    # ------------------------------------------------------------------ captura
    def _get_capture_missing(self):
        """En una reentrada basta el motivo (mínimo 20 caracteres) y una foto de cómo llegó."""
        if not self.is_reentry:
            return super()._get_capture_missing()
        missing = []
        length = len((self.notes or '').strip())
        if length < MIN_REASON:
            missing.append(_('Motivo: tiene %(have)s caracteres y se necesitan al menos %(need)s.',
                             have=length, need=MIN_REASON))
        if not self.photo_ids:
            missing.append(_('Fotos: sube al menos una foto de cómo está la pieza.'))
        return missing

    # ------------------------------------------------------------------ nace la reentrada
    def write(self, vals):
        res = super().write(vals)
        if vals.get('state') == 'won':
            self.filtered(lambda r: r.is_reentry and not r.reentry_id)._reentry_register()
        return res

    def _reentry_register(self):
        """La pieza llegó (material revisado o directo a Taller): se registra la reentrada en el folio
        con su sufijo (regla provisional de Folios: cliente A, B, C…; garantía 0)."""
        Reentry = self.env['folio.reentry'].sudo()
        for request in self.sudo():
            reentry = Reentry.create({
                'folio_id': request.folio_id.id, 'kind': request.reentry_kind, 'reason': request.notes,
                'user_id': request.user_id.id, 'company_id': request.company_id.id,
            })
            request.reentry_id = reentry
            body = _('Nace la reentrada %(code)s (%(kind)s): %(service)s. Motivo: %(reason)s',
                     code=reentry.full_code, kind=dict(REENTRY_KINDS)[request.reentry_kind],
                     service=request.product_tmpl_id.name, reason=request.notes)
            request.folio_id.message_post(body=body)
            request._post_notice(body, request._workshop_partners() | request._seller_partners())

    # ------------------------------------------------------------------ garantía: Taller no cobra
    def _workshop_free_of_charge(self):
        return (self.is_reentry and self.reentry_kind == 'workshop') or super()._workshop_free_of_charge()

    def _create_workshop_order(self):
        if self.is_reentry and self.reentry_kind == 'workshop':
            return self.env['sale.order']
        return super()._create_workshop_order()

    def _folio_description(self):
        if self.is_reentry:
            return self.folio_id.description
        return super()._folio_description()


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    def _workshop_production_bom(self, request, taller):
        if request.is_reentry and not request.product_tmpl_id.sudo().workshop_template_bom_id:
            if not taller.workshop_service_template_bom_id:
                taller._workshop_reentry_setup()
            return taller.workshop_service_template_bom_id
        return super()._workshop_production_bom(request, taller)

    def _reentry_open_request(self):
        self.ensure_one()
        return self.sudo().quote_request_ids.filtered(
            lambda r: r.is_reentry and r.state not in ('closed', 'cancel', 'lost'))[:1]



class WorkshopQuoteRequestSeller(models.Model):
    _inherit = 'workshop.quote.request'

    can_request_reentry = fields.Boolean(compute='_compute_can_request_reentry')

    def _compute_can_request_reentry(self):
        for request in self:
            folio = request.sudo().folio_id
            request.can_request_reentry = bool(
                request.state == 'closed' and folio.is_final_stage and not folio._reentry_open_request()
                and request.company_id.sudo().workshop_reentry_enabled)

    def action_open_reentry(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Pedir reentrada · %s', self.folio_code),
            'res_model': 'workshop.reentry.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_folio_id': self.folio_id.id},
        }
