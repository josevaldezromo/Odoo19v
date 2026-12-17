# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

OPTION_KINDS = [
    ('lead_type', 'Tipo de lead'),
    ('channel', 'Canal'),
    ('piece', 'Pieza de interés'),
    ('status', 'Estado del lead'),
]


class CrmMktOption(models.Model):
    """Opciones de los desplegables de Marketing. Marketing las agrega, ordena o archiva."""
    _name = 'crm.mkt.option'
    _description = 'Opción de marketing'
    _order = 'kind, sequence, id'

    name = fields.Char(string='Opción', required=True, translate=False)
    kind = fields.Selection(OPTION_KINDS, string='Lista', required=True, index=True)
    sequence = fields.Integer(string='Orden', default=10)
    color = fields.Integer(string='Color')
    active = fields.Boolean(string='Activa', default=True)

    _name_kind_unique = models.Constraint('unique(kind, name)', 'Esa opción ya existe en esa lista.')
