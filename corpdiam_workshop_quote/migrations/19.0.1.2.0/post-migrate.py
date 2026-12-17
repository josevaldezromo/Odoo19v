# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Piezas ya autorizadas: su costo real arranca con lo cotizado.
    env['workshop.quote.request'].search([('state', '=', 'accepted')])._start_final_cost()
