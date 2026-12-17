# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

from odoo.addons.corpdiam_folio.models.folio_tag import normalize_text


class WorkshopPriceConcept(models.Model):
    """Un renglón fijo de la hoja de cotización (M. de obra, Platinado, Vaciado…)."""
    _name = 'workshop.price.concept'
    _description = 'Renglón de la hoja de cotización de Taller'
    _order = 'sequence, id'

    name = fields.Char(string='Renglón', required=True, translate=False)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    role = fields.Selection([('labor', 'Mano de obra'), ('other', 'Otro cargo')], string='Cuenta como',
                            required=True, default='other',
                            help='«Mano de obra» es el renglón que pasa como mano de obra al costeo de la pieza.')
    calc = fields.Selection([('amount', 'Importe'), ('qty_rate', 'Cantidad × tarifa')], string='Se captura como',
                            required=True, default='amount')
    default_amount = fields.Float(string='Precio estándar', digits='Product Price',
                                  help='Con qué importe sale precargado (se cambia en cada cotización).')
    default_rate = fields.Float(string='Tarifa estándar', digits='Product Price',
                                help='Para «Cantidad × tarifa»: precio de cada uno (por ejemplo, $30 por meleé).')
    quantity_label = fields.Char(string='¿Cantidad de qué?', help='Por ejemplo: meleés.')
    apply_if_words = fields.Char(
        string='Precargar solo si la pieza dice',
        help='Palabras separadas por coma. Si la descripción o las opciones de la pieza traen alguna, el renglón sale '
             'con su precio; si no, sale en cero. Vacío: siempre sale con su precio. Ejemplo: «oro blanco».')

    def _preload_applies(self, text):
        self.ensure_one()
        words = [normalize_text(w) for w in (self.apply_if_words or '').split(',') if normalize_text(w)]
        if not words:
            return True
        haystack = ' %s ' % normalize_text(text)
        return any(' %s ' % word in haystack for word in words)

    def _line_values(self, text):
        self.ensure_one()
        applies = self._preload_applies(text)
        if self.calc == 'qty_rate':
            return {'concept_id': self.id, 'sequence': self.sequence, 'quantity': 0.0,
                    'rate': self.default_rate if applies else 0.0}
        return {'concept_id': self.id, 'sequence': self.sequence, 'amount': self.default_amount if applies else 0.0}

    @api.model_create_multi
    def create(self, vals_list):
        concepts = super().create(vals_list)
        # Un renglón nuevo aparece también en las solicitudes que esperan precio.
        open_requests = self.env['workshop.quote.request'].sudo().search([('state', 'in', ('draft', 'requested'))])
        open_requests._ensure_price_sheet()
        return concepts


class WorkshopQuotePriceLine(models.Model):
    _name = 'workshop.quote.price.line'
    _description = 'Renglón de la hoja de cotización de una solicitud'
    _order = 'sequence, id'

    request_id = fields.Many2one('workshop.quote.request', required=True, ondelete='cascade', index=True)
    concept_id = fields.Many2one('workshop.price.concept', string='Renglón', required=True, ondelete='restrict')
    name = fields.Char(related='concept_id.name')
    sequence = fields.Integer(default=10)
    role = fields.Selection(related='concept_id.role')
    calc = fields.Selection(related='concept_id.calc')
    quantity_label = fields.Char(related='concept_id.quantity_label')
    currency_id = fields.Many2one(related='request_id.currency_id')
    quantity = fields.Float(string='Cantidad', digits=(12, 2))
    rate = fields.Monetary(string='Tarifa')
    amount = fields.Monetary(string='Importe', compute='_compute_amount', store=True, readonly=False)

    _request_concept_uniq = models.Constraint('UNIQUE(request_id, concept_id)',
                                              'Cada renglón aparece una sola vez en la hoja.')

    @api.depends('quantity', 'rate', 'concept_id.calc')
    def _compute_amount(self):
        for line in self:
            if line.concept_id.calc == 'qty_rate':
                line.amount = line.quantity * line.rate
            else:
                line.amount = line.amount or 0.0
