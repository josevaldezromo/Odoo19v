{
    'name': 'Corpdiam · Vista previa lateral',
    'version': '19.0.1.4.3',
    'category': 'Productivity',
    'summary': 'Abre el registro en un panel a la derecha de la lista o del tablero, sin salir de la pantalla',
    'description': """
Vista previa lateral (como en Notion) para listas y tableros:

- Clic en el renglón o la tarjeta: abre completo, como siempre. Botón de vista rápida (ícono de
  panel, al final del renglón o en la esquina de la tarjeta): el registro se abre a la derecha; la lista se queda
  donde estaba (filtros, búsqueda, posición). Flechas para el anterior y el siguiente, «Guardar»,
  «Abrir completo» y cerrar.
- En todas las listas y tableros (o solo en las pantallas elegidas), con excepciones; se apaga por empresa
  (Ajustes > Generales > Vista previa lateral) y por persona (Mis preferencias > «Vista previa lateral»).
- En teléfono y en ventanas emergentes sigue como siempre.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['web', 'base_setup', 'mail'],
    'data': [
        'views/res_users_views.xml',
        'views/res_config_settings_views.xml',
        'data/data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_side_preview/static/src/side_preview.js',
            'corpdiam_side_preview/static/src/side_preview.xml',
            'corpdiam_side_preview/static/src/side_preview.scss',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
}
