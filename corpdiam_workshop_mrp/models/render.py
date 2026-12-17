# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.corpdiam_folio.models.image_tools import first_readable_image

# Ya se trabaja la pieza: un cambio de diseño ya no se acepta.
STARTED_KINDS = ('resin', 'casting', 'fabrication', 'setting', 'finishing', 'plating', 'quality', 'ready')

# Recordatorio a la vendedora mientras el render espera la respuesta del cliente.
REMINDER_SUMMARY = 'Confirma el render con tu cliente'


class FolioRender(models.Model):
    """Versiones del render de un folio. Taller (diseño) sube cada versión y la manda a la
    vendedora; ella la enseña al cliente y registra si la aprobó o qué cambios pide. Se guarda la
    versión aprobada (y su STL, que es lo único que se imprime). Cada versión después de la primera
    es un render adicional y se cobra."""
    _name = 'folio.render'
    _description = 'Render de un folio'
    _inherit = ['mail.thread']
    _order = 'folio_id, version desc'

    folio_id = fields.Many2one('folio.folio', string='Folio', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='folio_id.company_id', store=True)
    version = fields.Integer(string='Versión', readonly=True, copy=False)
    name = fields.Char(string='Render', compute='_compute_name', store=True)
    image_ids = fields.Many2many('ir.attachment', 'folio_render_image_rel', 'render_id', 'attachment_id',
                                 string='Imágenes del render')
    preview = fields.Image(string='Vista', compute='_compute_preview', max_width=512, max_height=512)
    stl_file = fields.Binary(string='STL', attachment=True)
    stl_filename = fields.Char(string='Archivo STL')
    note = fields.Text(string='Nota de diseño')
    client_comment = fields.Text(string='Comentarios del cliente', tracking=True)
    state = fields.Selection(
        [('draft', 'Por enviar'), ('sent', 'Con la vendedora'), ('approved', 'Aprobado por el cliente'),
         ('changes', 'El cliente pidió cambios')],
        string='Estado', default='draft', required=True, readonly=True, tracking=True)
    is_extra = fields.Boolean(string='Render adicional (se cobra)', compute='_compute_name', store=True)
    sent_date = fields.Datetime(string='Enviado el', readonly=True)
    decided_date = fields.Datetime(string='Respuesta el', readonly=True)
    decided_by = fields.Many2one('res.users', string='Registró la respuesta', readonly=True)

    @api.depends('version')
    def _compute_name(self):
        for render in self:
            render.name = _('Render v%s', render.version or 1)
            render.is_extra = (render.version or 1) > 1

    @api.depends('image_ids')
    def _compute_preview(self):
        for render in self:
            render.preview = first_readable_image(
                render.sudo().image_ids.filtered(lambda a: (a.mimetype or '').startswith('image/')))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            folio = self.env['folio.folio'].browse(vals.get('folio_id'))
            vals['version'] = len(folio.sudo().render_ids) + 1
        renders = super().create(vals_list)
        for render in renders:
            render.sudo().image_ids.filtered(lambda a: not a.res_id).write({'res_model': self._name, 'res_id': render.id})
        return renders

    def write(self, vals):
        if not self.env.su and not self.folio_id._is_workshop_side():
            if set(vals) - {'client_comment'}:
                raise UserError(_('El render lo sube Taller; tú registras la respuesta del cliente.'))
        return super().write(vals)

    # ------------------------------------------------------------------ flujo
    def _request(self):
        return self.folio_id._workshop_request()

    def action_send(self):
        """Taller manda la versión a la vendedora para que la enseñe al cliente."""
        if not self.folio_id._is_workshop_side():
            raise UserError(_('Solo Taller manda el render.'))
        for render in self:
            if not render.image_ids:
                raise UserError(_('Sube al menos una imagen del %s.', render.name))
            render.sudo().write({'state': 'sent', 'sent_date': fields.Datetime.now()})
            request = render._request()
            body = _('Render listo para tu cliente: folio %(code)s, %(render)s. Ábrelo en «Mis piezas», enséñaselo '
                     'y registra si lo aprobó o qué cambios pide.', code=render.folio_id.code, render=render.name)
            if request:
                request._post_notice(body, request._seller_partners())
            render.folio_id.sudo().message_post(body=body, author_id=self.env.user.partner_id.id)
            render._schedule_seller_reminder()
        return True

    # ------------------------------------------------------------------ recordatorio
    def _reminder_on(self, request):
        company = request.company_id
        if not (request.user_id and company.sudo().workshop_render_reminder):
            return False
        user = request.user_id.sudo()
        return user._corpdiam_feature_on('workshop_render_reminder', company) \
            if hasattr(user, '_corpdiam_feature_on') else True

    def _schedule_seller_reminder(self):
        """Tarea con fecha para la vendedora: enseñar el render y registrar la respuesta. Sin la
        aprobación del cliente, Taller no puede pasar a resina/casteo y la producción se detiene."""
        for render in self:
            request = render._request()
            if not request or not render._reminder_on(request):
                continue
            request = request.sudo()
            if request.activity_ids.filtered(lambda a: a.summary == REMINDER_SUMMARY):
                continue
            request.activity_schedule(
                'mail.mail_activity_data_todo',
                date_deadline=fields.Date.add(fields.Date.context_today(render), days=1),
                summary=REMINDER_SUMMARY, user_id=request.user_id.id,
                note=_('Folio %(code)s, %(render)s: enséñaselo a tu cliente y registra en «Mis piezas» si lo aprobó '
                       'o qué cambios pide. Mientras no lo confirmes, Taller no puede pasar a resina/casteo: la '
                       'producción de la pieza se detiene.', code=render.folio_id.code, render=render.name))

    def _close_seller_reminder(self, feedback):
        for render in self:
            request = render._request()
            if request:
                request.sudo().activity_ids.filtered(lambda a: a.summary == REMINDER_SUMMARY).action_feedback(
                    feedback=feedback)

    def _check_client_side(self):
        for render in self:
            request = render._request()
            if not (self.env.su or render.folio_id._is_workshop_side() or request.user_id == self.env.user
                    or self.env.user.has_group('base.group_system')):
                raise UserError(_('Solo la vendedora de la pieza registra la respuesta de su cliente.'))
            if render.state != 'sent':
                raise UserError(_('El %s no está esperando respuesta del cliente.', render.name))

    def action_client_approve(self):
        """El cliente aprobó: queda como la versión final (la única que se imprime)."""
        self._check_client_side()
        for render in self:
            render.sudo().write({'state': 'approved', 'decided_date': fields.Datetime.now(),
                                 'decided_by': self.env.user.id})
            folio = render.folio_id.sudo()
            folio.approved_render_id = render
            body = _('El cliente aprobó el %(render)s del folio %(code)s. Ya puede pasar a resina/casteo.',
                     render=render.name, code=folio.code)
            request = render._request()
            if request:
                request._post_notice(body, request._workshop_partners())
            folio.message_post(body=body, author_id=self.env.user.partner_id.id)
            render._close_seller_reminder(_('El cliente aprobó el %s.', render.name))
        return True

    def _client_changes(self, comment):
        """El cliente pide cambios: solo mientras la pieza no se empieza a trabajar. La siguiente
        versión será un render adicional (se cobra)."""
        self._check_client_side()
        if not (comment or '').strip():
            raise UserError(_('Escribe qué cambios pide el cliente.'))
        for render in self:
            folio = render.folio_id.sudo()
            started = folio.production_id.workorder_ids.filtered(
                lambda w: w.station_kind in STARTED_KINDS and w.state in ('progress', 'done'))
            if started:
                raise UserError(_('El folio %(code)s ya se empezó a trabajar (%(station)s): ya no se puede cambiar el '
                                  'diseño. Habla con Taller.', code=folio.code, station=started[0].workcenter_id.name))
            render.sudo().write({'state': 'changes', 'client_comment': comment, 'decided_date': fields.Datetime.now(),
                                 'decided_by': self.env.user.id})
            if folio.approved_render_id == render:
                folio.approved_render_id = False
            body = _('El cliente pidió cambios al %(render)s del folio %(code)s: %(comment)s\nLa nueva versión será un '
                     'render adicional (se cobra).', render=render.name, code=folio.code, comment=comment)
            request = render._request()
            if request:
                request._post_notice(body, request._workshop_partners())
            folio.message_post(body=body, author_id=self.env.user.partner_id.id)
            render._close_seller_reminder(_('El cliente pidió cambios al %s.', render.name))
        return True

    def action_open_changes(self):
        self.ensure_one()
        self._check_client_side()
        return {
            'type': 'ir.actions.act_window', 'name': _('Cambios que pide el cliente · %s', self.name),
            'res_model': 'folio.render.changes.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_render_id': self.id},
        }
