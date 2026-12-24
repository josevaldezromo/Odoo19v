{
    'name': 'Corpdiam · Estaciones de Taller (Fabricación)',
    'version': '19.0.1.7.0',
    'category': 'Manufacturing',
    'summary': 'Cada folio con su orden de fabricación: estaciones de Mississippi y Reforma, render aprobado, casteo y pesos de oro',
    'description': """
Fase 2 de Taller sobre Fabricación nativa de Odoo (órdenes y operaciones):

- Estaciones (centros de trabajo) de Mississippi y Reforma: validación, diseño/render, impresión
  de resina, casteo, fabricación, montado, acabados, rodinado, calidad, check Dra, check Admin y
  listo para entrega (LPE). Se editan en Fabricación > Configuración > Centros de trabajo.
- Al «Autorizar y poner fechas» se crea la orden de fabricación del folio con su plantilla
  (lista de materiales con operaciones); la fabricación va al taller elegido.
- El folio avanza solo de etapa según la estación en la que va; la vendedora lo ve en «Mis piezas».
- Ninguna pieza que lleva render entra a resina, casteo o fabricación sin la versión aprobada por el
  cliente; los cambios de diseño crean una versión nueva (render adicional, se cobra).
- Las estaciones de un taller piden que la pieza esté ahí (traslado con bitácora y fotos).
- Casteo por árboles (varios folios) y pesos de oro: entregado, vaciado y final.
- Solicitud de render (botón en el folio): PDF con las fotos, la descripción de la vendedora, las
  especificaciones y las piedras; abre el correo al diseñador (Ajustes > Taller) o se descarga.
  El render aprobado se ve en el folio y en su tarjeta.
- Peso con foto: después de casteo y de fabricación la pieza queda «por pesar» (Folios > Taller > Por
  pesar); Taller (Anahí) registra el peso con la foto de la báscula, folio y sobre visibles, y hasta
  entonces no empieza la siguiente estación. Bitácora en Folios > Taller > Pesos (interruptor por empresa).
- Tiempo planeado contra real por estación y por joyero (empleados, sin usuario).
- Mensaje para el grupo «Renders» de WhatsApp (formato del SOP) con tipo y medidas Q/F de las piedras.
- «Mandar al diseñador por WhatsApp»: abre WhatsApp (al diseñador de Ajustes si tiene teléfono, o para elegir
  chat/grupo) con el mensaje y una liga a la solicitud en PDF con las fotos, que solo abre con su clave. Las
  medidas de las piedras se llenan con el corte y los mm que capturó la vendedora.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_quote', 'mrp_workorder', 'hr'],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'data/sequence_data.xml',
        'views/render_views.xml',
        'views/cast_tree_views.xml',
        'views/weight_log_views.xml',
        'report/render_request.xml',
        'views/folio_views.xml',
        'views/mrp_views.xml',
        'views/seller_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
