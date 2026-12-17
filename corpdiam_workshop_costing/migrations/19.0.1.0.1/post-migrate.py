# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    # Faltaban reglas: los productos «Costos-*» se buscaban solo en un idioma.
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['res.company'].search([('is_workshop_company', '=', True)])._workshop_costing_setup()
