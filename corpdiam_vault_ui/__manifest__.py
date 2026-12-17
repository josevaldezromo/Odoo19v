{
    'name': 'Corpdiam · Catálogo con diseño nuevo',
    'version': '19.0.1.3.4',
    'category': 'Sales',
    'summary': 'El Catálogo de gemas (Vault) se acomoda a laptop, monitor y celular, con un diseño más limpio',
    'description': """
Capa de diseño sobre el Catálogo de gemas (corpdiam_gem_vault), sin cambiar su código ni sus datos:

- Más piezas por fila según el ancho: 4 en laptop de 13", 5 en 14", 7 en monitor; una en celular.
- Los filtros avanzados (forma, peso, color…) empiezan plegados; el botón «Filtros» los abre y dice cuántos hay puestos.
- Encabezado tranquilo: un solo botón principal (Carrito) y los demás en gris; en celular, solo íconos y en una fila.
- Tarjetas más limpias: foto sobre fondo claro, folio y estado discretos, «1 unidad» en lugar de «1 Unidades».
- Categorías en una fila que se desliza en celular; las categorías sin piezas se ven apagadas.
- La ficha de la pieza en celular sube desde abajo a pantalla completa y los botones quedan siempre a la mano.
- Botones de 44 px en pantallas táctiles.
- Carrito: miniatura de cada pieza, precio editable claro («Por definir» si va en cero), cliente con buscador y
  un solo botón principal «Crear venta» (avisa si falta el cliente); Hold y Cotizar a Compras en segundo plano.
- Proveedores: mismo lenguaje visual (sin colores por proveedor, formas «RD/OV» como «Round/Oval», fotos sobre
  blanco, rejilla según el ancho).

Foto rápida (Inventario y Logística): «Agregar foto» en las tarjetas sin foto (cámara o galería del celular,
o archivo en la computadora) y un botón «Sin foto · N» para ver solo las que faltan. Interruptor propio en
Ajustes y en Funciones Corpdiam.

Se enciende por empresa en Ajustes > Generales > Catálogo de gemas, o en Funciones Corpdiam (Apagado / Piloto / Todas).
""",
    'author': 'Carolina Ruiz · Corpdiam',
    'maintainer': 'Carolina Ruiz',
    'license': 'LGPL-3',
    'depends': ['corpdiam_gem_vault', 'corpdiam_rollout', 'base_setup'],
    'data': [
        'views/res_config_settings_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'corpdiam_vault_ui/static/src/vault_ui.js',
            'corpdiam_vault_ui/static/src/vault_ui.xml',
            'corpdiam_vault_ui/static/src/vault_ui.scss',
        ],
    },
    'installable': True,
}
