# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models


def post_init_hook(env):
    """Si está la vista rápida, «Contactos del mes» la trae encendida."""
    params = env['ir.config_parameter']
    action = env.ref('corpdiam_crm_marketing.crm_lead_action_mkt_month', raise_if_not_found=False)
    if action and hasattr(params, '_side_preview_set_actions'):
        actions = env['ir.actions.act_window'].browse(params._side_preview_action_ids())
        params._side_preview_set_actions(actions | action)
