{
    'name': 'Corpdiam · Marketing en CRM',
    'version': '19.0.1.1.0',
    'category': 'Sales/CRM',
    'summary': 'Budget, clasificación por rango, tipo de lead, canal, pieza de interés y estado (como en HubSpot)',
    'description': """
Lo que Marketing capturaba en HubSpot, dentro del CRM de Odoo:

- Budget del cliente y clasificación automática por rango (Basic, Premium, VIP…). Los rangos
  los ajusta la administradora de Marketing en CRM > Configuración > Clasificación por budget.
- Tipo de lead, Canal, Pieza de interés y Estado del lead: listas que Marketing edita sin
  programar (CRM > Configuración > Opciones de marketing).
- Empresa del lead (Bornmine, Didiamant…) a la vista en tarjetas, listas y formulario.
- «Contactos del mes»: lista con filtros de este mes, mes pasado y míos.
- Ticket de venta (lo que vendió la asesora, de las ventas confirmadas del lead) y análisis
  por asesora: solo la administradora de Marketing.
- Se enciende por empresa (Ajustes > CRM > Marketing) y por persona (grupos Marketing).
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['crm', 'sale_crm'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/mkt_option_data.xml',
        'data/mkt_tier_data.xml',
        'views/mkt_config_views.xml',
        'views/crm_lead_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
