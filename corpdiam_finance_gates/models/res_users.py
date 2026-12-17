from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    finance_gates_role = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("user", "Usuario / Consulta (Ventas, Compras, Almacén)"),
            ("approver", "Finanzas / Aprobador"),
            ("manager", "Administrador de Compuertas Financieras"),
        ],
        string="Rol en Compuertas Financieras",
        compute="_compute_finance_gates_role",
        inverse="_inverse_finance_gates_role",
        help="Nivel de acceso del usuario en Compuertas Financieras y Aprobaciones.",
    )
    finance_gates_verify_receipts = fields.Boolean(
        string="Verificador de comprobantes de pago (5.6)",
        default=False,
        help="Si está activo, el usuario es agregado como seguidor y recibe actividad para verificar comprobantes de pago.",
    )
    finance_gates_notify_payments = fields.Boolean(
        string="Recibir avisos de pagos aplicados (Finanzas)",
        default=False,
        help="Si está activo, el usuario recibe menciones en el chatter cuando se aplican pagos a facturas de venta.",
    )
    finance_gates_realtime_alerts = fields.Boolean(
        string="Recibir alertas instantáneas en pantalla (Finanzas)",
        default=True,
        help="Si está activo y el usuario es aprobador, recibe notificaciones instantáneas en pantalla y en Conversaciones con botones de 1 clic.",
    )
    finance_gates_bypass_po_block = fields.Boolean(
        string="Excepción: confirmar OC sin autorización financiera",
        default=False,
        help="Permite a este usuario confirmar/aprobar órdenes de compra aunque Finanzas no haya autorizado la venta.",
    )
    finance_gates_bypass_delivery_block = fields.Boolean(
        string="Excepción: validar entregas sin autorización financiera",
        default=False,
        help="Permite a este usuario validar entregas de salida aunque Finanzas no haya autorizado la entrega.",
    )

    def _compute_finance_gates_role(self):
        grp_user = self.env.ref("corpdiam_finance_gates.group_finance_gates_user", raise_if_not_found=False)
        grp_app = self.env.ref("corpdiam_finance_gates.group_finance_gates_approver", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_finance_gates.group_finance_gates_manager", raise_if_not_found=False)
        for user in self:
            user_groups = user.sudo().group_ids
            if grp_mgr and grp_mgr in user_groups:
                user.finance_gates_role = "manager"
            elif grp_app and grp_app in user_groups:
                user.finance_gates_role = "approver"
            elif grp_user and grp_user in user_groups:
                user.finance_gates_role = "user"
            else:
                user.finance_gates_role = "none"

    def _inverse_finance_gates_role(self):
        grp_user = self.env.ref("corpdiam_finance_gates.group_finance_gates_user", raise_if_not_found=False)
        grp_app = self.env.ref("corpdiam_finance_gates.group_finance_gates_approver", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_finance_gates.group_finance_gates_manager", raise_if_not_found=False)
        all_grps = self.env["res.groups"]
        for grp in (grp_user, grp_app, grp_mgr):
            if grp:
                all_grps |= grp
        role_map = {
            "user": grp_user,
            "approver": grp_app,
            "manager": grp_mgr,
        }
        for user in self:
            commands = [(3, g.id) for g in all_grps]
            target_grp = role_map.get(user.finance_gates_role)
            if target_grp:
                commands.append((4, target_grp.id))
            if commands:
                user.sudo().write({"group_ids": commands})
