# Desarrollado por Carolina Ruiz (Corpdiam).
"""Mis prospectos: los leads que Marketing le pasa a cada vendedora, dentro de «Mis ventas»."""
from odoo import _, api, fields, models
from odoo.fields import Domain

from .sale_order import desk_schedule_activity


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    # Solo en «Mis prospectos» salen todas las columnas de estado (como el tablero de HubSpot); en las pantallas de
    # Marketing todo sigue igual.
    mkt_status_id = fields.Many2one(group_expand='_desk_expand_status')

    @api.model
    def _desk_expand_status(self, statuses, domain):
        if not self.env.context.get('desk_leads_scope'):
            return statuses
        return self.env['crm.mkt.option'].search([('kind', '=', 'status')])

    @api.model
    def _desk_leads_domain(self):
        scope = self.env['res.users']._desk_seller_scope()
        return [('user_id', '!=', False)] if scope is None else [('user_id', 'in', scope.ids)]

    # La pantalla se filtra sola según quién la abre (sin depender del enlace ni de la URL): la vendedora no ve los
    # prospectos sin asignar ni los de otras.
    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        if self.env.context.get('desk_leads_scope'):
            domain = Domain.AND([domain or [], self._desk_leads_domain()])
        return super().web_search_read(domain, specification, offset=offset, limit=limit, order=order,
                                       count_limit=count_limit)

    @api.model
    def web_read_group(self, domain, groupby, *args, **kwargs):
        if self.env.context.get('desk_leads_scope'):
            domain = Domain.AND([domain or [], self._desk_leads_domain()])
        return super().web_read_group(domain, groupby, *args, **kwargs)

    def _desk_new(self, mode):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.action_desk_quick_sale')
        scope = self.env['res.users']._desk_seller_scope()
        seller = self.user_id if self.user_id and (scope is None or self.user_id in scope) else self.env.user
        action['context'] = {'default_lead_id': self.id, 'default_mode': mode, 'default_seller_id': seller.id,
                             'dialog_size': 'large'}
        return action

    def action_desk_sell(self):
        return self._desk_new('sale')

    def action_desk_quote(self):
        return self._desk_new('quote')

    def action_desk_schedule_activity(self):
        return desk_schedule_activity(self)

    def action_desk_open(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'crm.lead', 'res_id': self.id, 'view_mode': 'form',
                'name': _('Prospecto'),
                'views': [(self.env.ref('corpdiam_sales_desk.crm_lead_view_form_desk').id, 'form')]}
