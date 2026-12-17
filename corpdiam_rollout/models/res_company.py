# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models


class ResCompany(models.Model):
    _inherit = 'res.company'

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('corpdiam_rollout_no_sync'):
            self._corpdiam_rollout_follow(vals)
        return res

    def _corpdiam_rollout_follow(self, vals):
        """Si alguien mueve el interruptor en Ajustes, el mapa lo refleja (apagado = Apagado; encendido = Todas,
        o se queda en Piloto si ya estaba)."""
        features = self.env['corpdiam.feature'].sudo().search([('company_field', 'in', list(vals))])
        if not features:
            return
        Line = self.env['corpdiam.feature.company'].sudo().with_context(corpdiam_rollout_no_sync=True)
        for line in Line.search([('feature_id', 'in', features.ids), ('company_id', 'in', self.ids)]):
            on = bool(vals[line.feature_id.company_field])
            if not on and line.mode != 'off':
                line.mode = 'off'
            elif on and line.mode == 'off':
                line.mode = 'all'
