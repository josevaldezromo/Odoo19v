{
    'name': 'Corpdiam · Almacén y entregas',
    'version': '19.0.1.0.2',
    'category': 'Inventory',
    'summary': 'La mesa de Valeria: revisión de piezas de Taller, «Listo para entrega», entrega de la vendedora, sobre de regreso, recepciones por origen, melees por cajón y resurtido',
    'description': """
Lo que necesita la encargada del material (Valeria) para llevar las piezas de Taller a la clienta y el stock:

- De Taller a la clienta (cada paso con su nombre):
  Taller termina la pieza (última estación) → «Terminada por Taller · por revisar» → Valeria la revisa con
  checklist y foto → «Listo para entrega» (aviso y actividad a la vendedora) → la vendedora la entrega y
  registra su comprobante y liquidación (solo registro) → «Regresa el sobre» (fecha límite, aviso si se atrasa)
  → Valeria recibe el sobre (con lo que Taller haya puesto de más) → cerrada. Si algo no está bien, Valeria
  la regresa a Taller con el motivo y Taller la marca «Corregida». El QR del sobre abre el folio con el botón.
- Comisiones: la venta sabe si ya regresaron todos sus sobres (lo usa el puente con Comisiones).
- Recepciones por origen: Taller, Corpdiam (Itzel) y proveedores, cada uno en su columna; lo de Taller y Corpdiam
  entra a «Recibido de…» y se pasa a Existencias.
- Melees por cajón: Valeria recibe la bolsa en quilates, la cuenta («1.00 ct, tamaño A, 98 piezas») y entra en
  piezas a su cajón con código; aviso cuando un tamaño baja de su mínimo. No cambia los lotes de Corpdiam.
- Vendidos y resurtidos: lo vendido por categoría y periodo; listas de favoritos (top N del periodo + estrella),
  mínimo en stock y solicitud de compra para resurtir.

Cada parte se enciende por empresa en Ajustes > Taller > Almacén y entregas.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_quote', 'purchase', 'sale_stock'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'data/cron.xml',
        'views/handoff_views.xml',
        'views/stock_views.xml',
        'views/melee_views.xml',
        'views/restock_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
}
