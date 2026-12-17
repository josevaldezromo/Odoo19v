# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.fields import Command

from ..models.stock_lot import SHAPE_TO_CUT


class WorkshopEnvelopeWizard(models.TransientModel):
    _inherit = 'workshop.envelope.wizard'

    vault_note = fields.Char(readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'line_ids' not in fields_list or res.get('line_ids'):
            return res
        request = self.env['workshop.quote.request'].browse(
            res.get('request_id') or self.env.context.get('default_request_id'))
        lines = request._workshop_vault_envelope_lines() if request else []
        if lines:
            res['line_ids'] = [Command.create(vals) for vals in lines]
            res['vault_note'] = _('Ya están las piedras que se vendieron en %s. Quita las que no van en esta pieza.',
                                  request.sudo().sale_order_id.name)
        return res


class WorkshopEnvelopeWizardLine(models.TransientModel):
    _inherit = 'workshop.envelope.wizard.line'

    @api.onchange('lot_id')
    def _onchange_lot(self):
        super()._onchange_lot()
        cut = SHAPE_TO_CUT.get(self.lot_id.gem_shape) if self.lot_id else False
        if cut and self.company_id.workshop_vault_enabled:
            self.stone_cut = cut
