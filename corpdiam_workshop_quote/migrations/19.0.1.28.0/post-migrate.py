# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Nuevo paso «Por enviar a Taller»: las piezas en borrador ya no dicen «Cotizando con Taller»."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['workshop.quote.request'].search([])._compute_seller_step()
