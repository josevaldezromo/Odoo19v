{
    'name': 'Corpdiam · Folio operativo',
    'version': '19.0.1.25.0',
    'category': 'Manufacturing',
    'summary': 'Folio único de pieza compartido por todas las empresas del grupo, con reentradas',
    'description': """
Folio único de pieza compartido por todas las empresas del grupo.

- Numeración por empresa (prefijo). Cada empresa ve solo sus folios (en «Tablero por
  etapa»); Taller y el administrador de folios ven los de todas.
- Reentradas con sufijo, motivo, usuario y fecha; no se editan ni se borran.
- Fase A: etapas configurables (solo Taller cambia de etapa), tablero por empresa de solo
  lectura, etiquetas automáticas a partir de la descripción, fotos que no se pueden
  quitar, y candado para salir de la etapa de captura (descripción mínima y 3 fotos).
- Panel Folios > Configuración > Usuarios para asignar el rol sin modo desarrollador,
  y vista previa (miniatura de la primera foto) en las tarjetas.

- Taller: tablero por etapa, backlog por taller (Mississippi / Reforma), planeación de dos
  semanas (Gantt), traslados con bitácora y cambio de custodia, filtros de histórico y
  catálogo de diseños con búsqueda por estilo.

- El material que la empresa entrega a Taller (diamantes, melees) se lleva en Inventario
  desde «Cotizaciones a Taller» (traslados internos a la ubicación «En Taller»).

- Piezas hermanas: la base y sus continuaciones (D00223, D00223.1…) se ven ligadas («Va junto con»).

Sin enlaces con Ventas, Proyectos, Compras, Pagos ni Costos (fases posteriores).
- Marcas de colores de la columna A del Drive de Taller: semipreciosa (amarillo), pieza externa (azul), oro a entregar (verde) y grabado (naranja); se encienden solas con la descripción.
- Resumen de una línea («Anillo Solitario // Talla 7 // Oro Amarillo 14K») en la lista, para exportar, e impresión «Histórico compacto» de los folios seleccionados.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'web_gantt'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/folio_stage_data.xml',
        'data/folio_tag_data.xml',
        'data/folio_workshop_data.xml',
        'data/folio_workshop_rules.xml',
        'data/folio_cron.xml',
        'views/folio_stage_views.xml',
        'views/folio_workshop_views.xml',
        'views/folio_tag_views.xml',
        'views/folio_views.xml',
        'views/folio_reentry_views.xml',
        'views/folio_transfer_views.xml',
        'views/res_company_views.xml',
        'views/res_users_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
        'data/menu_icons.xml',
        'report/folio_history_report.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_folio/static/src/corpdiam_ui.scss',
            'corpdiam_folio/static/src/folio.scss',
            'corpdiam_folio/static/src/folio_photos_field.js',
            'corpdiam_folio/static/src/folio_photos_field.xml',
            'corpdiam_folio/static/src/counted_text_field.js',
            'corpdiam_folio/static/src/counted_text_field.xml',
            'corpdiam_folio/static/src/stage_board.js',
            'corpdiam_folio/static/src/stage_board.xml',
        ],
    },
    'application': True,
    'installable': True,
}
