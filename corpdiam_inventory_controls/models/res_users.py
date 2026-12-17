from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    inventory_controls_role = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("user", "Operador Inventario/Entregas"),
            ("manager", "Administrador de Controles"),
        ],
        string="Rol en Controles de Inventario",
        compute="_compute_inventory_controls_role",
        inverse="_inverse_inventory_controls_role",
        help="Nivel de acceso del usuario para controles de entrega, consignación y configuración de inventario.",
    )

    def _compute_inventory_controls_role(self):
        grp_user = self.env.ref(
            "corpdiam_inventory_controls.group_inventory_controls_user",
            raise_if_not_found=False,
        )
        grp_mgr = self.env.ref(
            "corpdiam_inventory_controls.group_inventory_controls_manager",
            raise_if_not_found=False,
        )
        for user in self:
            user_groups = user.sudo().group_ids
            if grp_mgr and grp_mgr in user_groups:
                user.inventory_controls_role = "manager"
            elif grp_user and grp_user in user_groups:
                user.inventory_controls_role = "user"
            else:
                user.inventory_controls_role = "none"

    def _inverse_inventory_controls_role(self):
        grp_user = self.env.ref(
            "corpdiam_inventory_controls.group_inventory_controls_user",
            raise_if_not_found=False,
        )
        grp_mgr = self.env.ref(
            "corpdiam_inventory_controls.group_inventory_controls_manager",
            raise_if_not_found=False,
        )
        all_grps = self.env["res.groups"]
        for grp in (grp_user, grp_mgr):
            if grp:
                all_grps |= grp
        role_map = {
            "user": grp_user,
            "manager": grp_mgr,
        }
        for user in self:
            commands = [(3, grp.id) for grp in all_grps]
            target_grp = role_map.get(user.inventory_controls_role)
            if target_grp:
                commands.append((4, target_grp.id))
            if commands:
                user.sudo().write({"group_ids": commands})
