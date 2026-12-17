from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CorpdiamGemRestockWizard(models.TransientModel):
    _name = "corpdiam.gem.restock.wizard"
    _description = "Solicitar Resurtido vía Compras"

    source_lot_id = fields.Many2one("stock.lot", string="Pieza Modelo", required=True, readonly=True)
    has_certificate = fields.Boolean(compute="_compute_has_certificate")
    vendor_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        required=True,
        domain="[('supplier_rank', '>', 0)]",
    )
    qty = fields.Float(string="Cantidad / CTW a Resurtir", default=1.0, required=True, digits=(8, 3))
    price_unit = fields.Float(string="Costo Estimado Unitario (MXN)", digits="Product Price")
    note = fields.Text(string="Notas para Compras")

    @api.depends("source_lot_id")
    def _compute_has_certificate(self):
        for w in self:
            w.has_certificate = bool((w.source_lot_id.gem_cert_number or "").strip())

    def action_create_restock_po(self):
        self.ensure_one()
        res = self.env["purchase.order"].action_request_restock_from_lot(
            self.source_lot_id.id,
            self.vendor_id.id,
            qty=self.qty,
            price_unit=self.price_unit,
            note=self.note or "",
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Solicitud de Compra — %s") % res["po_name"],
            "res_model": "purchase.order",
            "res_id": res["po_id"],
            "view_mode": "form",
            "target": "current",
        }
