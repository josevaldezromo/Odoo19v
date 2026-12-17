# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models, tools

INCIDENT_KINDS = [
    ('rework', 'Retrabajo (no pasó un check)'),
    ('lost', 'Material perdido o roto'),
    ('extra', 'Taller pidió más material'),
    ('warranty', 'Reentrada por garantía'),
]


class FolioIncident(models.Model):
    """Incidencias de Taller en un solo lugar (solo lectura): retrabajos, material perdido o roto,
    material extra que pidió Taller y reentradas por garantía. Para la Dra., la líder operativa y el
    reporte semanal de incidencias por área. Sale de lo que ya se registra en cada folio."""
    _name = 'folio.incident'
    _description = 'Incidencia de Taller'
    _auto = False
    _order = 'date desc, id desc'
    _rec_name = 'folio_id'

    date = fields.Datetime(string='Fecha', readonly=True)
    kind = fields.Selection(INCIDENT_KINDS, string='Tipo', readonly=True)
    folio_id = fields.Many2one('folio.folio', string='Folio', readonly=True)
    company_id = fields.Many2one('res.company', string='Empresa del folio', readonly=True)
    workcenter_id = fields.Many2one('mrp.workcenter', string='Estación', readonly=True,
                                    help='Retrabajo: la estación a la que regresó la pieza.')
    area = fields.Char(string='Área', readonly=True,
                       help='Retrabajo: la estación a la que regresó; material: «Material»; garantía: «Garantía».')
    check_id = fields.Many2one('mrp.workcenter', string='Lo detectó', readonly=True,
                               help='El check de calidad que no pasó.')
    user_id = fields.Many2one('res.users', string='Registró', readonly=True)
    description = fields.Text(string='Qué pasó', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT w.id * 10 + 1 AS id, w.create_date AS date, 'rework' AS kind, p.folio_id,
                       f.company_id, w.workcenter_id, wc.name AS area,
                       w.workshop_rework_check_id AS check_id,
                       w.create_uid AS user_id, w.workshop_rework_reason AS description
                  FROM mrp_workorder w
                  JOIN mrp_production p ON p.id = w.production_id
                  JOIN folio_folio f ON f.id = p.folio_id
                  JOIN mrp_workcenter wc ON wc.id = w.workcenter_id
                 WHERE w.workshop_rework_reason IS NOT NULL
                UNION ALL
                SELECT s.id * 10 + 2, COALESCE(s.date_done, s.create_date), s.workshop_kind, s.folio_id,
                       f.company_id, NULL, 'Material', NULL, s.create_uid, s.workshop_note
                  FROM stock_picking s
                  JOIN folio_folio f ON f.id = s.folio_id
                 WHERE s.workshop_kind IN ('lost', 'extra') AND s.state != 'cancel'
                UNION ALL
                SELECT r.id * 10 + 3, r.date, 'warranty', r.folio_id,
                       f.company_id, NULL, 'Garantía', NULL, COALESCE(r.user_id, r.create_uid), r.reason
                  FROM folio_reentry r
                  JOIN folio_folio f ON f.id = r.folio_id
                 WHERE r.kind = 'workshop'
            )""")
