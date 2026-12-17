# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class FolioStage(models.Model):
    """Etapas del folio. Las iniciales son TEMPORALES: Taller definirá las reales,
    por eso se configuran desde un menú (administrador) y no están fijas en código.

    El código nunca identifica una etapa por su nombre ni por su orden: lo que
    importa son las casillas: `is_capture` (se puede guardar incompleto), `is_queue`
    (espera de taller), `is_fabrication_start` (a donde pasa al recibirse en el taller) e
    `is_final` (histórico). Así se pueden renombrar o reordenar sin romper los candados.

    Diseño preparado (NO implementado todavía): cuando se agreguen estación y
    joyero, irán en folio.folio (station_id, jeweler_id) y, si hace falta que
    ciertas etapas los exijan, con casillas aquí del tipo `requires_jeweler`,
    validadas en el mismo punto que `is_capture` (FolioFolio._check_leave_capture).
    """
    _name = 'folio.stage'
    _description = 'Etapa de folio'
    _order = 'sequence, id'

    name = fields.Char(string='Etapa', required=True)
    sequence = fields.Integer(string='Orden', default=10)
    fold = fields.Boolean(
        string='Plegada',
        help='Se muestra plegada cuando los folios se agrupan por etapa.',
    )
    is_capture = fields.Boolean(
        string='Se puede guardar incompleto',
        help='Etapa de captura (por ejemplo "Asignado"). Mientras el folio esté aquí se '
             'puede guardar sin descripción completa ni fotos, y la descripción se puede '
             'editar. Para salir de esta etapa el folio debe estar completo.',
    )
    is_queue = fields.Boolean(
        string='Espera de taller',
        help='Etapa en la que la pieza ya tiene taller asignado (MSS o RFM) pero todavía no '
             'empieza a fabricarse (por ejemplo «Producción»). Desde aquí se envía al taller.',
    )
    is_fabrication_start = fields.Boolean(
        string='Inicio de fabricación',
        help='Etapa a la que pasa la pieza cuando el taller confirma que la recibió '
             '(por ejemplo «Fabricación»). Para entrar aquí o a etapas posteriores la pieza '
             'debe tener taller y estar en manos de ese taller.',
    )
    is_final = fields.Boolean(
        string='Etapa final',
        help='Pieza terminada o entregada (por ejemplo «Entregas»). Sale del backlog y de la '
             'planeación, y queda en el histórico.',
    )
    color = fields.Integer(string='Color')
    folio_count = fields.Integer(string='Folios', compute='_compute_folio_count')

    def _get_fabrication_start(self):
        return self.search([('is_fabrication_start', '=', True)], limit=1)

    def _compute_folio_count(self):
        counts = dict(self.env['folio.folio']._read_group(
            [('stage_id', 'in', self.ids)], ['stage_id'], ['__count']))
        for stage in self:
            stage.folio_count = counts.get(stage, 0)
