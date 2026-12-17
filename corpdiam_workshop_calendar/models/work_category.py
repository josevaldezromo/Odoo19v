# Desarrollado por Carolina Ruiz (Corpdiam).
import re

from odoo import api, fields, models

from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text

HEX_HELP = 'Color en el calendario, en formato #RRGGBB.'


class FolioWorkCategory(models.Model):
    """Tipo de trabajo del folio (Anillo, Argolla, Churumbela, Joyería, Servicio, Garantía…), con su
    color propio en el calendario de entregas (independiente del color del taller)."""
    _name = 'folio.work.category'
    _description = 'Tipo de trabajo'
    _order = 'sequence, id'

    _name_uniq = models.Constraint('UNIQUE(name)', 'Ya existe ese tipo de trabajo.')

    name = fields.Char(string='Tipo de trabajo', required=True, translate=True)
    code = fields.Char(string='Clave', help='Abreviatura en las etiquetas del calendario, por ejemplo AN o AR.')
    sequence = fields.Integer(default=10)
    color = fields.Char(string='Color', default='#9aa0a6', help=HEX_HELP)
    kind = fields.Selection([('fabrication', 'Fabricación'), ('service', 'Servicio')], string='Cuenta como',
                            default='fabrication', required=True,
                            help='Para el cupo del día: fabricaciones y servicios tienen topes distintos.')
    piece_tags = fields.Char(string='Se asigna sola con', help='Tipos de pieza (etiquetas) separados por coma; '
                             'por ejemplo «Arete, Collar, Dije». Vacío: solo se elige a mano.')
    lead_days = fields.Integer(string='Días de programación',
                               help='Días que Taller se da para terminar este tipo (3, 7, 10, 15…). Al autorizar la '
                                    'pieza, la meta interna se propone a estos días. Vacío: los del taller.')
    workshop_id = fields.Many2one('folio.workshop', string='Taller que la hace', ondelete='set null',
                                  help='Al autorizar la pieza, Taller ve este taller ya elegido (lo puede cambiar). '
                                       'El 18k siempre va al taller de 18k. Vacío: según línea o diseño.')
    active = fields.Boolean(default=True)

    @api.model
    def _for_folio(self, folio):
        """Tipo de trabajo según el folio: servicio, o por el tipo de pieza de sus etiquetas."""
        categories = self.search([])
        if folio.work_kind == 'service':
            return categories.filtered(lambda c: c.kind == 'service' and not c.piece_tags)[:1]
        pieces = {t.name.strip().lower() for t in folio.tag_ids if t.category == 'piece'}
        text = normalize_text(folio.description or '')
        found = self.browse()
        # Gana la última que coincide en el orden: las más específicas (Argolla, Churumbela) van después
        # de Anillo, porque una argolla también trae la etiqueta «Anillo».
        for category in categories.filtered('piece_tags'):
            wanted = {p.strip().lower() for p in category.piece_tags.split(',') if p.strip()}
            if pieces & wanted or any(re.search(r'\b%s' % re.escape(normalize_text(w)), text) for w in wanted):
                found = category
        return found


class FolioWorkshop(models.Model):
    _inherit = 'folio.workshop'

    calendar_color = fields.Char(string='Color en el calendario', help=HEX_HELP)
    lead_days = fields.Integer(string='Días de programación',
                               help='Días que se da este taller para terminar una pieza (Mississippi 7, Reforma 10). '
                                    'Si el tipo de trabajo tiene sus propios días, ganan los del tipo.')

    @api.model
    def _init_calendar_colors(self):
        colors = {'corpdiam_folio.workshop_mss': '#c8e6a4', 'corpdiam_folio.workshop_rfm': '#f0aa8c',
                  'corpdiam_folio.workshop_ext': '#b7d3dd', 'corpdiam_folio.workshop_msr': '#fde097'}
        for xmlid, color in colors.items():
            workshop = self.env.ref(xmlid, raise_if_not_found=False)
            if workshop and not workshop.calendar_color:
                workshop.calendar_color = color

    @api.model
    def _init_lead_days(self):
        """SOP de Taller: programación a 7 días en Mississippi y 10 en Reforma (solo la primera vez)."""
        if self.with_context(active_test=False).search_count([('lead_days', '>', 0)]):
            return
        for xmlid, days in {'corpdiam_folio.workshop_mss': 7, 'corpdiam_folio.workshop_rfm': 10}.items():
            workshop = self.env.ref(xmlid, raise_if_not_found=False)
            if workshop:
                workshop.lead_days = days
