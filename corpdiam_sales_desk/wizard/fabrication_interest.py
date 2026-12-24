# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import api, fields, models

# Pieza de interés (dato de Marketing) → palabras con las que se reconocen sus piezas de Taller.
# La pieza de interés solo sugiere: no se cambia si en «+ Fabricación» eligen otra cosa.
INTEREST_WORDS = {
    'anillo': ('anillo', 'solitario', 'tiffany'),
    'anillo de compromiso': ('anillo', 'solitario', 'tiffany'),
    'argolla': ('argolla',),
    'churumbelas': ('churumbela',),
    'churumbela': ('churumbela',),
    'argolla + churumbela': ('argolla', 'churumbela'),
}


class WorkshopFabricationWizard(models.TransientModel):
    _inherit = 'workshop.fabrication.wizard'

    desk_piece_id = fields.Many2one(related='order_id.desk_piece_id', string='Pieza de interés')
    desk_interest_only = fields.Boolean(string='Solo lo de su pieza de interés', default=True)
    desk_interest_active = fields.Boolean(compute='_compute_desk_tmpl_ids')
    desk_tmpl_ids = fields.Many2many('product.template', compute='_compute_desk_tmpl_ids')

    @api.depends('kind', 'company_id', 'desk_piece_id', 'desk_interest_only')
    def _compute_desk_tmpl_ids(self):
        Template = self.env['product.template']
        for wizard in self:
            base = Template.search([('workshop_kind', '=', wizard.kind), ('sale_ok', '=', True),
                                    ('company_id', 'in', [wizard.company_id.id, False])])
            words = INTEREST_WORDS.get((wizard.desk_piece_id.name or '').strip().lower(), ())
            matching = base.filtered(lambda t: any(w in (t.name or '').lower() for w in words)) \
                if wizard.kind == 'fabrication' else Template
            wizard.desk_interest_active = bool(matching)
            wizard.desk_tmpl_ids = matching if matching and wizard.desk_interest_only else base
