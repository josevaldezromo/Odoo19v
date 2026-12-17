# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _letters(n):
    """1 -> A, 26 -> Z, 27 -> AA (por si un folio supera 26 reentradas del cliente)."""
    result = ''
    while n:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


class FolioReentry(models.Model):
    _name = 'folio.reentry'
    _description = 'Reentrada de folio'
    _rec_name = 'full_code'
    _order = 'id desc'

    folio_id = fields.Many2one(
        'folio.folio', string='Folio', required=True, ondelete='restrict', index=True,
    )
    kind = fields.Selection(
        [('workshop', 'Por 0 (atribuible a taller)'),
         ('customer', 'Solicitada por el cliente')],
        string='Tipo de reentrada', required=True,
    )
    # Regla PROVISIONAL: por 0 -> sufijo "0"; cliente -> A, B, C... en orden.
    suffix = fields.Char(string='Sufijo', readonly=True, copy=False)
    full_code = fields.Char(
        string='Código de reentrada', compute='_compute_full_code', store=True, index=True,
    )
    reason = fields.Text(string='Motivo', required=True)
    date = fields.Datetime(string='Fecha', default=fields.Datetime.now, readonly=True)
    user_id = fields.Many2one(
        'res.users', string='Registrado por', default=lambda self: self.env.user, readonly=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Empresa que registró', default=lambda self: self.env.company,
        readonly=True,
    )

    @api.depends('folio_id.code', 'suffix')
    def _compute_full_code(self):
        for rec in self:
            rec.full_code = '%s-%s' % (rec.folio_id.code, rec.suffix) if rec.suffix else False

    # En base de datos (no en Python) para que dos registros simultáneos no obtengan
    # la misma letra. Las reentradas "por 0" quedan fuera: hoy todas llevan "-0"
    # (pendiente de decidir cómo distinguirlas).
    _customer_suffix_uniq = models.UniqueIndex(
        "(folio_id, suffix) WHERE kind = 'customer'",
        'Ya existe una reentrada del cliente con esa letra para este folio. Inténtalo de nuevo.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        counters = {}
        for vals in vals_list:
            kind = vals.get('kind')
            if kind == 'workshop':
                vals['suffix'] = '0'
            elif kind == 'customer':
                folio_id = vals.get('folio_id')
                if folio_id not in counters:
                    counters[folio_id] = self.sudo().search_count([
                        ('folio_id', '=', folio_id), ('kind', '=', 'customer'),
                    ])
                counters[folio_id] += 1
                vals['suffix'] = _letters(counters[folio_id])
        return super().create(vals_list)

    def write(self, vals):
        # Una reentrada es un registro histórico: motivo, usuario y fecha quedan
        # tal como se registraron. (El campo calculado full_code no pasa por write.)
        if self:
            raise UserError(_('Una reentrada no se puede modificar una vez registrada.'))
        return super().write(vals)

    def action_confirm(self):
        # El registro ya quedó guardado al pulsar el botón; solo cerramos el diálogo.
        return {'type': 'ir.actions.act_window_close'}

    def unlink(self):
        if not self.env.context.get('module_uninstall'):
            raise UserError(_('Una reentrada no se elimina.'))
        return super().unlink()
