{
    'name': 'Corpdiam · Mis ventas',
    'version': '19.0.2.6.1',
    'category': 'Sales',
    'summary': 'Ventas estilo HubSpot: «Nueva venta» en 2 minutos, ficha de clienta, búsqueda por teléfono, pagos con comprobante que confirma Finanzas, rutas a stock, Compras o Taller y etapas que se mueven solas',
    'description': """
La única app de las vendedoras de Didiamant y Bornmine (y sus asistentes); por dentro todo son órdenes de venta,
prospectos y solicitudes a Taller normales. En empresas con «Mis ventas» encendido, a quien solo vende se le esconden
las apps Ventas y CRM (gerentes, Finanzas, Compras y Marketing las siguen viendo).

- «Nueva» (arriba, siempre visible): Vender o Cotizar en una pantalla. La cotización va a la etapa «Cotización» con
  Enviar, PDF y «Convertir en venta».
- Prospectos: los leads que Marketing le asigna, en tablero por estado, con budget y clasificación; desde cada uno,
  Vender o Cotizar (la venta queda ligada al prospecto).
- Mis piezas de Taller (y en cada venta, su tarjeta con el avance y «pedir reentrada»).
- Desempeño: tablero con la venta total por vendedora (pastel en $ o en número), el cumplimiento de metas por
  vendedora y por equipo, el % de cierre de prospectos, los prospectos por región (plaza) y las ventas por tipo de
  producto; metas por mes de una vendedora o de un equipo (monto o número de ventas) que pone la gerente comercial
  (la líder, las de su equipo), y conversión de prospectos.

- Búsqueda por teléfono en cualquier buscador de contactos: con o sin +52, espacios o guiones.
- Ficha de clienta: datos y marketing (canal, pieza de interés, referido por, Instagram), sus ventas con etapa y el
  historial a la derecha.
- «Nueva venta» (botón arriba a la derecha, siempre visible): clienta (por teléfono o nueva, sin duplicar), tipo de
  pedido, piezas, nota y comprobante de pago, en una pantalla. Fabricación y Servicio abren el «+ Fabricación» /
  «+ Servicio» de siempre.
- Pagos: la vendedora sube el comprobante (solo registro, sin bancos). Finanzas (Alberto) los confirma en «Pagos por
  confirmar», varios de un jalón; confirmar ES la autorización. Quien vende no confirma su propio pago. Con el % de la
  empresa (70 %) la venta pasa sola a «Pago liberado», empieza a correr el tiempo prometido y se manda a su área:
  Inventario aparta en el almacén; Pedido crea la solicitud de compra para Compras (la vendedora no ve Compras);
  Fabricación y Servicio siguen el flujo de Taller. Seguimiento: solo registro (ruta por definir).
- Etapas que se mueven solas: Venta nueva → Pago por confirmar → Pago liberado → Pieza solicitada o en camino →
  Listo para entrega (stock apartado, o Valeria revisó la pieza de Taller) → Entregado (la vendedora con su
  comprobante y, si cobró, el pago de la liquidación). La vendedora no las mueve; recibe aviso en la campanita.
- Cada vendedora ve sus clientes y ventas; la asistente, las de las vendedoras que atiende; la gerente comercial y
  Finanzas, todas las de sus empresas.
- Importación de clientes de HubSpot (CSV o Excel, un archivo por vendedora), sin duplicar y repetible.

Se enciende por empresa en Ajustes > Ventas > Mis ventas.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_rollout', 'corpdiam_logistics_desk', 'corpdiam_crm_marketing', 'corpdiam_crm_marketing_dashboard', 'sale_stock', 'sale_crm', 'purchase', 'phone_validation'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/data.xml',
        'views/quick_sale_views.xml',
        'views/partner_views.xml',
        'views/sale_views.xml',
        'views/fabrication_interest_views.xml',
        'views/conversion_views.xml',
        'views/crm_lead_views.xml',
        'views/goal_views.xml',
        'views/seller_summary_views.xml',
        'views/team_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_sales_desk/static/src/new_sale_systray.js',
            'corpdiam_sales_desk/static/src/new_sale_systray.xml',
            'corpdiam_sales_desk/static/src/desk_hub.scss',
            'corpdiam_sales_desk/static/src/performance_dashboard.js',
            'corpdiam_sales_desk/static/src/performance_dashboard.xml',
            'corpdiam_sales_desk/static/src/performance_dashboard.scss',
        ],
    },
    'installable': True,
}
