# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    config_code = fields.Char(string='Código de configuración', readonly=True,
                              help='Familia y opciones del catálogo de Taller (S-BAL-CBI-DU0…).')
    rule_notes = fields.Text(string='Para revisar en Taller', readonly=True,
                             help='Recomendaciones y notas de las reglas de fabricación que aplicaron.')

    def _folio_description(self):
        text = super()._folio_description()
        if self.rule_notes:
            text = '%s\n\n%s\n%s' % (text, _('Para revisar en Taller:'), self.rule_notes)
        return text
