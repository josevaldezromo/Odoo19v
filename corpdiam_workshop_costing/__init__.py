# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models
from . import wizard


def post_init_hook(env):
    # Reglas de costeo de partida y «Check Admin pide el costeo» en la(s) empresa(s) Taller.
    env['res.company'].search([('is_workshop_company', '=', True)])._workshop_costing_setup()
