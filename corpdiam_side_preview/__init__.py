# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models

# Pantallas piloto: se encienden solas si el módulo de esa pantalla está instalado. La persona
# todavía tiene que encender «Vista previa lateral» en sus preferencias para verla.
PILOT_ACTIONS = [
    'corpdiam_folio.folio_folio_action',
    'corpdiam_folio.folio_folio_action_stage',
    'corpdiam_folio.folio_folio_action_backlog',
    'corpdiam_workshop_quote.workshop_quote_request_action',
    'corpdiam_workshop_quote.workshop_quote_request_action_quotes',
    'corpdiam_workshop_quote.workshop_quote_request_action_pieces',
    'corpdiam_workshop_quote.workshop_quote_request_action_material',
    'corpdiam_workshop_quote.workshop_quote_request_action_my_pieces',
    'stock.action_picking_tree_all',
    'crm.crm_lead_all_leads',
    'crm.crm_lead_action_pipeline',
]


def post_init_hook(env):
    actions = env['ir.actions.act_window']
    for xmlid in PILOT_ACTIONS:
        actions |= env.ref(xmlid, raise_if_not_found=False) or actions.browse()
    env['ir.config_parameter'].sudo()._side_preview_set_actions(actions.filtered(
        lambda a: a._name == 'ir.actions.act_window'))
