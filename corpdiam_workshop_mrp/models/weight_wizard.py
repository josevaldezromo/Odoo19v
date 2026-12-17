# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.exceptions import UserError

from .weight_log import WEIGHT_KINDS


class FolioWeightWizard(models.TransientModel):
    """Taller (Anahí) pesa la pieza: el peso y la foto de la báscula con el folio y el sobre visibles."""
    _name = 'folio.weight.wizard'
    _description = 'Registrar peso con foto'

    folio_id = fields.Many2one('folio.folio', required=True, ondelete='cascade')
    folio_code = fields.Char(related='folio_id.code')
    kind = fields.Selection(WEIGHT_KINDS, string='Qué se pesa', required=True, default='final')
    weight = fields.Float(string='Peso (g)', digits=(12, 3), required=True)
    photo = fields.Image(string='Foto de la báscula', max_width=1600, max_height=1600,
                         help='Que se vean la báscula, el número de folio y el sobre.')
    photo_required = fields.Boolean(compute='_compute_photo_required')

    def _compute_photo_required(self):
        for wizard in self:
            company = wizard.folio_id.sudo().production_id.company_id or self.env.company
            wizard.photo_required = company.workshop_weight_photo_required

    def action_save(self):
        self.ensure_one()
        if self.weight <= 0:
            raise UserError(_('Escribe el peso en gramos.'))
        if self.photo_required and not self.photo:
            raise UserError(_('Falta la foto de la báscula (con el folio y el sobre visibles).'))
        fields_map = {'cast': ('gold_weight_cast', 'weight_photo_cast'),
                      'final': ('gold_weight_final', 'weight_photo_final')}
        weight_field, photo_field = fields_map[self.kind]
        vals = {weight_field: self.weight}
        if self.photo:
            vals[photo_field] = self.photo
        self.folio_id.write(vals)
        return {'type': 'ir.actions.act_window_close'}
