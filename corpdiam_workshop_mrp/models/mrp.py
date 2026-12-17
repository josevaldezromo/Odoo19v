# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

STATION_KINDS = [
    ('validation', 'Validación'), ('render', 'Diseño / Render'), ('resin', 'Impresión / Resina'),
    ('casting', 'Casteo'), ('fabrication', 'Fabricación'), ('setting', 'Montado / Engaste'),
    ('finishing', 'Acabados'), ('plating', 'Rodinado / Platinado'), ('quality', 'Calidad'),
    ('ready', 'Listo para entrega'),
]
# Necesitan el render aprobado (si la pieza lleva render).
AFTER_RENDER = ('resin', 'casting', 'fabrication', 'setting', 'finishing', 'plating', 'quality', 'ready')
# Se trabajan con la pieza o el sobre en la mano: la pieza debe estar en ese taller.
NEEDS_CUSTODY = ('fabrication', 'setting', 'finishing', 'plating')


class MrpWorkcenter(models.Model):
    _inherit = 'mrp.workcenter'

    workshop_station_code = fields.Char(string='Clave de estación', copy=False)
    workshop_id = fields.Many2one('folio.workshop', string='Taller',
                                  help='Mississippi o Reforma. Vacío: Administración / se hace en cualquiera.')
    station_kind = fields.Selection(STATION_KINDS, string='Tipo de estación')
    folio_stage_id = fields.Many2one('folio.stage', string='Etapa del folio',
                                     help='Etapa en la que se ve el folio mientras está en esta estación.')
    workshop_default_minutes = fields.Float(string='Minutos estándar', default=60)


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    folio_id = fields.Many2one('folio.folio', string='Folio', index=True, copy=False, readonly=True)


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    folio_id = fields.Many2one(related='production_id.folio_id', store=True, string='Folio')
    station_kind = fields.Selection(related='workcenter_id.station_kind', string='Tipo de estación')
    station_workshop_id = fields.Many2one(related='workcenter_id.workshop_id', string='Taller')
    workshop_rework_reason = fields.Text(string='Motivo del retrabajo', readonly=True, copy=False,
                                         help='La pieza regresó de un check de calidad: qué hay que corregir.')

    def _workshop_check_start(self):
        for workorder in self.filtered('folio_id'):
            folio = workorder.folio_id.sudo()
            kind = workorder.station_kind
            pending = folio._weight_pending()
            if pending:
                raise UserError(_('El folio %(code)s está por pesar (%(what)s): Taller registra el peso con la foto de la '
                                  'báscula, con el folio y el sobre visibles, antes de pasar a «%(station)s».',
                                  code=folio.code, station=workorder.workcenter_id.name,
                                  what=_('oro vaciado') if pending == 'cast' else _('peso final')))
            if kind in AFTER_RENDER and folio.needs_render and not folio.approved_render_id:
                raise UserError(_('El folio %(code)s lleva render y el cliente todavía no aprueba una versión. '
                                  'Ninguna pieza con render entra a «%(station)s» sin la aprobación registrada.',
                                  code=folio.code, station=workorder.workcenter_id.name))
            place = workorder.station_workshop_id
            if kind in NEEDS_CUSTODY and place and (folio.custody_workshop_id != place or folio.transit_transfer_id):
                raise UserError(_('La pieza %(code)s está %(where)s y la estación «%(station)s» es de %(place)s. '
                                  'Haz el traslado (Folios > Taller > Traslados) y que el taller confirme que la recibió.',
                                  code=folio.code, where=(folio.custody_label or _('en Administración')).lower(),
                                  station=workorder.workcenter_id.name, place=place.name))

    def _workshop_check_finish(self):
        for workorder in self.filtered('folio_id'):
            folio = workorder.folio_id.sudo()
            kind = workorder.station_kind
            if kind == 'render' and folio.needs_render and not folio.approved_render_id:
                raise UserError(_('Para terminar el render del folio %s, el cliente debe aprobar una versión.', folio.code))

    def button_start(self, raise_on_invalid_state=False, bypass=False):
        self._workshop_check_start()
        res = super().button_start(raise_on_invalid_state=raise_on_invalid_state, bypass=bypass)
        self.folio_id._workshop_sync_stage()
        return res

    def start_employee(self, employee_id):
        self._workshop_check_start()
        res = super().start_employee(employee_id)
        self.folio_id._workshop_sync_stage()
        return res

    def button_finish(self):
        self._workshop_check_finish()
        res = super().button_finish()
        self.folio_id._workshop_sync_stage()
        return res
