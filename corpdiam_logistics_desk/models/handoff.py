# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.corpdiam_workshop_quote.models.seller_pieces import SELLER_STEPS

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
GROUP_FOLIO_TALLER = 'corpdiam_folio.group_folio_taller'
TODO = 'mail.mail_activity_data_todo'

# La pieza pasa de mano en mano; cada paso con su nombre para que nadie confunda en qué va.
HANDOFF_STATES = [
    ('finished', 'Terminada por Taller · por revisar'),
    ('rework', 'Regresada a Taller'),
    ('ready', 'Listo para entrega'),
    ('delivered', 'Entregada · falta el sobre'),
    ('envelope_back', 'Sobre devuelto'),
]
PAYMENT_METHODS = [
    ('paid', 'Ya estaba liquidada'), ('cash', 'Efectivo'), ('transfer', 'Transferencia'), ('card', 'Tarjeta'),
    ('other', 'Otro'),
]
# Lo que ve la vendedora: después de «Lista para entregar», «Entregada».
SELLER_KEYS = [key for key, _label in SELLER_STEPS] + ['delivered']


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    handoff_enabled = fields.Boolean(related='company_id.logistics_handoff_enabled')
    handoff_state = fields.Selection(
        HANDOFF_STATES, string='Entrega', readonly=True, copy=False, index=True, tracking=True,
        group_expand='_read_group_handoff_states',
        help='Terminada por Taller → Valeria la revisa → Listo para entrega (aviso a la vendedora) → la vendedora la '
             'entrega con su comprobante → regresa el sobre a Valeria.')
    # Revisión de Valeria
    review_photo = fields.Image(string='Foto de la revisión', max_width=1600, max_height=1600, copy=False,
                                readonly=True)
    review_note = fields.Text(string='Nota de la revisión', readonly=True, copy=False)
    review_user_id = fields.Many2one('res.users', string='Revisó la pieza', readonly=True, copy=False)
    review_date = fields.Datetime(string='Revisada el', readonly=True, copy=False)
    rework_reason = fields.Text(string='Por qué regresó a Taller', readonly=True, copy=False)
    rework_count = fields.Integer(string='Veces que regresó a Taller', readonly=True, copy=False)
    # Entrega de la vendedora
    delivered_date = fields.Date(string='Entregada a la clienta el', readonly=True, copy=False)
    delivered_by_id = fields.Many2one('res.users', string='Entregó', readonly=True, copy=False)
    delivery_proof = fields.Binary(string='Comprobante', readonly=True, copy=False, attachment=True)
    delivery_proof_name = fields.Char(string='Archivo del comprobante', readonly=True, copy=False)
    delivery_amount = fields.Monetary(string='Liquidación cobrada', readonly=True, copy=False,
                                      help='Solo registro: lo que pagó la clienta al recoger (0 si ya estaba liquidada).')
    delivery_payment_method = fields.Selection(PAYMENT_METHODS, string='Forma de pago', readonly=True, copy=False)
    delivery_note = fields.Text(string='Nota de la entrega', readonly=True, copy=False)
    # Sobre de regreso
    envelope_due_date = fields.Date(string='Regresar el sobre a más tardar', readonly=True, copy=False)
    envelope_back_date = fields.Datetime(string='Sobre recibido el', readonly=True, copy=False)
    envelope_back_user_id = fields.Many2one('res.users', string='Recibió el sobre', readonly=True, copy=False)
    envelope_extras = fields.Text(string='Venía en el sobre', readonly=True, copy=False,
                                  help='Lo que Taller puso de más en el sobre (sobrantes, piedras, notas).')
    envelope_overdue = fields.Boolean(string='Sobre atrasado', compute='_compute_envelope_overdue',
                                      search='_search_envelope_overdue')
    envelope_reminded = fields.Boolean(copy=False)
    can_handoff_review = fields.Boolean(compute='_compute_handoff_rights')
    can_handoff_deliver = fields.Boolean(compute='_compute_handoff_rights')
    can_handoff_fix = fields.Boolean(compute='_compute_handoff_rights')

    # Lo que ve la vendedora: una columna más, «Entregada».
    seller_step = fields.Selection(selection_add=[('delivered', 'Entregada')],
                                   ondelete={'delivered': lambda records: records.write({'seller_step': 'ready'})})

    def _read_group_handoff_states(self, values, domain):
        return [key for key, _label in HANDOFF_STATES]

    def _read_group_seller_steps(self, values, domain):
        return SELLER_KEYS

    @api.depends('state', 'folio_id.stage_id', 'folio_id.stage_id.seller_step', 'folio_id.stage_id.is_final',
                 'handoff_state')
    def _compute_seller_step(self):
        super()._compute_seller_step()
        for request in self.filtered('handoff_state'):
            state = request.handoff_state
            step = 'ready' if state == 'ready' else 'delivered' if state in ('delivered', 'envelope_back') else 'quality'
            request.seller_step = step
            request.seller_progress = round((SELLER_KEYS.index(step) + 1) * 100 / len(SELLER_KEYS)) \
                if step != 'delivered' else 100
            # Sigue en «Mis piezas» hasta que regresa el sobre; luego pasa a su archivo.
            request.is_archived_piece = state == 'envelope_back'

    @api.depends('handoff_state', 'envelope_due_date')
    def _compute_envelope_overdue(self):
        today = fields.Date.context_today(self)
        for request in self:
            request.envelope_overdue = (request.handoff_state == 'delivered' and request.envelope_due_date
                                        and request.envelope_due_date < today)

    def _search_envelope_overdue(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(_('Búsqueda no soportada.'))
        domain = [('handoff_state', '=', 'delivered'), ('envelope_due_date', '<', fields.Date.context_today(self))]
        return domain if (operator == '=') == value else ['!', '&'] + domain

    @api.depends_context('uid')
    def _compute_handoff_rights(self):
        reviewer = self._is_material_reviewer()
        manager = self.env.user.has_group('sales_team.group_sale_manager') or self.env.user.has_group('base.group_system')
        fixer = self.env.su or self.env.user.has_group(GROUP_PRICE) or self.env.user.has_group(GROUP_FOLIO_TALLER)
        for request in self:
            request.can_handoff_review = reviewer
            request.can_handoff_deliver = manager or request.user_id == self.env.user
            request.can_handoff_fix = fixer

    # ------------------------------------------------------------------ avisos
    def _handoff_users(self):
        """Quien revisa y recibe los sobres: la encargada del material de la empresa (Valeria)."""
        self.ensure_one()
        return self.sudo().company_id.workshop_material_user_id

    def _handoff_activity(self, user, summary, note=False, deadline=False):
        if user:
            self.sudo().activity_schedule(TODO, user_id=user.id, summary=summary, note=note,
                                          date_deadline=deadline or fields.Date.context_today(self))

    def _handoff_close_activities(self, feedback):
        self.sudo().activity_ids.filtered(
            lambda a: a.activity_type_id == self.env.ref(TODO) and (a.summary or '').startswith(
                ('Revisar pieza', 'Entregar', 'Regresar sobre', 'Corregir'))).action_feedback(feedback=feedback)

    def _handoff_folio_note(self, body):
        for request in self.sudo().filtered('folio_id'):
            request.folio_id.message_post(body=body)

    # ------------------------------------------------------------------ pasos
    def _handoff_finished(self):
        """Taller terminó la pieza (última estación): la revisa Valeria."""
        for request in self.sudo():
            request.write({'handoff_state': 'finished'})
            body = Markup('<b>%s</b> %s') % (_('Terminada por Taller:'), _('pieza %(code)s lista para que la revise Valeria.',
                                                                            code=request.folio_code))
            request._handoff_activity(request._handoff_users(), _('Revisar pieza · folio %s', request.folio_code),
                                      note=_('Taller terminó la pieza. Revísala contra lo que se pidió, toma la foto y '
                                             'márcala «Listo para entrega».'))
            request._post_notice(body, request._material_partners(), only_them=True)
            request._handoff_folio_note(body)

    def _check_handoff_reviewer(self):
        if not self._is_material_reviewer():
            raise UserError(_('Solo la encargada del material (Valeria) revisa las piezas que termina Taller.'))

    def action_handoff_review(self):
        self.ensure_one()
        self._check_handoff_reviewer()
        if self.handoff_state != 'finished':
            raise UserError(_('La pieza %s no está esperando revisión.', self.folio_code or self.name))
        return {
            'type': 'ir.actions.act_window', 'name': _('Revisar pieza · %s', self.folio_code),
            'res_model': 'logistics.review.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _handoff_ready(self, photo, note=False):
        self.ensure_one()
        self._check_handoff_reviewer()
        request = self.sudo()
        request.write({'handoff_state': 'ready', 'review_photo': photo, 'review_note': note or False,
                       'review_user_id': self.env.uid, 'review_date': fields.Datetime.now()})
        request._handoff_close_activities(_('Revisada: lista para entrega.'))
        body = Markup('<b>%s</b> %s') % (_('Listo para entrega:'), _('Valeria revisó la pieza %(code)s. Pasa por el sobre '
                                                                    'para entregarla a tu clienta.', code=request.folio_code))
        request._handoff_activity(request.user_id, _('Entregar folio %s', request.folio_code),
                                  note=_('La pieza ya está revisada. Pasa por el sobre con Valeria, entrégala y '
                                         'registra la entrega con tu comprobante.'))
        request._post_notice(body, request._seller_partners(), only_them=True)
        request._handoff_folio_note(body)

    def _handoff_rework(self, reason):
        self.ensure_one()
        self._check_handoff_reviewer()
        if not (reason or '').strip():
            raise UserError(_('Escribe qué hay que corregir para que Taller lo sepa.'))
        request = self.sudo()
        request.write({'handoff_state': 'rework', 'rework_reason': reason, 'rework_count': request.rework_count + 1,
                       'review_user_id': self.env.uid, 'review_date': fields.Datetime.now()})
        request._handoff_close_activities(_('Regresada a Taller.'))
        body = Markup('<b>%s</b> %s<br/>%s') % (_('Regresada a Taller:'), request.folio_code, reason)
        request._post_notice(body, request._workshop_partners(), only_them=True)
        request._handoff_folio_note(body)

    def action_handoff_fixed(self):
        """Taller corrigió lo que pidió Valeria: vuelve a su revisión."""
        for request in self:
            if not request.can_handoff_fix:
                raise UserError(_('Solo Taller marca la pieza como corregida.'))
            if request.handoff_state != 'rework':
                raise UserError(_('La pieza %s no está regresada a Taller.', request.folio_code or request.name))
            request.sudo()._handoff_finished()
        return True

    def action_handoff_deliver(self):
        self.ensure_one()
        if not self.can_handoff_deliver:
            raise UserError(_('La entrega la registra la vendedora de la pieza.'))
        if self.handoff_state != 'ready':
            raise UserError(_('La pieza %s todavía no está «Listo para entrega».', self.folio_code or self.name))
        return {
            'type': 'ir.actions.act_window', 'name': _('Entregar a la clienta · %s', self.folio_code),
            'res_model': 'logistics.delivery.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _handoff_delivered(self, vals):
        self.ensure_one()
        if not self.can_handoff_deliver:
            raise UserError(_('La entrega la registra la vendedora de la pieza.'))
        if self.handoff_state != 'ready':
            raise UserError(_('La pieza %s todavía no está «Listo para entrega».', self.folio_code or self.name))
        if not vals.get('delivery_proof'):
            raise UserError(_('Sube el comprobante de la entrega (foto o PDF).'))
        request = self.sudo()
        day = vals.get('delivered_date') or fields.Date.context_today(self)
        due = fields.Date.to_date(day) + timedelta(days=max(request.company_id.logistics_envelope_days, 0))
        request.write(dict(vals, handoff_state='delivered', delivered_by_id=self.env.uid, envelope_due_date=due,
                           envelope_reminded=False))
        request._handoff_close_activities(_('Entregada a la clienta.'))
        request._handoff_activity(request.user_id, _('Regresar sobre a Valeria · %s', request.folio_code),
                                  note=_('Lleva el sobre del folio %s a Valeria (puede traer cosas de Taller). '
                                         'Tu comisión se libera cuando ella lo recibe.', request.folio_code),
                                  deadline=due)
        body = Markup('<b>%s</b> %s') % (_('Entregada a la clienta:'), _('%(code)s; el sobre regresa a más tardar el %(due)s.',
                                                                        code=request.folio_code, due=due.strftime('%d/%m/%Y')))
        request._post_notice(body, request._material_partners(), only_them=True)
        request._handoff_folio_note(body)

    def action_handoff_envelope(self):
        self.ensure_one()
        self._check_handoff_reviewer()
        if self.handoff_state != 'delivered':
            raise UserError(_('La pieza %s no está esperando su sobre.', self.folio_code or self.name))
        return {
            'type': 'ir.actions.act_window', 'name': _('Sobre recibido · %s', self.folio_code),
            'res_model': 'logistics.envelope.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _handoff_envelope_back(self, extras=False):
        self.ensure_one()
        self._check_handoff_reviewer()
        if self.handoff_state != 'delivered':
            raise UserError(_('La pieza %s no está esperando su sobre.', self.folio_code or self.name))
        request = self.sudo()
        request.write({'handoff_state': 'envelope_back', 'envelope_back_date': fields.Datetime.now(),
                       'envelope_back_user_id': self.env.uid, 'envelope_extras': extras or False})
        request._handoff_close_activities(_('Sobre recibido por Valeria.'))
        body = Markup('<b>%s</b> %s') % (_('Sobre recibido:'), _('Valeria recibió el sobre del folio %s. La pieza queda cerrada.',
                                                                request.folio_code))
        if extras:
            body += Markup('<br/>%s %s') % (_('Venía en el sobre:'), extras)
        request._post_notice(body, request._seller_partners(), only_them=True)
        request._handoff_folio_note(body)

    @api.model
    def _cron_handoff_envelope_reminders(self):
        """Un aviso (una sola vez) a la vendedora y a Valeria cuando el sobre se pasa de su fecha."""
        late = self.sudo().search([('handoff_state', '=', 'delivered'), ('envelope_reminded', '=', False),
                                   ('envelope_due_date', '<', fields.Date.context_today(self))])
        for request in late:
            body = Markup('<b>%s</b> %s') % (_('Sobre atrasado:'), _('el sobre del folio %(code)s debía regresar el %(due)s.',
                                                                    code=request.folio_code,
                                                                    due=request.envelope_due_date.strftime('%d/%m/%Y')))
            request._post_notice(body, request._seller_partners() | request._material_partners(), only_them=True)
            request.envelope_reminded = True
        return True


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    logistics_request_id = fields.Many2one('workshop.quote.request', string='Pieza (entrega)',
                                           compute='_compute_logistics_request')
    logistics_handoff_state = fields.Selection(HANDOFF_STATES, string='Entrega', compute='_compute_logistics_request')
    logistics_can_review = fields.Boolean(compute='_compute_logistics_request')
    logistics_can_fix = fields.Boolean(compute='_compute_logistics_request')

    @api.depends_context('uid')
    def _compute_logistics_request(self):
        for folio in self:
            request = folio.sudo()._workshop_request() if folio.sudo().quote_request_ids else False
            request = request.with_env(self.env) if request else self.env['workshop.quote.request']
            folio.logistics_request_id = request
            folio.logistics_handoff_state = request.sudo().handoff_state if request else False
            folio.logistics_can_review = bool(request) and request.can_handoff_review
            folio.logistics_can_fix = bool(request) and request.can_handoff_fix

    def write(self, vals):
        res = super().write(vals)
        if 'stage_id' in vals:
            self._logistics_check_finished()
        return res

    def _logistics_check_finished(self):
        """Al llegar a la etapa final (Taller terminó todas las estaciones), la pieza pasa a revisión de Valeria."""
        for folio in self.sudo().filtered(lambda f: f.stage_id.is_final and f.quote_request_ids):
            request = folio._workshop_request()
            if (request and request.state in ('accepted', 'closed') and request.company_id.logistics_handoff_enabled
                    and request.handoff_state in (False, 'rework')):
                request._handoff_finished()

    def action_logistics_review(self):
        self.ensure_one()
        return self.logistics_request_id.action_handoff_review()

    def action_logistics_envelope(self):
        self.ensure_one()
        return self.logistics_request_id.action_handoff_envelope()

    def action_logistics_fixed(self):
        self.ensure_one()
        return self.logistics_request_id.action_handoff_fixed()


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    logistics_envelope_ok = fields.Boolean(
        string='Sobres de regreso completos', compute='_compute_logistics_envelope_ok',
        help='Todas sus fabricaciones están entregadas y Valeria recibió los sobres (o la empresa no lo pide).')
    logistics_envelope_pending = fields.Char(string='Falta el sobre de', compute='_compute_logistics_envelope_ok')

    def _compute_logistics_envelope_ok(self):
        for order in self:
            company = order.company_id.sudo()
            if not (company.logistics_handoff_enabled and company.logistics_commission_needs_envelope):
                order.logistics_envelope_ok, order.logistics_envelope_pending = True, False
                continue
            pending = order.sudo().workshop_request_ids.filtered(
                lambda r: r.state not in ('lost', 'cancel', 'draft', 'requested', 'quoted')
                and r.handoff_state != 'envelope_back')
            order.logistics_envelope_ok = not pending
            order.logistics_envelope_pending = ', '.join(pending.mapped(lambda r: r.folio_code or r.name)) or False
