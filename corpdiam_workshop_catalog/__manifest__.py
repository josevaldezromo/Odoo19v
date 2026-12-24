{
    'name': 'Corpdiam · Reglas de fabricación',
    'version': '19.0.1.0.1',
    'category': 'Sales',
    'summary': 'Catálogo de Taller (familias, códigos y reglas R-xx) revisado en vivo en «+ Fabricación»',
    'description': """
Las reglas de fabricación de Taller (documento «Variables según el producto», dic-2026) dentro de Odoo:

- Códigos del catálogo en cada opción de los productos: variable (BB brazo, CB boquilla, DU número de
  uñas, ETU tipo de uña, FG grosor, GP pavé, HH halo, ITP montado, TC/CP/TP/PD churumbelas, MAT material…)
  y opción (BAL, CBI, DU0, HH4, OB14, OBA14…). Se ponen solos por nombre al instalar; los que no se
  reconocen quedan en «Códigos de opciones > Sin código» para ponerlos a mano.
- Familia de cada fabricación (Solitario S, Moño M, Trecillo TRE, Tiffany TI, Halo H, Pavé P, Lady Di LD,
  Catedral CA, Petite PE, Tú y Yo TYY, Diseño D, Churumbela CH, Argolla AR, joyería…).
- Reglas R-xx por familia (Cotizaciones y precios > Reglas de fabricación), editables por Taller:
  «Bloquea» (no deja agregar la pieza: Bisel con uñas, Lady Di sin halo, pavé sin tamaño de melees…),
  «Recomienda» (aviso: doble halo con brazo delgado, centro de más de 2 ct con 4 uñas…) y «Nota para
  Taller» (validar talla en pavé infinito, proceso de torno, platino…).
- En «+ Fabricación» la vendedora ve la revisión mientras elige, y el código de configuración
  (por ejemplo S-BAL-CBI-DU0-ETU0-FG1). Avisos y notas viajan a la solicitud y al folio para Taller.
- Interruptor por empresa en Ajustes > Taller.
- Viaja con el módulo: las reglas son datos del módulo (no se pisan al actualizar) y los códigos se
  asignan por nombre en cualquier base (lab, staging, producción).
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_quote'],
    'data': [
        'security/ir.model.access.csv',
        'data/config_rules.xml',
        'views/config_rule_views.xml',
        'views/product_views.xml',
        'views/fabrication_wizard_views.xml',
        'views/workshop_quote_request_views.xml',
        'views/res_config_settings_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
