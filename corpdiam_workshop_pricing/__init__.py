# Desarrollado por Carolina Ruiz (Corpdiam).
from . import controllers
from . import models


def post_init_hook(env):
    # Se enciende en la(s) empresa(s) Taller que ya existen (una empresa nueva la trae apagada).
    env['res.company'].search([('is_workshop_company', '=', True)]).workshop_price_sheet_enabled = True
    # Las solicitudes que todavía no tienen precio reciben su hoja con los renglones precargados.
    requests = env['workshop.quote.request'].search([('state', 'in', ('draft', 'requested'))])
    requests._ensure_price_sheet()
