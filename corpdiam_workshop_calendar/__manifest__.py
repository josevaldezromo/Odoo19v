{
    'name': 'Corpdiam · Calendario de Taller',
    'version': '19.0.1.3.1',
    'category': 'Manufacturing',
    'summary': 'Un calendario donde se ve todo: cupo por día, metas internas, entregas y qué hace cada joyero',
    'description': """
Calendario de Taller (Folios > Taller > Calendario):

- Entregas (calendario de Karen): mes, semana o día por fecha compromiso, todos los talleres juntos.
  Cada folio con el color de su taller (fondo) y de su tipo de trabajo (barra), independientes; al tocar
  un día, la lista completa con total, servicios y fabricaciones, observaciones y cambio de fecha.
  Talleres y tipos de trabajo con sus colores en Folios > Configuración.
- Planeación: varias semanas a la vista. Cada día muestra su cupo (fabricaciones y servicios contra el
  tope de Ajustes: 7 y 5 de entrada; 10 = saturado), cuántas piezas hay por tipo, las metas internas y
  las entregas (fecha compromiso). Se arrastran piezas desde «Sin planear» a un día.
- Cupo contado por la meta interna. Día lleno: solo entra si la pieza es exprés (negociada con Taller)
  o si la planea quien tiene el rol «Planea el calendario» (Anahí).
- Joyeros: qué trabaja cada joyero cada día, sin hora de inicio ni de fin (las piezas se pausan cuando
  entra algo exprés). Se arrastra la pieza a su renglón y día. Piezas por día de cada joyero en
  Folios > Configuración > Usuarios.
- Lo que planea Anahí queda fijo para los demás: Karen puede agregar (si hay cupo) pero no mover ni quitar.
- Interruptor por empresa en Ajustes > Taller; rol por usuario en Folios > Configuración > Usuarios.
- Disponibilidad para la vendedora en «+ Fabricación»: seis semanas en colores (gris = no se puede en
  tiempo normal, amarillo = se está llenando, normal = hay cupo), según fabricación o servicio y el tipo
  de pieza; tocar un día lo pone como fecha del cliente. Solo colores: no ve folios ni números.
- Fecha y taller según tipo de trabajo: días de programación por tipo o por taller (Mississippi 7, Reforma 10) y taller por tipo (por ejemplo, churumbelas a Reforma) al autorizar la pieza.
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_workshop_quote', 'corpdiam_workshop_jeweler'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/calendar_data.xml',
        'data/calendar_colors.xml',
        'views/calendar_views.xml',
        'views/folio_views.xml',
        'views/res_config_settings_views.xml',
        'views/res_users_views.xml',
        'views/fabrication_wizard_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_workshop_calendar/static/src/workshop_calendar.scss',
            'corpdiam_workshop_calendar/static/src/workshop_calendar.js',
            'corpdiam_workshop_calendar/static/src/workshop_calendar.xml',
            'corpdiam_workshop_calendar/static/src/workshop_availability.scss',
            'corpdiam_workshop_calendar/static/src/workshop_availability.js',
            'corpdiam_workshop_calendar/static/src/workshop_availability.xml',
        ],
    },
    'installable': True,
}
