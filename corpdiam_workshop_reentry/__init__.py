# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models
from . import wizard


def post_init_hook(env):
    # Plantilla de servicio en Taller y oro/merma/render solo para piezas nuevas.
    env['res.company'].search([('is_workshop_company', '=', True)])._workshop_reentry_setup()
