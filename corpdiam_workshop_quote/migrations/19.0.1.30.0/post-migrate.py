# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api

from odoo.addons.corpdiam_workshop_quote.wizard.fabrication_wizard import client_specs


def migrate(cr, version):
    """Cotizaciones abiertas: la descripción de la pieza pasa a la versión compacta del cliente. Solo si la
    vendedora no la cambió (todavía empieza con la descripción que se mandó a Taller)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    requests = env['workshop.quote.request'].search([('sale_line_id.order_id.state', 'in', ('draft', 'sent')),
                                                      ('specs', '!=', False)])
    for request in requests:
        line = request.sale_line_id
        if line.name and line.name.startswith(request.specs):
            line.name = client_specs(request.specs) + line.name[len(request.specs):]
