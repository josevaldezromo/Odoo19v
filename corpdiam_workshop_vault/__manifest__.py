{
    'name': 'Corpdiam · Piedras del Catálogo (Vault) en Taller',
    'version': '19.0.1.1.0',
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

No cambia el Catálogo ni el estado de la piedra («En Taller» queda pendiente de acordar con Raymundo).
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
