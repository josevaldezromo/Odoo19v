{
    'name': 'Corpdiam · Ajustes por empresa y usuaria',
    'version': '19.0.1.9.0',
    'category': 'Administration',
    'summary': 'Un solo lugar para encender cada función de Corpdiam por empresa: Apagado, Piloto (solo las '
               'personas elegidas) o Todas',
    'description': """
Mapa de todas las funciones de Corpdiam (Ventas, Marketing, Logística, Taller) y en qué empresa y para quién están
encendidas. Sirve para probar flujos, usuarias y pantallas con unas cuantas personas sin afectar la operación.

- Sin renglón para una empresa: todo sigue como hoy (lo que diga el interruptor de esa empresa en Ajustes).
- Apagado: se apaga el interruptor de la empresa y se esconden los menús de la función.
- Piloto: se enciende el interruptor de la empresa, pero los menús solo los ven las personas elegidas
  (en «Mis ventas», además, solo las ventas de esas vendedoras se mueven solas).
- Todas: como encenderlo en Ajustes.

Cambiar un interruptor en Ajustes también actualiza este mapa, y al revés.

Inicio por persona (Ajustes > Usuarios > pestaña «Inicio»): qué apps ve cada quien en su pantalla de inicio, primero
y las demás escondidas (o solo primero). No quita permisos ni afecta a nadie más; cada quien las reordena arrastrando.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'license': 'LGPL-3',
    'depends': ['base_setup', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'data/features.xml',
        'views/feature_views.xml',
        'views/res_users_views.xml',
    ],
    'installable': True,
    'application': False,
}
