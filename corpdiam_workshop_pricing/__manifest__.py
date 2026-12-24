{
    'name': 'Corpdiam · Hoja de cotización de Taller',
    'version': '19.0.1.8.2',
    'category': 'Sales',
    'summary': 'La cotización de Taller como el Excel: peso, merma, oro y renglones fijos con precios precargados',
    'description': """
Hoja de cotización de Taller dentro de «Cotizaciones y precios», con el mismo acomodo del Excel.

- A la izquierda, la cotización: fecha, vendedora, empresa, número, descripción y foto, precio por
  pieza, políticas, vigencia y tiempo de entrega. Se imprime como «Cotización de Taller», sin costos.
- A la derecha, el cálculo de una pieza: peso, merma 10%, precio del oro, oro de la pieza, y los
  renglones fijos (mano de obra, platinado, vaciado, adicionales, renders, cadena, montado de la
  piedra principal, montado de meleés por cantidad × tarifa y grabado), total, utilidad y precio de venta.
- La merma sale en 10 % con candado: solo la cambia quien tiene «Cotiza y cambia la merma» (la Dra.).
  Debajo del oro se ve la cuenta: peso + merma = gramos × precio del oro.
- El precio del oro se guarda en cada cotización: si cambia, las cotizaciones pasadas no se mueven.
- Leyendas: en cada cotización Taller marca «Incluye» o «No incluye» montado, piedra, cadena (se agregan
  más en Cotizaciones y precios > Leyendas de la cotización) y un renglón libre de adicionales. Salen en la
  cotización impresa, en el aviso a la vendedora y en la solicitud.
- Recotización: «Usar la cotización anterior» copia gramos, merma, renglones, utilidad y leyendas; el oro
  queda al precio de hoy.
- Los renglones salen precargados con su precio estándar y se cambian en cada cotización.
  El platinado se precarga solo si la pieza es de oro blanco, y los renders solo si es de diseño.
  Los renglones y sus precios se editan en Cotizaciones y precios > Renglones de la hoja.
- El precio del oro se precarga con el último que se usó y se puede cambiar en Ajustes > Taller.
- El total alimenta el precio de Taller de siempre: mano de obra, utilidad, costo real y costeo
  siguen funcionando igual.
- Se apaga en Ajustes > Taller; apagada, vuelve la pestaña de precio anterior.
- Folios > Taller > Histórico (como el Excel): render, foto, folio, semana de programación, fecha
  comprometida, unidad de negocio, taller, categoría, descripción compacta, check diamante, talla,
  color, estatus, mes y fecha de ingreso, fecha de entrega y costo total. «Imprimir histórico» deja
  agregar gr. de oro, precio del oro, oro total, platinado, costo, utilidad y comentarios (los de
  costo solo para quien pone precios). Se apaga en Ajustes > Taller.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_costing'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/price_concept_data.xml',
        'data/quote_legend_data.xml',
        'views/price_concept_views.xml',
        'views/quote_legend_views.xml',
        'views/request_views.xml',
        'views/external_quote_views.xml',
        'views/res_config_settings_views.xml',
        'report/quote_sheet_report.xml',
        'views/folio_history_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_workshop_pricing/static/src/price_sheet.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
