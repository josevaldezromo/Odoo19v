{
    'name': 'Corpdiam · Vigencia de cotizaciones (precio del oro)',
    'version': '19.0.1.3.1',
    'category': 'Sales',
    'summary': 'Cotizaciones con vigencia en horas por la volatilidad del oro y del diamante, con leyenda',
    'description': """
Vigencia de cotizaciones por horas (24 h por defecto), por la volatilidad del precio del oro
y del diamante.

- La vigencia empieza al crear la cotización y se reinicia al enviarla por primera vez y cuando
  quien ajusta precios la revisa.
- Vencida, no se puede confirmar (ni desde el portal) hasta recotizar.
- App «Cotizaciones y precios» (solo el permiso «Cotizaciones y precios (Taller)»; al instalar se da a los
  administradores): lista única de cotizaciones vencidas o por vencer de todas las empresas,
  pantalla sencilla para escribir los precios y darles vigencia nueva, recalcular con la lista
  de precios o autorizar el precio vencido. Los administradores agregan personas en
  Cotizaciones y precios > Quién tiene acceso.
- Cada cambio de precio en una cotización abierta queda en su historial.
- Leyenda configurable por empresa en el PDF de la cotización y aviso de color en pantalla.
- Ajustes > Ventas: horas de vigencia (0 = sin vigencia por horas) y texto de la leyenda.
- Los pedidos que crea Odoo entre empresas (regla intercompañía) no se bloquean.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['sale'],
    'data': [
        'security/security.xml',
        'views/res_config_settings_views.xml',
        'views/sale_order_views.xml',
        'report/sale_report_templates.xml',
        'views/price_review_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
