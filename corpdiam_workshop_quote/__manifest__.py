{
    'name': 'Corpdiam · Cotizaciones a Taller',
    'version': '19.0.1.30.1',
    'category': 'Sales',
    'summary': 'Fabricaciones desde la cotización, solicitud de precio a Taller y trabajos similares',
    'description': """
Cotización de piezas a Taller desde Ventas, sin pasar por Compras.

- En la cotización, botones grandes «+ Fabricación» y «+ Servicio»: se elige la pieza y sus
  opciones en tarjetas con imagen (los atributos del producto) y la descripción se arma sola.
- En fabricación, la vendedora agrega su descripción (mínimo de caracteres de su empresa) y
  al menos 3 fotos DISTINTAS (la misma foto repetida o reducida no cuenta: 3 ángulos), y pulsa «Solicitar cotización a Taller» (botón dorado; el botón SdC Taller
  por Compras se queda junto a él).
- Taller, en «Cotizaciones y precios > Solicitudes»: tablero por estado, por empresa, con
  fotos, especificaciones, etiquetas automáticas, trabajos similares ya vendidos con su precio,
  y desglose de su precio (materiales en existencia + fabricación).
- «Enviar precio a Ventas»: el precio de Taller es lo que Taller le cobra a la empresa; entra a la
  línea como «Precio de Taller» (y costo para el margen) y empieza su vigencia. La vendedora pone el
  precio para su cliente (aviso si queda abajo del precio de Taller).
- La venta no se confirma sin precio de Taller ni sin precio para el cliente. Al confirmarse se crea solo el folio (prefijo
  de la empresa que vendió, con descripción y fotos) y se avisa a Taller; la vendedora lo
  consulta desde su venta (solo lectura).
- Etiqueta del sobre de 10 × 5 cm (etiquetadora de material): folio, clienta, descripción compacta
  sin precio («… / PARA EL 07 DE ENERO // VENDEDORA: …»), piedras («1 - 0.25 meele lab»), lo que falta, QR y foto.
  Reemplaza a la hoja «Imprimir sobre».
- La encargada del material revisa piedras y sobre y libera la pieza; Taller no espera el pago del
  cliente (su cliente es la empresa). Producción (Anahí o Karen, desde el folio o «Folios > Taller > Por autorizar
  entrada») pulsa «Autorizar entrada y poner fechas»: taller, fechas y, si el sobre ya está en ese taller,
  la recepción en el mismo paso (sin traslado aparte); se crea la cotización
  de Taller a la empresa que vendió, sin proyecto ni tareas; el folio pasa a Producción y la
  vendedora recibe el aviso.
- Taller (Cotizaciones y precios) y los administradores ven todo Folios; la vendedora solo el
  «Tablero por etapa» con los de su empresa.
- Cada cambio queda en el chat y llega a la campanita de Odoo (no al correo) de quien corresponde.
- Precio de Taller = su oro (con merma: 10% de entrada en oro y platino, editable) + mano de
  obra + utilidad. Diamantes, melees y gemas los entrega la empresa: se anotan, no se cobran,
  y al confirmarse la venta Taller y el folio reciben la lista de lo que debe entregar.
- Material (Inventario): diamantes y melees de la empresa se entregan con el traslado interno
  «Material a Taller» (Existencias → En Taller, sin costo: sigue siendo de la empresa); se crea solo
  al confirmarse la venta y la encargada del material lo valida al entregar el sobre. En el folio,
  Taller pulsa «Usado en la pieza» (sale a «Montado en piezas»), devuelve el sobrante o pide más
  material con justificación (traslado por validar y aviso a la encargada).
- La venta de Taller se queda como cotización al autorizar; al entregarse la pieza (folio en la
  etapa final, material cuadrado) Taller cierra el costo real y se confirma, y la regla entre
  empresas crea la compra en la empresa para Administración.
- Venta directa (sin cotizar): en «+ Fabricación» la vendedora elige «ya está vendida». Pone su
  precio al cliente, no espera a Taller; al confirmar la venta pasa igual a la revisión de material
  (sobre y piedras) y a Taller, que pone su costo al cerrar. Exprés es aparte (urgente).
- Tres fechas: la que pide el cliente (vendedora), la fecha compromiso (Taller, al autorizar) y la
  meta interna = compromiso − días de colchón (Ajustes > Taller, 2 de entrada), que se puede mover.
- «Precio vigente hasta…» solo aparece cuando Taller ya puso precio a todas las piezas.
- Cada producto se marca como Fabricación o Servicio (solo administradores) y, si es fabricación,
  De línea (catálogo, Mississippi) o Diseño / render (Reforma); se clasifica solo por nombre.
- Fotos según el tipo: una pieza de línea vendida directo pasa solo con la descripción; diseño,
  render, fuera de catálogo y cotizaciones piden 3 fotos distintas (interruptor por empresa).
- «+ Servicio»: al confirmar la venta, cada servicio crea su folio (tipo Servicio, insignia SERVICIO,
  sin fecha: Taller se la pone en el calendario).
- Opciones obligatorias y numéricas (en cada atributo): no se deja el ancho de una argolla en «----», y
  talla, ct y mm escritos a mano tienen que ser números («6,5» se guarda como 6.5).
- Exprés automático por fecha: línea con menos de 5 días hábiles, diseño con menos de 10 (Ajustes).
- Al autorizar, el taller viene sugerido (18k → Reforma; línea → Mississippi; diseño → Reforma) y la
  meta interna no cae en domingo (se adelanta al sábado). La vendedora se ve junto al folio.
- Opciones numéricas con rango y pasos (la talla va de .25 en .25, de 3 a 13).
- Ayuda en cada opción de «+ Fabricación»: «Qué significa» de cada valor (cintillo, canasta, gavilán…) al
  pasar el mouse y debajo de la elección; se edita en Atributos.
- Grabado láser: al elegirlo se pide el texto, la tipografía (lista de Taller; la vendedora puede agregar
  una y queda para las siguientes), el archivo con el mensaje y una imagen de referencia, todo obligatorio.
  Pasa a la solicitud, al folio (con los archivos) y a la recotización.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'sale_margin', 'sale_project', 'stock', 'purchase', 'corpdiam_folio',
                'corpdiam_sale_quote_validity'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/ir_sequence_data.xml',
        'data/workshop_rules_data.xml',
        'data/engraving_font_data.xml',
        'views/fabrication_wizard_views.xml',
        'views/accept_wizard_views.xml',
        'views/stock_material_views.xml',
        'views/folio_views.xml',
        'views/res_company_views.xml',
        'views/workshop_quote_request_views.xml',
        'views/quote_board_views.xml',
        'views/requote_views.xml',
        'views/sale_order_views.xml',
        'views/material_review_views.xml',
        'views/client_price_views.xml',
        'views/seller_pieces_views.xml',
        'report/envelope_report.xml',
        'views/product_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_workshop_quote/static/src/workshop_quote.scss',
            'corpdiam_workshop_quote/static/src/fabrication_options.js',
            'corpdiam_workshop_quote/static/src/fabrication_options.xml',
            'corpdiam_workshop_quote/static/src/quote_countdown.js',
            'corpdiam_workshop_quote/static/src/quote_countdown.xml',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
