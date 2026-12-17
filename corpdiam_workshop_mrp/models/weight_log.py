# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

WEIGHT_KINDS = [('cast', 'Oro vaciado'), ('final', 'Peso final')]


class FolioWeightLog(models.Model):
    """Bitácora de pesos: cada vez que se registra un peso, con la foto de la báscula (el folio visible),
    quién pesó y cuándo. Sustituye al grupo de WhatsApp de pesos."""
    _name = 'folio.weight.log'
    _description = 'Registro de peso con foto'
    _order = 'create_date desc, id desc'

    folio_id = fields.Many2one('folio.folio', string='Folio', required=True, index=True, ondelete='cascade')
    folio_code = fields.Char(related='folio_id.code', string='Nº de folio')
    kind = fields.Selection(WEIGHT_KINDS, string='Qué se pesó', required=True)
    weight = fields.Float(string='Peso (g)', digits=(12, 3))
    photo = fields.Image(string='Foto de la báscula', max_width=1600, max_height=1600)
    user_id = fields.Many2one('res.users', string='Pesó', default=lambda self: self.env.user, readonly=True)
    workshop_id = fields.Many2one(related='folio_id.workshop_id', string='Taller')
