# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api

from odoo.addons.corpdiam_workshop_quote.wizard.fabrication_wizard import order_specs


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Descripción en el orden de Taller (minuta con la Dra.) en las solicitudes que todavía se cotizan.
    for request in env['workshop.quote.request'].search([('state', 'in', ('draft', 'requested', 'quoted'))]):
        ordered = order_specs(request.specs)
        if request.specs and ordered != request.specs:
            request.with_context(tracking_disable=True).write({'specs': ordered})
