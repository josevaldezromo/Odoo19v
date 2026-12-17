from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    purchase_crm_tracking_enabled = fields.Boolean(
        string="Habilitar Seguimiento de Compras, CRM y Aprobaciones",
        groups="base.group_system",
        default=False,
        help="Activa el seguimiento de etapas e historial de compras, Hold Proveedor, "
        "actividades de seguimiento/Hold en CRM y autocompletado de aprobaciones desde Ventas.",
    )
    crm_followup_days = fields.Integer(
        string="Días para seguimiento CRM tras Cotización Enviada",
        groups="base.group_system",
        default=3,
        help="Plazo en días para la actividad 'Dar seguimiento' al pasar una oportunidad "
        "a la etapa de cotización enviada (72 h por defecto).",
    )
    crm_followup_stage_name = fields.Char(
        string="Etapa CRM de seguimiento de cotización",
        groups="base.group_system",
        default="Cotización Enviada",
        help="Nombre exacto de la etapa del pipeline CRM que dispara la actividad de seguimiento.",
    )
    crm_hold_stage_name = fields.Char(
        string="Etapa CRM de Hold de Productos",
        groups="base.group_system",
        default="Hold de Productos",
        help="Nombre exacto de la etapa del pipeline CRM que dispara las actividades de apartado a Compras e Inventario.",
    )
    crm_hold_purchase_user_id = fields.Many2one(
        "res.users",
        string="Usuario responsable de Compras (Hold CRM)",
        groups="base.group_system",
        domain="[('share', '=', False)]",
        help="Usuario interno asignado a la actividad de Compras cuando una oportunidad entra en Hold de Productos.",
    )
    crm_hold_inventory_user_id = fields.Many2one(
        "res.users",
        string="Usuario responsable de Inventario (Hold CRM)",
        groups="base.group_system",
        domain="[('share', '=', False)]",
        help="Usuario interno asignado a la actividad de Inventario cuando una oportunidad entra en Hold de Productos.",
    )
    purchase_hold_cutoff_note = fields.Char(
        string="Nota de corte Hold Proveedor",
        groups="base.group_system",
        default="Corte: USA antes de 2:00 p.m. / India antes de 5:30 p.m.",
        help="Nota agregada a la actividad 'Confirmar Hold Proveedor' al confirmar una orden de compra.",
    )

    @api.constrains("crm_followup_days")
    def _check_crm_followup_days(self):
        for company in self:
            if company.crm_followup_days < 0:
                raise ValidationError(
                    _("Los días de seguimiento CRM no pueden ser negativos.")
                )
