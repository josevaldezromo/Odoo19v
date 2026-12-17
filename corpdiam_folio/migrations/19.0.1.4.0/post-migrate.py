# Desarrollado por Carolina Ruiz (Corpdiam).
"""19.0.1.4.0: etapas nuevas del taller.

Las etapas son noupdate (Taller las puede cambiar), así que el XML no renombra las que ya
existen. Aquí se renombran y se marcan las tres de la versión anterior, SOLO si todavía
tienen su nombre original (si alguien ya las cambió, se respeta). Las demás etapas nuevas
(Diseño / Render, Fabricación, Impresión / Resina, Montados / Engastes) las crea el XML.
"""
from odoo import SUPERUSER_ID, api

RENAMES = {
    # xmlid: (nombre anterior, valores nuevos)
    'stage_workshop': ('En taller', {'name': 'Producción', 'sequence': 20, 'is_queue': True, 'color': 2}),
    'stage_done': ('Terminado', {'name': 'Calidad', 'sequence': 60, 'color': 9}),
    'stage_delivered': ('Entregado', {'name': 'Entregas', 'sequence': 70, 'is_final': True,
                                      'fold': False, 'color': 10}),
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid, (old_name, vals) in RENAMES.items():
        stage = env.ref('corpdiam_folio.%s' % xmlid, raise_if_not_found=False)
        if stage and stage.name == old_name:
            stage.write(vals)
    assigned = env.ref('corpdiam_folio.stage_assigned', raise_if_not_found=False)
    if assigned and assigned.name == 'Asignado':
        assigned.write({'sequence': 10})
