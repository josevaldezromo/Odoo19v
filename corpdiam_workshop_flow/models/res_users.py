from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    workshop_flow_role = fields.Selection(
        [
            ("none", "Sin acceso"),
            ("requester", "Solicitante Taller (SdC Taller)"),
            ("manager", "Administrador Taller"),
        ],
        string="Rol en Flujo Taller",
        compute="_compute_workshop_flow_role",
        inverse="_inverse_workshop_flow_role",
        help="Nivel de acceso del usuario para el botón SdC Taller y configuración del Flujo Taller.",
    )

    def _compute_workshop_flow_role(self):
        grp_req = self.env.ref("corpdiam_workshop_flow.group_workshop_requester", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_workshop_flow.group_workshop_manager", raise_if_not_found=False)
        for user in self:
            user_groups = user.sudo().group_ids
            if grp_mgr and grp_mgr in user_groups:
                user.workshop_flow_role = "manager"
            elif grp_req and grp_req in user_groups:
                user.workshop_flow_role = "requester"
            else:
                user.workshop_flow_role = "none"

    def _inverse_workshop_flow_role(self):
        grp_req = self.env.ref("corpdiam_workshop_flow.group_workshop_requester", raise_if_not_found=False)
        grp_mgr = self.env.ref("corpdiam_workshop_flow.group_workshop_manager", raise_if_not_found=False)
        all_grps = self.env["res.groups"]
        for grp in (grp_req, grp_mgr):
            if grp:
                all_grps |= grp
        role_map = {
            "requester": grp_req,
            "manager": grp_mgr,
        }
        for user in self:
            commands = [(3, grp.id) for grp in all_grps]
            target_grp = role_map.get(user.workshop_flow_role)
            if target_grp:
                commands.append((4, target_grp.id))
            if commands:
                user.sudo().write({"group_ids": commands})
