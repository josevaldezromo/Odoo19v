{
    'name': 'Corpdiam · Tablero de Marketing y ventas',
    'version': '19.0.1.0.1',
    'category': 'Sales/CRM',
    'summary': 'El reporte de dirección de Marketing dentro de Odoo: resumen, plazas, canales, origen, '
               'embudo, área comercial, por empresa y control de datos',
    'description': """
El reporte que Marketing armaba con los exports de HubSpot, ahora en vivo con los datos del CRM:

- Resumen: ventas, inversión en pauta, leads calificados, pauta por cierre, ventas sobre pauta,
  evolución mensual y resultados por mes.
- Plazas y piezas, Canales (canal × origen, pendientes por canal), Origen y embudo (pauta contra
  orgánico), Área comercial (por asesora), Por empresa (Didiamant, CDMX, Bornmine…) y
  Qué revisar (avisos automáticos).
- Fuentes y control: duplicados, contactos sin canal, sin origen, sin plaza, cerrados sin monto…
- Cada número abre la lista de contactos que lo forman (los datos en crudo, exportables).
- Pauta del mes y cifras de los resúmenes mensuales en CRM > Marketing > Resultados por mes.
- Solo la administradora de Marketing; se enciende por empresa (Ajustes > CRM > Marketing).
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_crm_marketing'],
    'data': [
        'security/ir.model.access.csv',
        'views/mkt_month_views.xml',
        'views/crm_lead_views.xml',
        'views/res_config_settings_views.xml',
        'views/dashboard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_crm_marketing_dashboard/static/src/mkt_dashboard.scss',
            'corpdiam_crm_marketing_dashboard/static/src/mkt_dashboard.js',
            'corpdiam_crm_marketing_dashboard/static/src/mkt_dashboard.xml',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
