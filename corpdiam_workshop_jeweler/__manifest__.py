{
    'name': 'Corpdiam · Joyeros (Mi estación)',
    'version': '19.0.1.2.2',
    'category': 'Manufacturing',
    'summary': 'Cada joyero con su usuario: ve solo las piezas de su estación, cronometra su tiempo y marca «Terminé»',
    'description': """
Para el primer mes, cada joyero entra con su propio usuario (después se evalúa si se cambia por
la página móvil sin usuario):

- App «Mi estación»: tarjetas grandes con la foto, el folio, la descripción y las especificaciones
  de las piezas que le tocan (asignadas a él, o sin asignar en una estación donde puede trabajar).
  Sin precios, costos, cliente ni ventas.
- Empezar / Pausar / Terminé con el cronómetro nativo de Fabricación: el tiempo queda por joyero.
- Solo trabaja la estación en la que va la pieza; para «Terminé» toma la foto de su trabajo (queda en
  las fotos del folio). El peso lo registra Taller (Anahí) con la foto de la báscula y el sobre.
- Se da de alta en Folios > Configuración > Usuarios, columna «Joyero» (crea su empleado en Taller).
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_mrp', 'sale'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/jeweler_views.xml',
        'views/res_users_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
}
