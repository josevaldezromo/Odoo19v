# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # El resumen de una línea quita ahora «(N/A, N/A)», «Fabricación» sin «de» y renglones repetidos.
    folios = env['folio.folio'].with_context(active_test=False).search([])
    folios._compute_summary()
