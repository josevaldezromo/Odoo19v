# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, models


class WorkshopAcceptWizard(models.TransientModel):
    _inherit = 'workshop.accept.wizard'

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        request = self.env['workshop.quote.request'].browse(values.get('request_id'))
        if request.is_reentry and 'needs_render' in fields_list:
            values['needs_render'] = False  # un servicio no se rediseña
        return values

    def action_accept(self):
        """Reentrada: la pieza vuelve a la cola de Taller con una orden de servicio nueva; la orden
        original queda de historial (sigue ligada al folio desde la orden)."""
        request = self.request_id
        if request.is_reentry:
            folio = request.folio_id.sudo()
            if folio.production_id.state in ('done', 'cancel'):
                folio.production_id = False
            queue = self.env['folio.stage'].search([('is_queue', '=', True)], limit=1)
            if queue:
                folio.stage_id = queue
        return super().action_accept()
