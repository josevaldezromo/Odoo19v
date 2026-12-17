# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import models

# Estados del lead que ya son finales: no se tocan al confirmar otra venta.
FINAL_STATUS_XMLIDS = ('corpdiam_crm_marketing.opt_status_cerrado', 'corpdiam_crm_marketing.opt_status_ganado')


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _action_confirm(self):
        res = super()._action_confirm()
        self._mkt_close_leads()
        return res

    def _mkt_close_leads(self):
        """Venta confirmada: el prospecto de Marketing pasa solo a «Cerrado» (si la empresa usa Marketing)."""
        closed = self.env.ref(FINAL_STATUS_XMLIDS[0], raise_if_not_found=False)
        if not closed:
            return
        final = closed | (self.env.ref(FINAL_STATUS_XMLIDS[1], raise_if_not_found=False) or closed)
        leads = self.sudo().opportunity_id.filtered(
            lambda lead: (lead.company_id or self.env.company).crm_mkt_enabled and lead.mkt_status_id not in final)
        if leads:
            leads.mkt_status_id = closed
