# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models


class FolioWorkshop(models.Model):
    """Taller de trabajo: Mississippi (MSS, junto a administración) y Reforma (RFM, otra
    ubicación con transporte coordinado). Producción asigna el taller según capacidades."""
    _name = 'folio.workshop'
    _description = 'Taller de fabricación'
    _order = 'sequence, id'

    _code_uniq = models.Constraint('UNIQUE(code)', 'Ya existe un taller con esa clave.')

    name = fields.Char(string='Taller', required=True)
    code = fields.Char(string='Clave', required=True, help='Clave corta, por ejemplo MSS o RFM.')
    sequence = fields.Integer(string='Orden', default=10)
    color = fields.Integer(string='Color')
    active = fields.Boolean(default=True)
    needs_transport = fields.Boolean(
        string='Requiere traslado',
        help='Marcado: las piezas viajan con bitácora de envío (fecha y hora, folios, fotos '
             'de evidencia) y el taller valida lo recibido contra lo enviado. '
             'Sin marcar: entrega directa, pero igual se registra el cambio de custodia.',
    )
    works_18k = fields.Boolean(
        string='Trabaja oro 18k',
        help='Solo los talleres marcados reciben piezas de 18k (hoy: Reforma). Si ningún taller está '
             'marcado, la regla no aplica.')
    suggested_for = fields.Selection(
        [('line', 'Piezas de línea'), ('design', 'Diseño / render')], string='Se sugiere para',
        help='Al autorizar una pieza, Taller ve este taller ya elegido según el tipo de pieza '
             '(y lo puede cambiar). El 18k siempre se sugiere en un taller que trabaje 18k.')
    folio_count = fields.Integer(string='Piezas en backlog', compute='_compute_folio_count')

    @api.depends('name', 'code')
    def _compute_display_name(self):
        for workshop in self:
            workshop.display_name = '%s (%s)' % (workshop.name, workshop.code) if workshop.code else workshop.name

    def _compute_folio_count(self):
        counts = dict(self.env['folio.folio']._read_group(
            [('workshop_id', 'in', self.ids), ('stage_id.is_final', '=', False)],
            ['workshop_id'], ['__count']))
        for workshop in self:
            workshop.folio_count = counts.get(workshop, 0)

    @api.model
    def _init_workshop_rules(self):
        """Reglas de Taller (dic-2026): Mississippi hace línea y no trabaja 18k; Reforma hace diseño y
        todo el 18k. Solo se aplican la primera vez (si nadie ha marcado un taller de 18k)."""
        mss = self.env.ref('corpdiam_folio.workshop_mss', raise_if_not_found=False)
        rfm = self.env.ref('corpdiam_folio.workshop_rfm', raise_if_not_found=False)
        if self.with_context(active_test=False).search_count([('works_18k', '=', True)]):
            return
        if rfm:
            rfm.write({'works_18k': True, 'suggested_for': rfm.suggested_for or 'design'})
        if mss and not mss.suggested_for:
            mss.suggested_for = 'line'

    @api.model
    def _suggest(self, piece_type=False, is_18k=False):
        """Taller sugerido para una pieza (Karen propone; quien autoriza lo corrige)."""
        if is_18k:
            workshop = self.search([('works_18k', '=', True)], limit=1)
            if workshop:
                return workshop
        if piece_type:
            return self.search([('suggested_for', '=', piece_type)], limit=1)
        return self.browse()
