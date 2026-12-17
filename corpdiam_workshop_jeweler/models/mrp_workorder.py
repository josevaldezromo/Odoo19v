# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

GROUP_JEWELER = 'corpdiam_workshop_jeweler.group_workshop_jeweler'
# Lo único que el joyero escribe en su estación.
JEWELER_FIELDS = {'jeweler_work_photo'}
OPEN_STATES = ('blocked', 'ready', 'progress')


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    # Datos de la pieza para el joyero (sin precios, costos, cliente ni venta).
    jeweler_folio_code = fields.Char(related='folio_id.code', string='Nº de folio')
    jeweler_cover = fields.Image(related='folio_id.cover_image', string='Foto')
    jeweler_photo_ids = fields.Many2many(related='folio_id.photo_ids', string='Fotos de la pieza')
    jeweler_description = fields.Text(related='folio_id.description', string='Descripción')
    jeweler_specs = fields.Text(string='Especificaciones', compute='_compute_jeweler_info')
    jeweler_is_express = fields.Boolean(related='folio_id.is_express', string='Exprés')
    jeweler_commitment = fields.Date(related='folio_id.commitment_date', string='Fecha compromiso')
    jeweler_render = fields.Image(string='Render aprobado', compute='_compute_jeweler_info')
    jeweler_work_photo = fields.Image(string='Foto de tu trabajo', max_width=1600, max_height=1600, copy=False,
                                      help='Al terminar, toma la foto de la pieza como la dejas. Queda en las fotos del folio.')
    jeweler_is_current = fields.Boolean(string='Le toca', compute='_compute_jeweler_is_current',
                                        search='_search_jeweler_is_current',
                                        help='La pieza va en esta estación (las siguientes esperan).')

    @api.depends('folio_id', 'station_kind')
    def _compute_jeweler_info(self):
        for workorder in self:
            folio = workorder.sudo().folio_id
            workorder.jeweler_specs = (folio._workshop_request().specs if folio else False) or False
            workorder.jeweler_render = folio.approved_render_id.preview or False

    def _compute_jeweler_is_current(self):
        for workorder in self:
            folio = workorder.sudo().folio_id
            workorder.jeweler_is_current = bool(folio) and folio._workshop_current_workorder() == workorder.sudo()

    def _search_jeweler_is_current(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise UserError(_('Búsqueda no soportada.'))
        open_orders = self.sudo().search([('folio_id', '!=', False), ('state', 'in', OPEN_STATES)])
        current = self.browse()
        for folio in open_orders.folio_id:
            current |= folio._workshop_current_workorder()
        positive = (operator == '=') == value
        return [('id', 'in' if positive else 'not in', current.ids)]

    def write(self, vals):
        # El joyero (sin otro rol de Taller) solo sube la foto de su trabajo.
        if not self.env.su and set(vals) - JEWELER_FIELDS and self.env.user._is_workshop_jeweler_only():
            raise UserError(_('Desde tu estación solo subes la foto de tu trabajo.'))
        res = super().write(vals)
        if vals.get('jeweler_work_photo'):
            self._jeweler_photo_to_folio()
        return res

    def _jeweler_photo_to_folio(self):
        """La foto del trabajo también queda en las fotos del folio (registro, no se borra)."""
        Attachment = self.env['ir.attachment'].sudo()
        for workorder in self.filtered(lambda w: w.folio_id and w.jeweler_work_photo):
            folio = workorder.sudo().folio_id
            photo = Attachment.create({
                'name': _('Trabajo · %(station)s · %(user)s.jpg', station=workorder.workcenter_id.name,
                          user=self.env.user.name),
                'datas': workorder.jeweler_work_photo, 'res_model': 'folio.folio', 'res_id': folio.id})
            folio.write({'photo_ids': [(4, photo.id)]})

    # ------------------------------------------------------------------ botones del joyero
    def _jeweler_employee(self):
        self.ensure_one()
        employees = self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)])
        employee = employees.filtered(lambda e: e.company_id == self.company_id)[:1] or employees[:1]
        if not employee:
            raise UserError(_('Tu usuario no está ligado a un empleado de Taller. Pide que te den de alta como '
                              'joyero en Folios > Configuración > Usuarios.'))
        return employee

    def _jeweler_check_turn(self):
        self.ensure_one()
        self.check_access('write')
        if self.state in ('done', 'cancel'):
            raise UserError(_('Esta estación ya terminó.'))
        current = self.sudo().folio_id._workshop_current_workorder()
        if current != self.sudo():
            raise UserError(_('Todavía no te toca: el folio %(code)s va en «%(station)s».',
                              code=self.folio_id.code, station=current.workcenter_id.name or _('otra estación')))

    def action_jeweler_start(self):
        self.ensure_one()
        self._jeweler_check_turn()
        employee = self._jeweler_employee()
        workorder = self.sudo()
        if not workorder.employee_assigned_ids:
            workorder.employee_assigned_ids = employee
        workorder.start_employee(employee.id)
        return True

    def action_jeweler_pause(self):
        self.ensure_one()
        self.check_access('write')
        self.sudo().stop_employee([self._jeweler_employee().id])
        return True

    def action_jeweler_finish(self):
        """Terminé: cierra su tiempo y la pieza pasa a la siguiente estación."""
        self.ensure_one()
        self._jeweler_check_turn()
        if self.state != 'progress':
            raise UserError(_('Primero pulsa «Empezar».'))
        if not self.jeweler_work_photo and self.sudo().company_id.workshop_work_photo_required:
            raise UserError(_('Toma la foto de tu trabajo antes de pulsar «Terminé».'))
        workorder = self.sudo()
        workorder.button_finish()
        workorder.folio_id.message_post(body=_('%(station)s terminada por %(user)s.',
                                               station=workorder.workcenter_id.name, user=self.env.user.name),
                                        author_id=self.env.user.partner_id.id)
        return {'type': 'ir.actions.act_window_close'} if self.env.context.get('jeweler_from_form') else True
