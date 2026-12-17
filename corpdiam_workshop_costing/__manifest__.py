{
    'name': 'Corpdiam · Calidad, costeo y factura de Taller',
    'version': '19.0.1.2.5',
    'category': 'Manufacturing',
    'summary': 'Checks de Calidad, Dra y Admin con firma; costeo automático con los productos «Costos-…» y factura a la empresa',
    'description': """
Fase 4 de Taller, sobre Ventas, Fabricación y Contabilidad nativas:

- Checks de calidad (Calidad, Check Dra, Check Admin): cada estación puede decir quién la firma
  (Fabricación > Configuración > Centros de trabajo > «Firman este check»). Si la pieza no pasa,
  «Regresar a Taller» agrega una estación de retrabajo con el motivo y el check espera.
- Costeo y revisión: al terminar Calidad, la venta de Taller se llena sola con los productos
  «Costos-…» según reglas por empresa (Folios > Configuración > Reglas de costeo): oro y merma
  por peso, render por versión, montado y platinado si pasó por esa estación, exprés, mano de obra.
  Taller la ajusta en la venta (nativa) y la recalcula si hace falta.
- Check Admin pide el costeo listo. Al cerrar el costo se confirma la venta de Taller (la regla
  entre empresas crea la compra) y queda la factura en borrador para Administración.
- Avisos: quien firma un check recibe una actividad «Firmar …» cuando la pieza llega ahí.
- Folios > Incidencias: retrabajos, material perdido o roto, material extra y garantías, por área.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_mrp', 'sale_management', 'account'],
    'data': [
        'security/ir.model.access.csv',
        'views/cost_rule_views.xml',
        'views/mrp_views.xml',
        'views/request_views.xml',
        'views/folio_views.xml',
        'views/incident_views.xml',
        'wizard/quality_reject_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
