# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # La talla escrita en la descripción («talla 6») ahora también es etiqueta.
    folios = env['folio.folio'].with_context(active_test=False).search([])
    folios._compute_auto_tag_ids()
