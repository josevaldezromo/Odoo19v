# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

MODES = [('off', 'Apagado'), ('pilot', 'Piloto'), ('all', 'Todas')]
AREAS = [('sales', 'Ventas'), ('marketing', 'Marketing'), ('logistics', 'Logística'), ('workshop', 'Taller'),
         ('general', 'General')]


class CorpdiamFeature(models.Model):
    """Una función de Corpdiam que se enciende por empresa (y, en piloto, solo para algunas personas)."""
    _name = 'corpdiam.feature'
    _description = 'Función de Corpdiam'
    _order = 'area, sequence, id'

    name = fields.Char(string='Función', required=True, translate=False)
    code = fields.Char(string='Código', required=True, help='Lo usa el código de los módulos; no se cambia.')
    sequence = fields.Integer(default=10)
    area = fields.Selection(AREAS, string='Área', required=True, default='general')
    description = fields.Text(string='Qué hace')
    module = fields.Char(string='Módulo', help='Nombre técnico del módulo que trae la función.')
    module_installed = fields.Boolean(string='Instalado', compute='_compute_module_installed')
    company_field = fields.Char(
        string='Interruptor de la empresa',
        help='Nombre técnico del interruptor en la empresa (p. ej. desk_enabled). Apagado/Piloto/Todas lo mueven.')
    allow_pilot = fields.Boolean(
        string='Admite piloto', default=True,
        help='Apagado si la función solo tiene sentido para toda la empresa (reglas de fondo, sin pantallas).')
    menu_xmlids = fields.Char(
        string='Menús (identificadores)',
        help='Menús de la función separados por coma, como módulo.id_del_menú. Los que no existan se ignoran.')
    extra_menu_ids = fields.Many2many(
        'ir.ui.menu', 'corpdiam_feature_extra_menu_rel', 'feature_id', 'menu_id', string='Otros menús',
        help='Menús que se agregan a mano (p. ej. de otros módulos) para esconderlos junto con la función.')
    menu_ids = fields.Many2many('ir.ui.menu', string='Menús', compute='_compute_menu_ids')
    line_ids = fields.One2many('corpdiam.feature.company', 'feature_id', string='Por empresa')
    today_label = fields.Char(string='Hoy', compute='_compute_today_label',
                              help='Empresas donde el interruptor está encendido ahora mismo.')

    _code_unique = models.Constraint('UNIQUE(code)', 'Ya existe una función con ese código.')

    @api.depends('module')
    def _compute_module_installed(self):
        names = [m for m in self.mapped('module') if m]
        installed = set(self.env['ir.module.module'].sudo().search(
            [('name', 'in', names), ('state', '=', 'installed')]).mapped('name')) if names else set()
        for feature in self:
            feature.module_installed = not feature.module or feature.module in installed

    @api.depends('menu_xmlids', 'extra_menu_ids')
    def _compute_menu_ids(self):
        for feature in self:
            feature.menu_ids = feature._resolve_menus()

    def _resolve_menus(self):
        self.ensure_one()
        menus = self.env['ir.ui.menu']
        for xmlid in (self.menu_xmlids or '').replace('\n', ',').split(','):
            xmlid = xmlid.strip()
            if xmlid:
                menu = self.env.ref(xmlid, raise_if_not_found=False)
                if menu and menu._name == 'ir.ui.menu':
                    menus |= menu
        return menus | self.extra_menu_ids

    @api.depends('company_field')
    def _compute_today_label(self):
        companies = self.env['res.company'].sudo().search([])
        for feature in self:
            if not feature._has_company_field():
                feature.today_label = _('Sin interruptor (según el renglón)')
                continue
            on = companies.filtered(lambda c: c[feature.company_field])
            feature.today_label = ', '.join(on.mapped('name')) or _('Apagado en todas')

    def _has_company_field(self):
        self.ensure_one()
        field = self.env['res.company']._fields.get(self.company_field or '')
        return bool(field and field.type == 'boolean')

    def _company_switch(self, company):
        self.ensure_one()
        return bool(company.sudo()[self.company_field]) if self._has_company_field() else True

    # ------------------------------------------------------------------ consulta (la usan los demás módulos)
    @api.model
    def _is_on(self, code, company=None, user=None):
        """¿Está encendida la función en la empresa (y para esa persona, si se da)?
        Sin renglón para la empresa manda el interruptor de la empresa, como siempre."""
        company = company or self.env.company
        feature = self.sudo().search([('code', '=', code)], limit=1)
        if not feature:
            return True
        line = feature.line_ids.filtered(lambda l: l.company_id == company)[:1]
        if not line:
            return feature._company_switch(company)
        if line.mode == 'off':
            return False
        if line.mode == 'pilot' and user is not None and feature.allow_pilot:
            return user in line.user_ids
        return True

    @api.model
    def _hidden_menu_ids(self, user, company):
        """Menús a esconder: solo de funciones con renglón en esta empresa (sin renglón, todo como hoy)."""
        hidden = set()
        lines = self.env['corpdiam.feature.company'].sudo().search(
            [('company_id', '=', company.id), ('mode', '!=', 'all')])
        for line in lines:
            if line.mode == 'pilot' and (user in line.user_ids or not line.feature_id.allow_pilot):
                continue
            hidden.update(line.feature_id._resolve_menus().ids)
        return hidden

    def action_fill_companies(self):
        """Un renglón por empresa con lo que hay hoy (encendido = Todas, apagado = Apagado). No cambia nada."""
        companies = self.env['res.company'].sudo().search([])
        for feature in self:
            missing = companies - feature.line_ids.company_id
            self.env['corpdiam.feature.company'].with_context(corpdiam_rollout_no_sync=True).create([
                {'feature_id': feature.id, 'company_id': company.id,
                 'mode': 'all' if feature._company_switch(company) else 'off'} for company in missing])
        return True


class CorpdiamFeatureCompany(models.Model):
    _name = 'corpdiam.feature.company'
    _description = 'Función de Corpdiam por empresa'
    _order = 'feature_id, company_id'

    feature_id = fields.Many2one('corpdiam.feature', string='Función', required=True, ondelete='cascade',
                                 index=True)
    area = fields.Selection(related='feature_id.area', store=True)
    allow_pilot = fields.Boolean(related='feature_id.allow_pilot')
    company_id = fields.Many2one('res.company', string='Empresa', required=True, ondelete='cascade', index=True)
    mode = fields.Selection(MODES, string='Modo', required=True, default='off')
    user_ids = fields.Many2many(
        'res.users', 'corpdiam_feature_company_user_rel', 'line_id', 'user_id', string='Personas del piloto',
        domain="[('share', '=', False), ('company_ids', 'in', company_id)]")
    note = fields.Char(string='Nota')

    _feature_company_unique = models.Constraint('UNIQUE(feature_id, company_id)',
                                                'Esa función ya tiene renglón para esa empresa.')

    @api.constrains('mode', 'feature_id')
    def _check_pilot(self):
        for line in self:
            if line.mode == 'pilot' and not line.feature_id.allow_pilot:
                raise ValidationError(_('«%s» es para toda la empresa: elige Apagado o Todas.', line.feature_id.name))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._sync_company_switch()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if 'mode' in vals or 'company_id' in vals or 'feature_id' in vals:
            self._sync_company_switch()
        return res

    def _sync_company_switch(self):
        if self.env.context.get('corpdiam_rollout_no_sync'):
            return
        for line in self:
            feature = line.feature_id
            if not feature._has_company_field():
                continue
            value = line.mode != 'off'
            company = line.company_id.sudo()
            if company[feature.company_field] != value:
                company.with_context(corpdiam_rollout_no_sync=True).write({feature.company_field: value})
