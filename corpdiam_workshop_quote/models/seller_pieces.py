# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup, escape

from odoo import _, api, fields, models

# Lo que ve la vendedora (y le puede decir a su cliente), sin detalles internos de Taller.
SELLER_STEPS = [
    ('draft', 'Por enviar a Taller'),
    ('quote', 'Cotizando con Taller'),
    ('preparing', 'Preparando tu pieza'),
    ('design', 'En diseño'),
    ('production', 'En fabricación'),
    ('quality', 'Revisión de calidad'),
    ('ready', 'Lista para entregar'),
]
# Etapas del folio que cada quien puede mapear (Folios > Configuración > Etapas).
STAGE_STEPS = [step for step in SELLER_STEPS if step[0] in ('design', 'production', 'quality', 'ready')]


class FolioStage(models.Model):
    _inherit = 'folio.stage'

    seller_step = fields.Selection(
        STAGE_STEPS, string='Lo que ve la vendedora',
        help='Cómo se le muestra a la vendedora la pieza cuando el folio está en esta etapa '
             '(«Mis piezas»). Si está vacío: «En fabricación».')


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    seller_step = fields.Selection(SELLER_STEPS, string='Cómo va', compute='_compute_seller_step', store=True,
                                   group_expand='_read_group_seller_steps')
    seller_progress = fields.Integer(string='Avance', compute='_compute_seller_step', store=True)
    seller_timeline = fields.Html(string='Avance de la pieza', compute='_compute_seller_timeline', sanitize=False)
    customer_name = fields.Char(string='Cliente', compute='_compute_customer_name')
    last_update = fields.Datetime(related='folio_id.date_stage_update', string='Última actualización')
    is_archived_piece = fields.Boolean(string='En archivo', compute='_compute_seller_step', store=True,
                                       help='Pieza ya entregada: queda en el archivo de la vendedora (reentradas).')

    def _read_group_seller_steps(self, values, domain):
        return [key for key, _label in SELLER_STEPS]

    @api.depends('state', 'folio_id.stage_id', 'folio_id.stage_id.seller_step', 'folio_id.stage_id.is_final')
    def _compute_seller_step(self):
        keys = [key for key, _label in SELLER_STEPS]
        for request in self:
            stage = request.sudo().folio_id.stage_id
            if request.state == 'draft':
                step = 'draft'   # todavía no le llega a Taller (le falta algo o no se ha enviado)
            elif request.state in ('requested', 'quoted'):
                step = 'quote'
            elif request.state in ('material', 'won'):
                step = 'preparing'
            elif request.state in ('accepted', 'closed'):
                step = 'ready' if (stage.is_final or request.state == 'closed') else (stage.seller_step or 'production')
            else:
                step = False
            request.seller_step = step
            request.seller_progress = round((keys.index(step) + 1) * 100 / len(keys)) if step else 0
            request.is_archived_piece = request.state == 'closed'

    @api.depends('seller_step')
    def _compute_seller_timeline(self):
        """Línea de avance grande: hecho (verde), ahora (azul) y lo que falta (gris)."""
        # Los pasos salen del campo (no de SELLER_STEPS): otros módulos agregan pasos, como «Entregada».
        steps = self._fields['seller_step']._description_selection(self.env)
        keys = [key for key, _label in steps]
        for request in self:
            if request.seller_step not in keys:
                request.seller_timeline = False
                continue
            current = keys.index(request.seller_step)
            items = []
            for index, (_key, label) in enumerate(steps):
                # «Lista para entregar» y el último paso ya están hechos, no «en curso».
                if index < current or (index == current and (request.seller_step == 'ready' or index == len(keys) - 1)):
                    css, icon = 'text-success', 'fa-check-circle'
                elif index == current:
                    css, icon = 'text-primary fw-bold', 'fa-dot-circle-o'
                else:
                    css, icon = 'text-muted', 'fa-circle-o'
                items.append(Markup('<div class="o_seller_step %s"><i class="fa %s fa-2x" title="%s"></i>'
                                    '<div class="small mt-1">%s</div></div>') % (css, icon, escape(label), escape(label)))
            request.seller_timeline = Markup('<div class="o_seller_timeline d-flex justify-content-between text-center">%s</div>') % Markup('').join(items)

    @api.depends_context('uid')
    def _compute_customer_name(self):
        """El cliente solo lo ve quien vendió (o un gerente de Ventas); Taller no lo ve."""
        manager = self.env.user.has_group('sales_team.group_sale_manager') or self.env.user.has_group('base.group_system')
        for request in self:
            mine = request.user_id == self.env.user
            request.customer_name = request.sudo().sale_order_id.partner_id.name if (mine or manager) else False

    def action_open_my_piece(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
            'views': [(self.env.ref('corpdiam_workshop_quote.workshop_quote_request_view_form_seller').id, 'form')],
            'name': _('Mi pieza'),
        }
