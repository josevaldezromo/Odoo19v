# Desarrollado por Carolina Ruiz (Corpdiam).
from . import controllers
from . import models
from . import wizard


def post_init_hook(env):
    # Estaciones, plantilla general y etapas para la empresa Taller.
    env['res.company'].search([('is_workshop_company', '=', True)])._workshop_mrp_setup()
