# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api

from odoo.addons.corpdiam_sale_quote_validity import grant_price_group_to_admins


def migrate(cr, version):
    grant_price_group_to_admins(api.Environment(cr, SUPERUSER_ID, {}))
