# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class WorkshopQualityRejectWizard(models.TransientModel):
    """El check no pasa: se agrega una estación de retrabajo (la pieza vuelve ahí) y el check espera."""
    _name = 'workshop.quality.reject.wizard'
    _description = 'Regresar pieza a Taller'

    folio_id = fields.Many2one('folio.folio', required=True, readonly=True)
    company_id = fields.Many2one('res.company', compute='_compute_company_id')
    workcenter_id = fields.Many2one(
        'mrp.workcenter', string='Regresa a', required=True,
        domain="[('company_id', '=', company_id), ('station_kind', 'in', ('fabrication', 'setting', 'finishing', 'plating'))]")
    reason = fields.Text(string='¿Qué hay que corregir?', required=True)

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        values.setdefault('folio_id', self.env.context.get('default_folio_id'))
        return values

    @api.depends('folio_id')
    def _compute_company_id(self):
        for wizard in self:
            wizard.company_id = wizard.folio_id.sudo().production_id.company_id

    def action_reject(self):
        self.ensure_one()
        folio = self.folio_id
        folio._check_station_user()
        if not (self.reason or '').strip():
            raise UserError(_('Escribe qué hay que corregir.'))
        check = folio.sudo()._workshop_current_workorder()
        if not check or check.station_kind != 'quality':
            raise UserError(_('El folio %s no está en un check de calidad.', folio.code))
        if check.state == 'progress':
            check.end_previous()
            check.state = 'ready'
        production = check.production_id
        # Sin operación de la plantilla: queda antes de las demás y es la estación actual.
        rework = self.env['mrp.workorder'].sudo().create({
            'name': _('Retrabajo: %s', self.workcenter_id.name), 'production_id': production.id,
            'workcenter_id': self.workcenter_id.id, 'product_uom_id': production.product_uom_id.id,
            'duration_expected': self.workcenter_id.workshop_default_minutes,
            'workshop_rework_reason': self.reason, 'workshop_rework_check_id': check.workcenter_id.id,
        })
        rework.blocked_by_workorder_ids = False
        rework.state = 'ready'
        body = _('✘ %(check)s no pasó (%(user)s): %(reason)s\nRegresa a «%(station)s».',
                 check=check.workcenter_id.name, user=self.env.user.name, reason=self.reason,
                 station=rework.workcenter_id.name)
        folio.sudo().message_post(body=body, author_id=self.env.user.partner_id.id)
        folio.sudo()._workshop_sync_stage()
        folio._workshop_notify_checks(done_feedback=_('No pasó: %s', self.reason))
        return True
