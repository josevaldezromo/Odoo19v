{
    'name': 'Corpdiam · Piedras del Catálogo (Vault) en Taller',
    'version': '19.0.1.2.0',
    'category': 'Manufacturing',
    'summary': 'Puente entre el Catálogo de Gemas (Vault) y Taller: el sobre se llena con las piedras del pedido, '
               'el corte sale de la forma del Catálogo y las piedras se nombran con los datos del lote',
    'description': """
Las piedras del Catálogo (Vault) son pocos productos maestros («Diamante de Laboratorio», «Melee»…) y los datos
de cada piedra viven en su número de serie (lote): quilates, forma, natural/laboratorio, certificado. Este módulo
hace que Taller los use sin capturar nada dos veces:

- Corte: sale de la forma del Catálogo (Round → Redondo, Oval → Oval…). Se llena solo al crear o cambiar la
  piedra y, al encender la función, en las piedras que ya existen.
- Nombre de la piedra en el sobre, la etiqueta de 10 × 5, la tabla de material y el render:
  «0.93 ct diamante lab oval · IGI 779662207» en lugar de «Diamante de Laboratorio (Lab-Grown)».
- «Piedras del sobre»: se abre ya llena con las piedras que se vendieron en el pedido (las de la línea con
  número de serie del Catálogo) que todavía no han entrado a un sobre. Si la venta las tenía apartadas en su
  entrega, se liberan para que entren al sobre.
- Para meterlas al sobre se pide número de serie y corte en diamantes y gemas; melees y joyas no piden corte.

- Al entrar al sobre, la piedra ya no se entrega suelta a la clienta: se cancela esa salida y el renglón queda
  «montado en la pieza». Al entregar la pieza (salida de la pieza o folio en «Entregado») el renglón cuenta como
  entregado y la piedra queda vendida en el Catálogo.
- En el Catálogo: la piedra en el sobre desaparece para las vendedoras (quien administra la ve como «En sobre de
  Taller»); apartada por una venta con pieza de Taller dice «Reservado para Taller». No cambia el código del Catálogo.
Se enciende por empresa en Ajustes > Taller (o en Funciones Corpdiam). Apagado, la empresa trabaja como antes.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_quote', 'corpdiam_gem_vault'],
    'data': [
        'views/res_config_settings_views.xml',
        'views/envelope_wizard_views.xml',
    ],
    'auto_install': True,
    'installable': True,
}
