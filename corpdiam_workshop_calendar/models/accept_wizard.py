# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import api, fields, models

from odoo.addons.corpdiam_workshop_quote.models.workshop_rules import skip_sunday


class WorkshopAcceptWizard(models.TransientModel):
    _inherit = 'workshop.accept.wizard'

    work_category_id = fields.Many2one('folio.work.category', string='Tipo de trabajo',
                                       compute='_compute_work_category_id')
    lead_days = fields.Integer(string='Días de programación', compute='_compute_lead_days')

    def _compute_work_category_id(self):
        for wizard in self:
            wizard.work_category_id = wizard.request_id.folio_id.sudo().work_category_id

    @api.depends('workshop_id')
    def _compute_lead_days(self):
        for wizard in self:
            wizard.lead_days = wizard._lead_days()

    def _lead_days_on(self):
        return self.env['res.company']._workshop_calendar_company().workshop_lead_days_enabled

    def _lead_days(self):
        """Días del SOP: los del tipo de trabajo (Argolla 7, Churumbela 10…) o, si no tiene, los del taller."""
        if not self._lead_days_on():
            return 0
        category = self.request_id.folio_id.sudo().work_category_id
        return category.lead_days or self.workshop_id.sudo().lead_days

    def _internal_target(self, commitment):
        """Meta interna: lo que Taller se da por tipo de trabajo, si llega antes que compromiso − colchón."""
        target = super()._internal_target(commitment)
        days = self._lead_days()
        if days and not self.is_express:
            start = fields.Date.to_date(self.planned_date_start) or fields.Date.context_today(self)
            programmed = skip_sunday(start + timedelta(days=days), self.request_id.sudo().company_id)
            if start <= programmed < target:
                target = programmed
        return target

    @api.model
    def _category_workshop(self, folio):
        """Taller del tipo de trabajo (por ejemplo, churumbelas a Reforma). El 18k ya va a su taller."""
        folio = folio.sudo()
        if not folio or not self._lead_days_on() or folio._is_18k():
            return self.env['folio.workshop']
        workshop = folio.work_category_id.workshop_id
        return workshop if workshop.active else self.env['folio.workshop']

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'workshop_id' in fields_list and not self.env.context.get('default_workshop_id'):
            request = self.env['workshop.quote.request'].browse(values.get('request_id'))
            workshop = self._category_workshop(request.folio_id)
            if workshop:
                values['workshop_id'] = workshop.id
        return values

    @api.onchange('workshop_id')
    def _onchange_workshop_lead_days(self):
        # Otro taller, otros días: se recalcula la meta interna (o se propone el compromiso si no hay).
        if not self.workshop_id:
            return
        if self.commitment_date:
            self.planned_date_end = self._internal_target(self.commitment_date)
        elif self._lead_days():
            company = self.request_id.sudo().company_id
            start = fields.Date.to_date(self.planned_date_start) or fields.Date.context_today(self)
            end = skip_sunday(start + timedelta(days=self._lead_days()), company)
            self.planned_date_end = end
            self.commitment_date = end + timedelta(days=company.workshop_buffer_days)

    def action_accept(self):
        # Taller escribe el folio con permisos de sistema; el cupo se revisa con los de quien autoriza.
        folio = self.request_id.folio_id
        if folio:
            folio._check_plan_change({'planned_date_end': self.planned_date_end,
                                      'planned_date_start': self.planned_date_start})
        return super().action_accept()
