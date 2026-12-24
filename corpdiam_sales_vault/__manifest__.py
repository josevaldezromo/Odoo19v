{
    'name': 'Corpdiam · Catálogo en Mis ventas',
    'version': '19.0.1.3.1',
    'category': 'Sales',
    'summary': 'Las piedras y joyas del Catálogo se venden con «Nueva venta»: el carrito la abre ya llena y en '
               '«Nueva venta» se eligen por folio o certificado',
    'description': """
Puente entre el Catálogo de gemas (Vault) y «Mis ventas», sin cambiar el código de ninguno de los dos:

- Carrito del Catálogo → «Crear venta» abre «Nueva venta» con las piezas del carrito (folio, descripción y precio,
  o el precio que la vendedora escribió en el carrito) y la clienta si ya la eligió. Ahí se decide Vender o Cotizar,
  se sube el comprobante y sigue el camino de siempre: Finanzas confirma el pago, la venta se libera y avanza sola.
- En «Nueva venta», columna «Del Catálogo»: se busca la piedra o joya por folio o certificado y se llenan solas la
  pieza, la descripción y el precio. Solo salen las disponibles de la empresa de la venta.
- Al vender, la pieza queda apartada para esa venta en el Catálogo (como siempre en Vault). Una cotización no la
  aparta: se aparta al convertirla en venta.
- Fabricación o Servicio: también se eligen las piedras del Catálogo que van montadas en la pieza (Taller las
  recibe en el sobre). Al vender quedan apartadas aunque Taller todavía no cotice.
- Joyas y piedras con foto: se ve en el renglón (se agranda al pasar el mouse).
- «Llevar a Taller»: una venta de Inventario que al final se monta en una pieza pasa a Fabricación sin soltar sus
  piezas (los pagos se quedan), mientras no se haya entregado ni facturado.
- Avisos claros antes de guardar: pieza sin precio («Por cotizar»), ya vendida o apartada en otra venta, de otra
  empresa, o el producto maestro del Catálogo sin elegir la pieza.

Se enciende por empresa en Ajustes > Ventas > Mis ventas, o en Funciones Corpdiam (Apagado / Piloto / Todas).
Apagado, el carrito trabaja como antes.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_sales_desk', 'corpdiam_vault_ui'],
    'data': [
        'data/feature_data.xml',
        'views/quick_sale_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_sales_vault/static/src/sales_vault.js',
            'corpdiam_sales_vault/static/src/sales_vault.xml',
        ],
    },
    'auto_install': True,
    'installable': True,
}
