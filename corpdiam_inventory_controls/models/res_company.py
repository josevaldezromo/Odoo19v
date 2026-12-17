from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


RECIPIENT_ROLE_FIELDS = {
    "consignment": (
        "inventory_consignment_notify_user_ids",
        "inventory_consignment_notify_group_ids",
    ),
    "negative_stock": (
        "inventory_negative_stock_notify_user_ids",
        "inventory_negative_stock_notify_group_ids",
    ),
}


class ResCompany(models.Model):
    _inherit = "res.company"

    inventory_controls_enabled = fields.Boolean(
        string="Habilitar Controles de Inventario, Entregas y Consignación",
        groups="base.group_system",
        default=False,
        help="Activa los controles de entrega (cotejo de certificado, guía/costo, liquidación en cita), "
        "el ciclo de consignación en lotes/series y el aviso de stock negativo para esta empresa.",
    )
    inventory_delivery_controls_enabled = fields.Boolean(
        string="Exigir cotejo de certificado, guía/costo y liquidación en entregas",
        groups="base.group_system",
        default=True,
        help="Valida antes de entregar un pedido de venta: certificado cotejado, liquidación al 100% en cita "
        "o guía y costo real en envío por paquetería.",
    )
    inventory_consignment_enabled = fields.Boolean(
        string="Activar ciclo completo de Consignación",
        groups="base.group_system",
        default=True,
        help="Marca piezas recibidas de propietario externo en consignación, actualiza vencimientos con el cron diario, "
        "restablece vigencia al extender fecha y exige motivo/evidencia/guía al devolver al proveedor.",
    )
    inventory_consignment_default_days = fields.Integer(
        string="Días de consignación por defecto",
        groups="base.group_system",
        default=30,
        help="Plazo predeterminado en días para lotes recibidos en consignación cuando la transferencia no indique otro.",
    )
    inventory_consignment_warning_days = fields.Integer(
        string="Días de aviso previo 'Por vencer'",
        groups="base.group_system",
        default=7,
        help="Días de anticipación al vencimiento para marcar el lote como 'Por vencer' y notificar a los responsables.",
    )
    inventory_negative_stock_alert = fields.Boolean(
        string="Activar aviso de stock negativo",
        groups="base.group_system",
        default=True,
        help="Notifica a los destinatarios configurados (bandeja Odoo y plantilla de correo) cuando una existencia "
        "interna de un producto activo cruza de >= 0 a < 0.",
    )

    inventory_consignment_notify_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_ic_cons_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos a notificar (Consignación)",
        groups="base.group_system",
    )
    inventory_consignment_notify_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_ic_cons_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios a notificar (Consignación)",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    inventory_negative_stock_notify_group_ids = fields.Many2many(
        "res.groups",
        relation="res_company_ic_neg_group_rel",
        column1="company_id",
        column2="group_id",
        string="Grupos a notificar (Stock Negativo)",
        groups="base.group_system",
    )
    inventory_negative_stock_notify_user_ids = fields.Many2many(
        "res.users",
        relation="res_company_ic_neg_user_rel",
        column1="company_id",
        column2="user_id",
        string="Usuarios a notificar (Stock Negativo)",
        groups="base.group_system",
        domain="[('share', '=', False)]",
    )
    inventory_negative_stock_mail_template_id = fields.Many2one(
        "mail.template",
        string="Plantilla de correo (Stock Negativo)",
        groups="base.group_system",
        domain="[('model', '=', 'stock.quant')]",
        default=lambda self: self.env.ref(
            "corpdiam_inventory_controls.mail_template_negative_stock",
            raise_if_not_found=False,
        ),
    )

    @api.constrains("inventory_consignment_default_days", "inventory_consignment_warning_days")
    def _check_inventory_consignment_days(self):
        for company in self:
            if company.inventory_consignment_default_days < 1:
                raise ValidationError(
                    _("Los días de consignación por defecto deben ser al menos 1.")
                )
            if company.inventory_consignment_warning_days < 0:
                raise ValidationError(
                    _("Los días de aviso previo 'Por vencer' no pueden ser negativos.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies._inventory_controls_update_consignment_cron()
        return companies

    def write(self, vals):
        res = super().write(vals)
        if {"inventory_controls_enabled", "inventory_consignment_enabled"} & vals.keys():
            self._inventory_controls_update_consignment_cron()
        return res

    def _inventory_controls_update_consignment_cron(self):
        """Keep the daily consignment cron inactive unless at least one company enables consignment controls."""
        cron = self.env.ref(
            "corpdiam_inventory_controls.ir_cron_consignment_expiry_alerts",
            raise_if_not_found=False,
        )
        if cron:
            any_enabled = bool(
                self.sudo().search_count(
                    [
                        ("inventory_controls_enabled", "=", True),
                        ("inventory_consignment_enabled", "=", True),
                    ],
                    limit=1,
                )
            )
            if cron.sudo().active != any_enabled:
                cron.sudo().active = any_enabled

    def _get_inventory_control_users(self, role):
        """Return active internal users configured via user or group lists for this company."""
        self.ensure_one()
        spec = RECIPIENT_ROLE_FIELDS.get(role)
        if not spec:
            return self.env["res.users"]
        user_field, group_field = spec
        company_su = self.sudo()
        users = company_su[user_field].filtered(
            lambda u: u.active and not u.share and self.id in u.company_ids.ids
        )
        groups = company_su[group_field]
        if groups:
            users |= groups.mapped("user_ids").filtered(
                lambda u: u.active and not u.share and self.id in u.company_ids.ids
            )
        return users.filtered(lambda u: u.active and not u.share)

    def _get_inventory_control_partners(self, role):
        """Return partner recordset of configured recipients for this company."""
        self.ensure_one()
        return self._get_inventory_control_users(role).mapped("partner_id")
