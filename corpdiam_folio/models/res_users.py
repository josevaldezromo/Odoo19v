# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import AccessError

GROUP_OPERATOR = 'corpdiam_folio.group_folio_operator'
GROUP_TALLER = 'corpdiam_folio.group_folio_taller'
GROUP_MANAGER = 'corpdiam_folio.group_folio_manager'

FOLIO_ROLES = [
    ('none', 'Solo consulta'),
    ('operator', 'Asigna folios'),
    ('taller', 'Taller'),
    ('operator_taller', 'Asigna folios y Taller'),
    ('manager', 'Administrador'),
]
# Rol -> grupos explícitos (el administrador ya incluye operador y taller).
ROLE_GROUPS = {
    'none': (),
    'operator': (GROUP_OPERATOR,),
    'taller': (GROUP_TALLER,),
    'operator_taller': (GROUP_OPERATOR, GROUP_TALLER),
    'manager': (GROUP_MANAGER,),
}


class ResUsers(models.Model):
    """Panel Folios > Configuración > Usuarios: dar de alta el rol en un solo campo,
    sin modo desarrollador. El administrador de folios puede cambiar SOLO este campo
    (solo toca los grupos del folio; nunca empresas ni otros permisos)."""
    _inherit = 'res.users'

    folio_role = fields.Selection(
        FOLIO_ROLES, string='Rol en Folios',
        compute='_compute_folio_role', inverse='_inverse_folio_role',
        help='Solo consulta: ve todos los folios. Asigna folios: crea folios de sus empresas. '
             'Taller: cambia etapas, sube fotos y registra reentradas. '
             'Administrador: todo lo anterior y además configura y corrige.',
    )
    folio_companies = fields.Char(
        string='Puede asignar folios de', compute='_compute_folio_info',
        help='Empresas permitidas del usuario que tienen prefijo de folio.')
    folio_warning = fields.Char(string='Aviso', compute='_compute_folio_info')

    @api.depends('all_group_ids')
    def _compute_folio_role(self):
        manager, operator, taller = (self.env.ref(x) for x in (GROUP_MANAGER, GROUP_OPERATOR, GROUP_TALLER))
        for user in self:
            groups = user.sudo().all_group_ids
            if manager in groups:
                user.folio_role = 'manager'
            elif operator in groups and taller in groups:
                user.folio_role = 'operator_taller'
            elif operator in groups:
                user.folio_role = 'operator'
            elif taller in groups:
                user.folio_role = 'taller'
            else:
                user.folio_role = 'none'

    def _check_can_set_folio_role(self):
        # Necesario: res.users da permiso de escritura a todo usuario interno (para su propia
        # ficha) y la regla que protege fichas ajenas solo se evalúa al escribir columnas
        # guardadas; folio_role no se guarda, así que sin esta comprobación cualquiera podría
        # darse (o dar) el rol de administrador.
        if not (self.env.su or self.env.user._is_admin() or self.env.user.has_group(GROUP_MANAGER)):
            raise AccessError(_('Solo un administrador de Folios puede cambiar el rol de una persona.'))

    def _inverse_folio_role(self):
        self._check_can_set_folio_role()
        folio_groups = [self.env.ref(x) for x in (GROUP_MANAGER, GROUP_OPERATOR, GROUP_TALLER)]
        for user in self:
            wanted = {self.env.ref(x) for x in ROLE_GROUPS[user.folio_role or 'none']}
            commands = [(3, g.id) for g in folio_groups if g not in wanted] + [(4, g.id) for g in wanted]
            user.sudo().write({'group_ids': commands})

    @api.depends('company_ids', 'folio_role')
    def _compute_folio_info(self):
        for user in self:
            companies = user.sudo().company_ids.filtered('folio_prefix')
            user.folio_companies = ', '.join(
                '%s (%s)' % (c.name, c.folio_prefix) for c in companies) or False
            can_assign = user.folio_role in ('operator', 'operator_taller', 'manager')
            user.folio_warning = (
                _('No podrá asignar folios: ninguna de sus empresas tiene prefijo. '
                  'Pide a un administrador de Odoo que le agregue la empresa.')
                if can_assign and not companies else False)

    def write(self, vals):
        # El administrador de folios (sin ser administrador de Odoo) puede cambiar
        # únicamente el rol en folios de usuarios internos.
        if (set(vals) == {'folio_role'} and not self.env.su
                and not self.env.user._is_admin()
                and self.env.user.has_group(GROUP_MANAGER)):
            if self.filtered('share'):
                raise AccessError(_('Los roles de folio son solo para usuarios internos.'))
            return super(ResUsers, self.sudo()).write(vals)
        return super().write(vals)

    # ------------------------------------------------------------------ roles de Taller (interruptores)
    # Cada módulo de Taller agrega en el panel una columna sí/no para su rol con estos dos métodos.
    def _workshop_has_group(self, field_name, xmlid):
        group = self.env.ref(xmlid, raise_if_not_found=False)
        for user in self:
            user[field_name] = bool(group) and group in user.sudo().all_group_ids

    def _workshop_set_group(self, field_name, xmlid):
        if not (self.env.su or self.env.user._is_admin()):
            raise AccessError(_('Solo un administrador de Odoo da o quita roles de Taller.'))
        group = self.env.ref(xmlid)
        wanted = {user: user[field_name] for user in self}
        for user, on in wanted.items():
            user.sudo().write({'group_ids': [(4 if on else 3, group.id)]})
