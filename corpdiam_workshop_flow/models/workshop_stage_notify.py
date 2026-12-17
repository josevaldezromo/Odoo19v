from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class CorpdiamWorkshopStageNotify(models.Model):
    _name = "corpdiam.workshop.stage.notify"
    _description = "Notificación por Etapa de Proyecto de Taller"
    _order = "company_id, sequence, id"

    name = fields.Char(
        string="Descripción",
        compute="_compute_name",
        store=True,
    )
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    stage_id = fields.Many2one(
        "project.project.stage",
        string="Etapa de Proyecto",
        required=True,
        ondelete="cascade",
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
    )
    user_id = fields.Many2one(
        "res.users",
        string="Usuario Responsable",
        required=True,
        ondelete="restrict",
        domain="[('share', '=', False), ('company_ids', 'in', [company_id])]",
    )
    mail_template_id = fields.Many2one(
        "mail.template",
        string="Plantilla de Correo",
        ondelete="set null",
        domain="[('model', '=', 'project.project')]",
        help="Opcional: si se selecciona, envía un correo al usuario responsable usando esta plantilla al entrar el proyecto en la etapa.",
    )
    create_activity = fields.Boolean(
        string="Crear Actividad",
        default=True,
    )
    activity_summary = fields.Char(
        string="Título de Actividad",
        help="Opcional; si se deja vacío usará 'Nuevo Registro en la Etapa <etapa>'.",
    )
    activity_note = fields.Html(
        string="Nota de Actividad",
    )
    activity_deadline_days = fields.Integer(
        string="Vence en (días)",
        default=0,
    )
    send_email = fields.Boolean(
        string="Enviar Correo",
        default=True,
    )

    @api.depends("stage_id.name", "user_id.name", "company_id.name")
    def _compute_name(self):
        for rec in self:
            stage_name = rec.stage_id.name or _("Sin etapa")
            user_name = rec.user_id.name or _("Sin usuario")
            rec.name = f"{stage_name} → {user_name}"

    @api.constrains("activity_deadline_days")
    def _check_activity_deadline_days(self):
        for rec in self:
            if rec.activity_deadline_days < 0:
                raise ValidationError(_("Los días de vencimiento de la actividad no pueden ser negativos."))

    @api.constrains("stage_id", "company_id")
    def _check_stage_company(self):
        for rec in self:
            if rec.stage_id.company_id and rec.stage_id.company_id != rec.company_id:
                raise ValidationError(
                    _("La etapa '%s' pertenece a la empresa '%s' y no coincide con '%s'.")
                    % (rec.stage_id.name, rec.stage_id.company_id.name, rec.company_id.name)
                )

    @api.constrains("user_id", "company_id")
    def _check_user_company(self):
        for rec in self:
            if rec.user_id.share:
                raise ValidationError(_("El usuario responsable debe ser un usuario interno."))
            if rec.company_id not in rec.user_id.company_ids:
                raise ValidationError(
                    _("El usuario '%s' no tiene acceso a la empresa '%s'.")
                    % (rec.user_id.name, rec.company_id.name)
                )
