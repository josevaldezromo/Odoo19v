# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models


class WorkshopAcceptWizard(models.TransientModel):
    _inherit = 'workshop.accept.wizard'

    needs_render = fields.Boolean(string='Lleva render',
                                  help='Se diseña en render y el cliente aprueba la versión antes de resina y casteo.')

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        request = self.env['workshop.quote.request'].browse(values.get('request_id'))
        if request and 'needs_render' in fields_list:
            text = ' '.join(filter(None, [request.product_tmpl_id.sudo().name, request.specs, request.notes])).lower()
            values['needs_render'] = 'render' in text or 'diseño' in text
        return values

    def action_accept(self):
        res = super().action_accept()
        folio = self.request_id.folio_id.sudo()
        folio.needs_render = self.needs_render
        folio._workshop_create_production(self.workshop_id, self.planned_date_start)
        return res
