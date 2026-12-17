# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Las etiquetas ya no salen del nombre de la opción («Ancho Argollas: N/A»), solo de lo elegido.
    folios = env['folio.folio'].with_context(active_test=False).search([])
    folios._compute_auto_tag_ids()
