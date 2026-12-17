# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Talla, piedra y corte de la venta y del sobre en los folios que ya existen.
    env['folio.folio'].with_context(active_test=False).search([('quote_request_ids', '!=', False)]) \
        ._workshop_refresh_spec_tags()
