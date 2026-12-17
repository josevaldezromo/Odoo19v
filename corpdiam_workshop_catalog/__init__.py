# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models


def post_init_hook(env):
    """Pone los códigos del catálogo (BB, CBI, DU0…) a las opciones que ya existen, por nombre,
    y la familia (S, H, CH…) a cada fabricación. Solo llena lo vacío: no cambia nada a mano."""
    env['product.attribute']._workshop_assign_codes()
    env['product.template']._workshop_assign_family()
