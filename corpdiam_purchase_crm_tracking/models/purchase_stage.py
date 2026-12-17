from odoo import fields, models


class CorpdiamPurchaseStage(models.Model):
    _name = "corpdiam.purchase.stage"
    _description = "Etapa de Compra"
    _order = "sequence, id"

    name = fields.Char(string="Etapa", required=True)
    sequence = fields.Integer(string="Secuencia", default=10)
    fold = fields.Boolean(string="Plegada en Kanban", default=False)
    active = fields.Boolean(string="Activo", default=True)
    description = fields.Text(string="Descripción")


class CorpdiamPurchaseStageHistory(models.Model):
    _name = "corpdiam.purchase.stage.history"
    _description = "Historial de Etapas de Compra"
    _order = "date_end desc, id desc"

    name = fields.Char(string="Referencia", required=True)
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="Orden de Compra",
        required=True,
        ondelete="cascade",
        index=True,
    )
    stage_id = fields.Many2one(
        "corpdiam.purchase.stage",
        string="Etapa",
        required=True,
        ondelete="restrict",
        index=True,
    )
    date_start = fields.Datetime(string="Fecha de inicio", required=True)
    date_end = fields.Datetime(string="Fecha de fin", required=True)
    duration_hours = fields.Float(
        string="Duración (horas)",
        digits=(16, 2),
        required=True,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        index=True,
        default=lambda self: self.env.company,
    )
