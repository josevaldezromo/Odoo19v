# Desarrollado por Carolina Ruiz (Corpdiam).
from fnmatch import fnmatchcase

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from .catalog_codes import VARIABLES, fmt_mm

SEVERITIES = [('block', 'Bloquea'), ('warn', 'Recomienda'), ('info', 'Nota para Taller')]
CHECKS = [
    ('in', 'Tiene que ser'),
    ('not_in', 'No puede ser'),
    ('min', 'Mínimo (número)'),
    ('filled', 'Hay que especificar'),
    ('photos', 'Foto o render'),
    ('note', 'Solo avisar'),
]


def split_codes(text):
    return [code.strip().upper() for code in (text or '').replace(';', ',').split(',') if code.strip()]


class WorkshopConfigRule(models.Model):
    """Una regla del catálogo de Taller (R-01, R-02…). Se revisa en «+ Fabricación» con lo que eligió
    la vendedora: «cuando» (opción, número o ninguna = siempre) → «revisar» (tiene que ser, mínimo…)."""
    _name = 'workshop.config.rule'
    _description = 'Regla de fabricación'
    _order = 'family_codes, sequence, name, id'

    name = fields.Char(string='Regla', required=True, help='Como en el documento de Taller: R-01, R-02…')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    family_codes = fields.Char(
        string='Familias',
        help='Códigos de familia separados por coma (S, H, CH, AR…). Vacío: todas las fabricaciones.')
    when = fields.Char(
        string='Cuando',
        help='Opciones que encienden la regla, separadas por coma (basta una):\n'
             '• un código: CBI, HH4, GP9\n'
             '• cualquier opción de una variable menos una: HH!HH0 (tiene halo)\n'
             '• un número: CT>2, FG<1.8\n'
             '• comodines: ??14??18 (oro mixto)\n'
             'Vacío: siempre (en sus familias).')
    check = fields.Selection(CHECKS, string='Revisar', required=True, default='note')
    variable = fields.Char(string='Variable', help='Variable que se revisa: DU, ETU, FG, GP, HH, TMP, CT…')
    codes = fields.Char(string='Opciones', help='Para «Tiene que ser» / «No puede ser»: códigos separados por coma.')
    number = fields.Float(string='Mínimo', digits=(6, 3), help='Para «Mínimo»: por ejemplo 2.3 (mm) o 1 (ct).')
    severity = fields.Selection(SEVERITIES, string='Si no se cumple', required=True, default='warn')
    message = fields.Char(string='Qué se le dice', required=True, translate=False)

    @api.constrains('check', 'variable', 'codes')
    def _check_definition(self):
        for rule in self:
            if rule.check in ('in', 'not_in', 'min', 'filled') and not rule.variable:
                raise ValidationError(_('%s: falta la variable que se revisa.', rule.name))
            if rule.check in ('in', 'not_in') and not split_codes(rule.codes):
                raise ValidationError(_('%s: faltan las opciones.', rule.name))

    def _families(self):
        return split_codes(self.family_codes)

    # ------------------------------------------------------------------ evaluación
    @staticmethod
    def _token_true(token, state):
        variables = state['vars']
        for op in ('>=', '<=', '>', '<'):
            if op in token:
                var, _sep, number = token.partition(op)
                value = variables.get(var.strip(), {}).get('num')
                if value is None:
                    return False
                limit = float(number)
                return {'>=': value >= limit, '<=': value <= limit, '>': value > limit, '<': value < limit}[op]
        if '!' in token:
            var, _sep, code = token.partition('!')
            data = variables.get(var.strip())
            return bool(data and not data['empty'] and data['code'] != code.strip())
        return any(data['code'] and fnmatchcase(data['code'], token) for data in variables.values())

    def _applies(self, state):
        self.ensure_one()
        families = self._families()
        if families and state['family'] not in families:
            return False
        tokens = split_codes(self.when)
        return not tokens or any(self._token_true(token, state) for token in tokens)

    def _evaluate(self, state):
        """None si la regla no aplica o se cumple; si no, (gravedad, texto)."""
        self.ensure_one()
        if not self._applies(state):
            return None
        data = state['vars'].get((self.variable or '').upper())
        label = '%s · %s' % (self.name, self.message)
        if self.check == 'note':
            return self.severity, label
        if self.check == 'photos':
            return None if state['photos'] else (self.severity, label)
        if data is None:
            # La pieza no tiene esa opción: no se puede revisar aquí, Taller lo revisa.
            return ('info', label) if self.check in ('filled', 'min') else None
        if self.check == 'filled':
            return (self.severity, label) if data['empty'] else None
        if self.check == 'min':
            if data['num'] is None:
                return 'info', _('%(label)s (no se pudo revisar: %(var)s sin número)', label=label,
                                 var=VARIABLES.get(self.variable.upper(), self.variable))
            if data['num'] + 1e-9 >= self.number:
                return None
            return self.severity, _('%(label)s (elegiste %(value)s)', label=label, value=fmt_mm(data['num']))
        codes = split_codes(self.codes)
        ok = (not data['empty'] and data['code'] in codes) if self.check == 'in' \
            else (not data['empty'] and data['code'] not in codes)
        return None if ok else (self.severity, label)

    @api.model
    def _review(self, state):
        """Revisa todas las reglas activas: {'block': [...], 'warn': [...], 'info': [...]}."""
        result = {'block': [], 'warn': [], 'info': []}
        for rule in self.sudo().search([]):
            outcome = rule._evaluate(state)
            if outcome and outcome[1] not in result[outcome[0]]:
                result[outcome[0]].append(outcome[1])
        return result
