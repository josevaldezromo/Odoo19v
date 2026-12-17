# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import SUPERUSER_ID, _, fields, models
from odoo.exceptions import UserError


class MrpWorkcenter(models.Model):
    _inherit = 'mrp.workcenter'

    workshop_signer_ids = fields.Many2many(
        'res.users', 'mrp_workcenter_workshop_signer_rel', 'workcenter_id', 'user_id', string='Firman este check',
        help='Solo estas personas pueden terminar la estación (por ejemplo, la Dra. en «Check Dra»). '
             'Vacío: cualquiera de Taller.')
    workshop_requires_costing = fields.Boolean(
        string='Pide el costeo listo',
        help='No se termina la estación hasta que la venta de Taller tenga el costeo (por ejemplo, «Check Admin»).')


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    workshop_rework_check_id = fields.Many2one(
        'mrp.workcenter', string='Lo regresó', readonly=True, copy=False,
        help='El check de calidad que no pasó y mandó la pieza a este retrabajo.')

    def _workshop_check_finish(self):
        super()._workshop_check_finish()
        user = self.env.user
        for workorder in self.filtered('folio_id'):
            center = workorder.workcenter_id
            signers = center.workshop_signer_ids
            if signers and user not in signers and self.env.uid != SUPERUSER_ID:
                raise UserError(_('«%(station)s» lo firma: %(who)s.', station=center.name,
                                  who=', '.join(signers.mapped('name'))))
            if center.workshop_requires_costing and workorder.company_id.workshop_costing_enabled:
                request = workorder.folio_id._workshop_request()
                if request and request._workshop_needs_costing() and not request.costing_date:
                    raise UserError(_('Antes de «%(station)s», calcula el costeo del folio %(code)s '
                                      '(botón «Costeo» en la ficha del folio).',
                                      station=center.name, code=workorder.folio_id.code))

    def button_finish(self):
        signed = self.filtered(lambda w: w.folio_id and w.station_kind == 'quality')
        res = super().button_finish()
        for workorder in signed:
            folio = workorder.folio_id.sudo()
            folio.message_post(body=_('✔ %(station)s: firmó %(user)s.', station=workorder.workcenter_id.name,
                                      user=self.env.user.name), author_id=self.env.user.partner_id.id)
            # Pasó Calidad: la pieza ya está hecha, se arma el costeo (Taller lo revisa y ajusta).
            request = folio._workshop_request()
            if (request and workorder.company_id.workshop_costing_enabled and not request.costing_date
                    and request.state == 'accepted' and request._workshop_needs_costing()):
                request._workshop_compute_costing()
        self.production_id.folio_id._workshop_notify_checks(
            done_feedback=_('Firmado por %s.', self.env.user.name))
        return res
