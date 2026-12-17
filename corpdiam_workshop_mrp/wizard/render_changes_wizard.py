# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import fields, models


class FolioRenderChangesWizard(models.TransientModel):
    _name = 'folio.render.changes.wizard'
    _description = 'Cambios que pide el cliente al render'

    render_id = fields.Many2one('folio.render', required=True, readonly=True, ondelete='cascade')
    comment = fields.Text(string='¿Qué cambios pide el cliente?', required=True)

    def action_apply(self):
        self.ensure_one()
        self.render_id._client_changes(self.comment)
        return {'type': 'ir.actions.act_window_close'}
