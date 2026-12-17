{
    'name': 'Corpdiam · Reentradas de piezas',
    'version': '19.0.1.0.2',
    'category': 'Sales',
    'summary': 'La vendedora pide la reentrada de una pieza entregada; Valeria la recibe, Taller la trabaja con su orden de servicio, la costea y se factura',
    'description': """
Fase 5 de Taller, con el mismo camino de una pieza nueva (cotización, material, estaciones, costeo):

1. La vendedora la pide desde Ventas («Mis piezas» > archivo, o Ventas > Pedir reentrada): folio,
   servicio (cambio de talla, reparación…), motivo y fotos. Cambio del cliente = se cobra; garantía
   (falla de Taller) = sin costo.
2. Se crea la cotización del cliente ligada al mismo folio: la que se cobra va a Taller por precio;
   la garantía sale en $0 y se confirma sola.
3. La encargada del material confirma que llegó la pieza y nace la reentrada (folio-A, -B… del
   cliente; folio-0 garantía; regla provisional de Folios).
4. Taller la ve en su bandeja con el motivo y, al autorizar, se crea la orden de fabricación de
   servicio (plantilla de servicio: sin render ni casteo). La orden original queda de historial.
5. Costeo con los mismos «Costos-…» (oro, merma y render solo en piezas nuevas, salvo que Taller los
   agregue) y factura. La garantía no genera venta de Taller ni factura.

Se enciende o apaga por empresa en Ajustes > Taller.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_costing'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/reentry_wizard_views.xml',
        'views/request_views.xml',
        'views/cost_rule_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
