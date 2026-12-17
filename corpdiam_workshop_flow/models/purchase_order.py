from odoo import _, api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    workshop_flow_enabled = fields.Boolean(
        compute="_compute_workshop_flow_enabled",
    )
    workshop_source_sale_id = fields.Many2one(
        "sale.order",
        string="Orden de Venta de Origen (Taller)",
        copy=False,
        index=True,
        tracking=True,
        help="Orden de venta comercial desde la cual se generó esta solicitud a Taller.",
    )
    workshop_source_sale_name = fields.Char(
        string="Referencia OV Origen",
        compute="_compute_workshop_source_sale_name",
    )

    def _compute_workshop_flow_enabled(self):
        for order in self:
            order.workshop_flow_enabled = bool(order.company_id.sudo().workshop_flow_enabled)

    @api.depends("workshop_source_sale_id")
    def _compute_workshop_source_sale_name(self):
        for order in self:
            order.workshop_source_sale_name = order.sudo().workshop_source_sale_id.name or False

    def action_view_workshop_source_sale(self):
        self.ensure_one()
        if not self.workshop_source_sale_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Orden de Venta de Origen"),
            "res_model": "sale.order",
            "view_mode": "form",
            "res_id": self.workshop_source_sale_id.id,
        }
