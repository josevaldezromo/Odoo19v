# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_work_photo_required = fields.Boolean(
        string='Foto del trabajo del joyero', default=True,
        help='Para pulsar «Terminé» en «Mi estación», el joyero toma la foto de su trabajo; queda en las fotos del folio.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    workshop_work_photo_required = fields.Boolean(related='company_id.workshop_work_photo_required', readonly=False)
