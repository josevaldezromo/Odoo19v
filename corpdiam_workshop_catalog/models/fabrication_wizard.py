# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .catalog_codes import CODE_ORDER, first_number, is_empty_option, option_label

BOXES = [
    ('block', 'danger', 'fa-ban', 'Así no se puede fabricar'),
    ('warn', 'warning', 'fa-exclamation-triangle', 'Taller recomienda'),
    ('info', 'info', 'fa-info-circle', 'Se le avisa a Taller'),
]


class WorkshopFabricationWizard(models.TransientModel):
    _inherit = 'workshop.fabrication.wizard'

    catalog_enabled = fields.Boolean(compute='_compute_catalog_review')
    config_code = fields.Char(string='Código de configuración', compute='_compute_catalog_review')
    catalog_review = fields.Html(string='Revisión de reglas', compute='_compute_catalog_review', sanitize=False)
    catalog_blocked = fields.Boolean(compute='_compute_catalog_review')

    def _catalog_state(self):
        """Lo que eligió la vendedora, por variable del catálogo: código, número y si está vacía."""
        self.ensure_one()
        variables = {}
        for line in self.line_ids:
            var = line.attribute_line_id.attribute_id.workshop_code
            if not var:
                continue
            value = line.value_id
            custom = (line.custom_value or '').strip() if value.is_custom else ''
            code = (value.product_attribute_value_id.workshop_code or '').upper() or False
            # «No aplica» con código (GP0, DU0…) es una elección; «----» o «N/A» sin código, vacío.
            empty = not value or (value.is_custom and not custom) or \
                (is_empty_option(value.name) and not custom and not code)
            data = {
                'code': code,
                'num': first_number(custom) if custom else first_number(option_label(value.name)),
                'empty': empty,
            }
            if var not in variables or variables[var]['empty']:
                variables[var] = data
        return {'family': self.product_tmpl_id.workshop_family or False, 'vars': variables,
                'photos': len(self.photo_ids)}

    def _catalog_config_code(self, state):
        if not state['family']:
            return False
        parts = [state['family']] + [state['vars'][var]['code'] for var in CODE_ORDER
                                     if var in state['vars'] and state['vars'][var]['code']
                                     and not state['vars'][var]['empty']]
        return '-'.join(parts)

    def _catalog_result(self):
        self.ensure_one()
        if self.kind != 'fabrication' or not self.product_tmpl_id \
                or not self.company_id.sudo().workshop_catalog_rules_enabled:
            return None, None
        state = self._catalog_state()
        return state, self.env['workshop.config.rule']._review(state)

    @api.depends('kind', 'product_tmpl_id', 'company_id', 'line_ids.value_id', 'line_ids.custom_value', 'photo_ids')
    def _compute_catalog_review(self):
        for wizard in self:
            state, result = wizard._catalog_result()
            wizard.catalog_enabled = bool(state)
            wizard.config_code = wizard._catalog_config_code(state) if state else False
            wizard.catalog_blocked = bool(result and result['block'])
            wizard.catalog_review = wizard._catalog_html(state, result) if state else False

    def _catalog_html(self, state, result):
        html = Markup()
        for key, color, icon, title in BOXES:
            if not result[key]:
                continue
            items = Markup('').join(Markup('<li>%s</li>') % escape(text) for text in result[key])
            html += Markup('<div class="alert alert-%s mb-2 py-2" role="status"><b><i class="fa %s me-1"/>%s</b>'
                           '<ul class="mb-0 mt-1">%s</ul></div>') % (color, icon, _(title), items)
        if not html:
            if not state['family']:
                return False
            html = Markup('<div class="alert alert-success mb-2 py-2" role="status"><i class="fa fa-check me-1"/>%s</div>') \
                % _('Cumple las reglas de Taller para esta pieza.')
        return html

    def action_add(self):
        self.ensure_one()
        state, result = self._catalog_result()
        if result and result['block']:
            raise UserError(_('Así no se puede fabricar:\n%s', '\n'.join('• ' + text for text in result['block'])))
        order = self.order_id
        before = order.order_line
        action = super().action_add()
        if state:
            notes = result['warn'] + result['info']
            requests = self.env['workshop.quote.request'].search([('sale_line_id', 'in', (order.order_line - before).ids)])
            requests.write({'config_code': self._catalog_config_code(state),
                            'rule_notes': '\n'.join('• ' + text for text in notes) or False})
        return action
