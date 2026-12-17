# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models
from . import wizard


def post_init_hook(env):
    env['product.template']._classify_workshop_kind()
    env['product.template']._classify_workshop_piece_type()
    env['product.attribute']._classify_workshop_attributes()
    env['product.attribute']._classify_workshop_steps()
    # La empresa «Taller» (con prefijo de folio) es la que fabrica.
    taller = env['res.company'].search([('name', '=ilike', 'taller'), ('folio_prefix', '!=', False)], limit=1)
    if taller:
        taller.is_workshop_company = True
    # Ubicaciones «En Taller» / «Montado en piezas» y la operación «Material a Taller».
    env['res.company'].search([('folio_prefix', '!=', False), ('is_workshop_company', '=', False)]) \
        ._workshop_material_setup(strict=False)
    mark_certified_stone_categories(env)
    set_seller_steps(env)


def set_seller_steps(env):
    """Etapas del folio → lo que ve la vendedora. Se puede cambiar en Folios > Configuración > Etapas."""
    steps = {'stage_design': 'design', 'stage_done': 'quality', 'stage_delivered': 'ready'}
    for xmlid, step in steps.items():
        stage = env.ref('corpdiam_folio.%s' % xmlid, raise_if_not_found=False)
        if stage and not stage.seller_step:
            stage.seller_step = step
    env['workshop.quote.request'].search([])._compute_seller_step()


def mark_certified_stone_categories(env):
    """Las categorías de diamantes piden número de serie y corte al entregarlos a Taller."""
    env['product.category'].search([('name', '=ilike', 'diamantes%')]).workshop_requires_serial_cut = True
