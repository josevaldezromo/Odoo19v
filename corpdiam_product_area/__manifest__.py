{
    'name': 'Corpdiam · Productos por área',
    'version': '19.0.1.0.0',
    'category': 'Inventory',
    'summary': 'Los productos de Taller (materiales, costeo, fabricaciones y servicios) no se mezclan con los de las '
               'demás empresas en las listas de Productos',
    'description': """
Separa los productos de Taller de los del resto sin romper la venta entre empresas:

- Árbol de categorías «Taller»: Materiales, Costeo, Fabricaciones, Servicios y Línea.
- Toda categoría marcada como «de Taller» (y lo que cuelga de ella) se esconde de las listas de Productos de
  Inventario, Ventas, Compras, Facturación, Fabricación y Aprobaciones en las empresas con la función encendida.
- Los productos siguen compartidos: Taller le vende a DIDIAMANT con ellos (la compra del otro lado se crea sola),
  «+ Fabricación» y «+ Servicio» los siguen ofreciendo, y Taller los sigue viendo todos.
- Al instalar acomoda solos los productos de Taller: fabricaciones y servicios (Tipo para Taller) y los productos
  de las reglas de costeo. Los materiales que solo usa Taller se pasan a mano a la empresa Taller.

Se enciende por empresa en Ajustes > Generales > Productos por área, o en Funciones Corpdiam
(Apagado / Piloto / Todas). Taller la deja apagada para seguir viendo todo.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['product', 'base_setup', 'corpdiam_rollout'],
    'data': [
        'data/product_category_data.xml',
        'data/feature_data.xml',
        'views/product_category_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'post_init_hook': '_post_init_classify',
    'installable': True,
    'application': False,
}
