# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models

ORIGINS = [
    ('paid', 'Pautado'),
    ('organic', 'Orgánico'),
    ('referral', 'Referido'),
    ('no_appointment', 'Sin cita'),
    ('other', 'Otro'),
]
BUCKETS = [
    ('open', 'En proceso'),
    ('won', 'Cerrado (venta)'),
    ('lost', 'Perdido'),
]


class CrmMktOption(models.Model):
    _inherit = 'crm.mkt.option'

    kind = fields.Selection(selection_add=[('plaza', 'Plaza')], ondelete={'plaza': 'cascade'})
    mkt_origin = fields.Selection(
        ORIGINS, string='Origen',
        help='Tipo de lead: a qué origen corresponde. Canal: el origen que se le da al contacto cuando '
             'no tiene tipo de lead (p. ej. «IG pautado» → Pautado). Vacío: sin clasificar.')
    mkt_bucket = fields.Selection(
        BUCKETS, string='Resultado', default='open',
        help='Estado del lead: si cuenta como cierre (venta), como perdido o sigue en proceso.')
