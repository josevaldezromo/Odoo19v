# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

GROUP_PRICE = 'corpdiam_sale_quote_validity.group_quote_price'
LEGEND_CHOICES = [('yes', 'Incluye'), ('no', 'No incluye')]


class WorkshopQuoteLegend(models.Model):
    """Leyenda de la cotización de Taller (minuta con la Dra., 18-dic): «incluye / no incluye montado,
    piedra, cadena». En cada cotización Taller marca Incluye o No incluye; vacío = no se dice nada."""
    _name = 'workshop.quote.legend'
    _description = 'Leyenda de la cotización de Taller'
    _order = 'sequence, id'

    name = fields.Char(string='Concepto', required=True, help='Por ejemplo: montado, piedra, cadena.')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    @api.model_create_multi
    def create(self, vals_list):
        legends = super().create(vals_list)
        # Una leyenda nueva aparece también en las solicitudes que esperan precio.
        self.env['workshop.quote.request'].sudo().search(
            [('state', 'in', ('draft', 'requested', 'quoted'))])._ensure_legends()
        return legends


class WorkshopQuoteLegendLine(models.Model):
    _name = 'workshop.quote.legend.line'
    _description = 'Leyenda de una cotización de Taller'
    _order = 'sequence, id'

    request_id = fields.Many2one('workshop.quote.request', required=True, ondelete='cascade', index=True)
    legend_id = fields.Many2one('workshop.quote.legend', string='Concepto', required=True, ondelete='restrict')
    name = fields.Char(related='legend_id.name')
    sequence = fields.Integer(related='legend_id.sequence', store=True)
    choice = fields.Selection(LEGEND_CHOICES, string='¿Incluye?')

    _request_legend_uniq = models.Constraint('UNIQUE(request_id, legend_id)',
                                             'Cada leyenda aparece una sola vez en la cotización.')

    def write(self, vals):
        if 'choice' in vals and not self.env.su:
            if not self.env.user.has_group(GROUP_PRICE):
                raise UserError(_('Las leyendas de la cotización las pone Taller.'))
            if self.filtered(lambda l: l.request_id.state not in ('requested', 'quoted')):
                raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        return super().write(vals)


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    legend_line_ids = fields.One2many('workshop.quote.legend.line', 'request_id', string='Leyendas')
    legend_extra = fields.Text(string='Adicionales',
                               help='Renglón libre de la cotización. Por ejemplo: «Incluye estuche de piel».')
    legend_text = fields.Text(string='Incluye / no incluye', compute='_compute_legend_text')

    @api.depends('legend_line_ids.choice', 'legend_line_ids.name', 'legend_extra')
    def _compute_legend_text(self):
        for request in self:
            lines = request.legend_line_ids.sorted('sequence')
            parts = []
            for choice, label in (('yes', _('Incluye')), ('no', _('No incluye'))):
                names = [n.lower() for n in lines.filtered(lambda l: l.choice == choice).mapped('name')]
                if names:
                    joined = names[0] if len(names) == 1 else _('%(first)s y %(last)s', first=', '.join(names[:-1]),
                                                                  last=names[-1])
                    parts.append('%s %s.' % (label, joined))
            if (request.legend_extra or '').strip():
                parts.append(request.legend_extra.strip())
            request.legend_text = '\n'.join(parts) or False

    def _ensure_legends(self):
        legends = self.env['workshop.quote.legend'].sudo().search([])
        Line = self.env['workshop.quote.legend.line'].sudo()
        for request in self.sudo():
            missing = legends - request.legend_line_ids.legend_id
            if missing:
                Line.create([{'request_id': request.id, 'legend_id': l.id} for l in missing])

    @api.model_create_multi
    def create(self, vals_list):
        requests = super().create(vals_list)
        requests._ensure_legends()
        return requests

    def write(self, vals):
        if 'legend_extra' in vals and not self.env.su:
            if not self._is_pricer():
                raise UserError(_('Las leyendas de la cotización las pone Taller.'))
            if self.filtered(lambda r: r.state not in ('requested', 'quoted')):
                raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        return super().write(vals)

    def _price_notice_extra(self):
        extra = super()._price_notice_extra()
        return '\n'.join(filter(None, [extra, self.legend_text]))
