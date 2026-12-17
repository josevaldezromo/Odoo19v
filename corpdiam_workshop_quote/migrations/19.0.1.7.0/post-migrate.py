# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api

from odoo.addons.corpdiam_workshop_quote import set_seller_steps


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Cómo ve la vendedora cada etapa del folio («Mis piezas»).
    set_seller_steps(env)
