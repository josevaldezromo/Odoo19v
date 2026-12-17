# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Material en Inventario: ubicaciones y operación por empresa que vende.
    env['res.company'].search([('folio_prefix', '!=', False), ('is_workshop_company', '=', False)]) \
        ._workshop_material_setup(strict=False)
    # Piezas ya cotizadas: el precio de Taller queda en la línea como «Precio de Taller»
    # (el precio al cliente que ya tenían no se toca).
    requests = env['workshop.quote.request'].search([('state', 'in', ('quoted', 'won', 'accepted', 'closed'))])
    for request in requests:
        request.sale_line_id.workshop_cost = request.workshop_price
