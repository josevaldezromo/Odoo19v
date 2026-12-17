# Desarrollado por Carolina Ruiz (Corpdiam).
from . import models

# Origen implícito de los canales y resultado de cada estado del lead (Marketing lo puede cambiar
# en CRM > Configuración > Opciones de marketing).
CHANNEL_ORIGIN = {
    'opt_channel_ig_organico': 'organic',
    'opt_channel_ig_pautado': 'paid',
    'opt_channel_google_ads': 'paid',
    'opt_channel_referred': 'referral',
    'opt_channel_walk_ins': 'no_appointment',
}
LEAD_TYPE_ORIGIN = {
    'opt_lead_type_pautado': 'paid',
    'opt_lead_type_organico': 'organic',
    'opt_lead_type_referido': 'referral',
    'opt_lead_type_sin_cita': 'no_appointment',
    'opt_lead_type_otro': 'other',
}
STATUS_BUCKET = {
    'opt_status_cerrado': 'won',
    'opt_status_ganado': 'won',
    'opt_status_no_contesta': 'lost',
    'opt_status_nunca_contesto': 'lost',
    'opt_status_no_interesado': 'lost',
    'opt_status_fuera_de_presupuesto': 'lost',
    'opt_status_carrito_abandonado': 'lost',
    'opt_status_no_encontro_lo_que_buscaba': 'lost',
    'opt_status_compro_en_otro_lugar': 'lost',
    'opt_status_perdido': 'lost',
}


def post_init_hook(env):
    for xmlids, field in ((CHANNEL_ORIGIN, 'mkt_origin'), (LEAD_TYPE_ORIGIN, 'mkt_origin'),
                          (STATUS_BUCKET, 'mkt_bucket')):
        for xmlid, value in xmlids.items():
            option = env.ref('corpdiam_crm_marketing.%s' % xmlid, raise_if_not_found=False)
            if option:
                option[field] = value
    env['crm.lead'].with_context(active_test=False).search([])._compute_mkt_dashboard_fields()
