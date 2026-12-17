from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    workshop_flow_enabled = fields.Boolean(
        string="Habilitar Flujo Taller",
        groups="base.group_system",
        default=False,
        help="Activa el flujo multiempresa de Taller: botón SdC Taller, aviso de stock insuficiente, "
        "propagación de etapas/fechas a OC/OV, avance automático y alertas de proyecto.",
    )
    workshop_partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor Taller",
        groups="base.group_system",
        domain="['|', ('company_id', '=', False), ('company_id', '=', id)]",
        help="Contacto proveedor al que se generan las Solicitudes de Cotización (SdC Taller). "
        "Si se deja vacío, se buscará un contacto llamado exactamente 'Taller'.",
    )
    workshop_notify_insufficient_stock = fields.Boolean(
        string="Aviso de stock insuficiente al cotizar",
        groups="base.group_system",
        default=False,
        help="Publica una nota en el chatter de la cotización (borrador) cuando un producto "
        "almacenable no tiene existencia disponible suficiente.",
    )
    workshop_task_inactivity_days = fields.Integer(
        string="Días de inactividad de tareas para alerta",
        groups="base.group_system",
        default=3,
        help="Días sin actualización en tareas sin línea de venta antes de crear una actividad "
        "de seguimiento para el gerente del proyecto.",
    )
    workshop_task_inactivity_cutoff = fields.Datetime(
        string="Fecha de corte para alertas de tareas",
        groups="base.group_system",
        help="Opcional: solo se alertarán tareas creadas después de esta fecha y hora "
        "para evitar alertas masivas sobre tareas históricas.",
    )
    workshop_auto_advance_project = fields.Boolean(
        string="Avance automático del proyecto al entregar tarea máster",
        groups="base.group_system",
        default=True,
        help="Mueve automáticamente el proyecto de la etapa origen a la etapa destino "
        "cuando la tarea máster alcanza la etapa de entrega.",
    )
    workshop_master_delivery_stage_name = fields.Char(
        string="Etapa entrega de tarea máster",
        groups="base.group_system",
        default="Entrega",
        help="Nombre exacto de la etapa de tarea que dispara el avance automático del proyecto.",
    )
    workshop_project_planning_stage_name = fields.Char(
        string="Etapa origen del proyecto",
        groups="base.group_system",
        default="Planeación",
        help="Nombre exacto de la etapa actual del proyecto requerida para el avance automático.",
    )
    workshop_project_costing_stage_name = fields.Char(
        string="Etapa destino del proyecto",
        groups="base.group_system",
        default="Costeo y revisión",
        help="Nombre exacto de la etapa destino del proyecto cuando la tarea máster llega a Entrega.",
    )
    workshop_sale_sequence_prefix = fields.Char(
        string="Prefijo secuencia de Ventas",
        groups="base.group_system",
        help="Prefijo de la secuencia de órdenes de venta para esta empresa (ej. TLR, D, BMT, DM, VS1).",
    )
    workshop_sale_sequence_padding = fields.Integer(
        string="Dígitos de secuencia de Ventas",
        groups="base.group_system",
        default=5,
    )
    workshop_sale_sequence_next = fields.Integer(
        string="Folio inicial de secuencia de Ventas",
        groups="base.group_system",
        default=1,
    )
    workshop_sale_sequence_id = fields.Many2one(
        "ir.sequence",
        string="Secuencia de Órdenes de Venta",
        groups="base.group_system",
        domain="[('code', '=', 'sale.order'), ('company_id', '=', id)]",
        copy=False,
    )
    workshop_stage_notify_ids = fields.One2many(
        "corpdiam.workshop.stage.notify",
        "company_id",
        string="Notificaciones por Etapa de Proyecto",
        groups="base.group_system",
    )

    @api.constrains("workshop_task_inactivity_days")
    def _check_workshop_task_inactivity_days(self):
        for company in self:
            if company.workshop_task_inactivity_days < 1:
                raise ValidationError(
                    _("Los días de inactividad de tareas para alerta deben ser al menos 1.")
                )

    @api.constrains("workshop_sale_sequence_padding", "workshop_sale_sequence_next")
    def _check_workshop_sequence_numbers(self):
        for company in self:
            if company.workshop_sale_sequence_padding < 1:
                raise ValidationError(
                    _("Los dígitos de secuencia de Ventas deben ser al menos 1.")
                )
            if company.workshop_sale_sequence_next < 1:
                raise ValidationError(
                    _("El folio inicial de secuencia de Ventas debe ser al menos 1.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies._workshop_update_inactivity_cron()
        return companies

    def write(self, vals):
        res = super().write(vals)
        if "workshop_flow_enabled" in vals:
            self._workshop_update_inactivity_cron()
        if {"workshop_flow_enabled", "workshop_sale_sequence_prefix", "workshop_sale_sequence_padding"} & vals.keys():
            for company in self.sudo():
                if company.workshop_flow_enabled and company.workshop_sale_sequence_prefix:
                    company._ensure_workshop_sale_sequence_record()
        return res

    def _workshop_update_inactivity_cron(self):
        cron = self.env.ref(
            "corpdiam_workshop_flow.ir_cron_workshop_task_inactivity",
            raise_if_not_found=False,
        )
        if cron:
            any_enabled = bool(
                self.sudo().search_count([("workshop_flow_enabled", "=", True)], limit=1)
            )
            if cron.sudo().active != any_enabled:
                cron.sudo().active = any_enabled

    def _get_workshop_partner(self):
        """Return configured workshop supplier partner or exact-name 'Taller' fallback."""
        self.ensure_one()
        company_su = self.sudo()
        if company_su.workshop_partner_id:
            return company_su.workshop_partner_id
        Partner = self.env["res.partner"].sudo()
        partner = Partner.search(
            [("name", "=", "Taller"), ("company_id", "=", self.id)],
            limit=1,
        )
        if not partner:
            partner = Partner.search(
                [("name", "=", "Taller"), ("company_id", "=", False)],
                limit=1,
            )
        if not partner:
            raise UserError(
                _(
                    "No se encontró el contacto 'Taller'. "
                    "Configura el Proveedor Taller en Ajustes o verifica el nombre exacto en Contactos."
                )
            )
        return partner

    def _ensure_workshop_sale_sequence_record(self):
        """Create or update the company-specific sale.order ir.sequence (Section 5.1.1)."""
        self.ensure_one()
        company_su = self.sudo()
        Sequence = self.env["ir.sequence"].sudo()
        seq = company_su.workshop_sale_sequence_id
        if seq and seq.company_id != self:
            seq = Sequence.browse()
        if not seq:
            seq = Sequence.search(
                [("code", "=", "sale.order"), ("company_id", "=", self.id)],
                limit=1,
            )
        prefix = company_su.workshop_sale_sequence_prefix or ""
        padding = company_su.workshop_sale_sequence_padding or 5
        number_next = company_su.workshop_sale_sequence_next or 1
        if seq:
            update_vals = {"padding": padding}
            if prefix:
                update_vals["prefix"] = prefix
            seq.write(update_vals)
        else:
            seq = Sequence.create({
                "name": f"Sales Order - {self.name}",
                "code": "sale.order",
                "implementation": "standard",
                "company_id": self.id,
                "prefix": prefix,
                "padding": padding,
                "number_increment": 1,
                "number_next": number_next,
            })
        if company_su.workshop_sale_sequence_id != seq:
            company_su.write({"workshop_sale_sequence_id": seq.id})
        return seq

    def action_ensure_workshop_sale_sequence(self):
        """Ensure company sale.order sequence exists and notify administrator."""
        sequences = self.env["ir.sequence"]
        for company in self:
            sequences |= company._ensure_workshop_sale_sequence_record()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Secuencia de Ventas lista"),
                "message": _("Se verificó la secuencia de órdenes de venta (%s) para %s.")
                % (", ".join(sequences.mapped("prefix") or ["-"]), ", ".join(self.mapped("name"))),
                "type": "success",
                "sticky": False,
            },
        }
