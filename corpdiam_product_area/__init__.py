# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models


def _post_init_classify(env):
    env['product.template']._cd_classify_taller_products()
