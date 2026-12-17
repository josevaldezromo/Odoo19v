# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api

from odoo.addons.corpdiam_workshop_quote import mark_certified_stone_categories


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Diamantes (Lab y Nat): al entregarlos en el sobre se pide número de serie y corte.
    mark_certified_stone_categories(env)
