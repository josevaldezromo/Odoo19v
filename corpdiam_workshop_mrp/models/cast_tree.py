# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class WorkshopCastTree(models.Model):
    """Árbol de casteo: varios folios (sus resinas) se vacían juntos con la misma aleación.
    Guarda el oro que se metió y lo que salió, para la trazabilidad árbol–folio."""
    _name = 'workshop.cast.tree'
    _description = 'Árbol de casteo'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Árbol', required=True, readonly=True, copy=False, default='/')
    date = fields.Date(string='Fecha', default=fields.Date.context_today, required=True, tracking=True)
    workshop_id = fields.Many2one('folio.workshop', string='Taller', tracking=True,
                                  default=lambda self: self.env.ref('corpdiam_folio.workshop_mss', raise_if_not_found=False))
    metal = fields.Char(string='Metal / aleación', tracking=True, help='Por ejemplo: oro blanco 14K.')
    folio_ids = fields.One2many('folio.folio', 'cast_tree_id', string='Folios')
    folio_count = fields.Integer(string='Piezas', compute='_compute_folio_count')
    gold_weight_in = fields.Float(string='Oro que entra (g)', digits=(12, 3), tracking=True)
    gold_weight_out = fields.Float(string='Oro de las piezas (g)', compute='_compute_weights', digits=(12, 3))
    gold_weight_rest = fields.Float(string='Botón / recuperado (g)', digits=(12, 3), tracking=True,
                                    help='Lo que sobra del árbol (botón, bebederos) y se recupera.')
    gold_weight_loss = fields.Float(string='Merma (g)', compute='_compute_weights', digits=(12, 3))
    note = fields.Text(string='Notas')
    state = fields.Selection([('draft', 'Armando'), ('cast', 'Vaciado')], string='Estado', default='draft',
                             required=True, readonly=True, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('workshop.cast.tree') or '/'
        return super().create(vals_list)

    @api.depends('folio_ids')
    def _compute_folio_count(self):
        for tree in self:
            tree.folio_count = len(tree.folio_ids)

    @api.depends('folio_ids.gold_weight_cast', 'gold_weight_in', 'gold_weight_rest')
    def _compute_weights(self):
        for tree in self:
            tree.gold_weight_out = sum(tree.folio_ids.mapped('gold_weight_cast'))
            tree.gold_weight_loss = (tree.gold_weight_in - tree.gold_weight_out - tree.gold_weight_rest) if tree.gold_weight_in else 0

    def action_cast(self):
        for tree in self:
            if not tree.folio_ids:
                raise UserError(_('Agrega los folios del árbol %s.', tree.name))
            if not tree.gold_weight_in:
                raise UserError(_('Registra el oro que entra al árbol %s.', tree.name))
            tree.state = 'cast'
            for folio in tree.folio_ids:
                folio.sudo().message_post(body=_('Vaciado en el árbol %(tree)s (%(metal)s).', tree=tree.name,
                                                 metal=tree.metal or '—'))
        return True
