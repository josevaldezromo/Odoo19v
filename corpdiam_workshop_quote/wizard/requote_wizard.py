# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command

from .fabrication_wizard import client_specs


class WorkshopRequoteWizard(models.TransientModel):
    """«↻ Recotizar» (minuta con la Dra., 18-dic): la vendedora toma una cotización anterior, se haya
    vendido o no, y la pide de nuevo a Taller con la misma pieza, opciones, descripción y fotos.
    Taller la ve como recotización y puede partir de su hoja anterior (con el oro de hoy)."""
    _name = 'workshop.requote.wizard'
    _description = 'Recotizar una pieza con Taller'

    order_id = fields.Many2one('sale.order', string='Cotización', ondelete='cascade',
                               help='Vacío: se crea una cotización nueva para la misma clienta.')
    company_id = fields.Many2one('res.company', compute='_compute_company_id')
    base_request_id = fields.Many2one(
        'workshop.quote.request', string='Cotización anterior', required=True,
        domain="[('requested_date', '!=', False), ('entry_type', '=', 'quote'), ('company_id', '=', company_id)]",
        help='Busca por número (DIDIAMANT-85), por la venta o por la pieza.')
    base_image = fields.Image(related='base_request_id.cover_image')
    base_product = fields.Many2one(related='base_request_id.product_tmpl_id', string='Pieza')
    base_specs = fields.Text(related='base_request_id.specs')
    base_notes = fields.Text(related='base_request_id.notes')
    base_currency_id = fields.Many2one(related='base_request_id.currency_id')
    base_price = fields.Monetary(related='base_request_id.workshop_price', string='Precio de Taller de entonces',
                                 currency_field='base_currency_id')
    base_date = fields.Datetime(related='base_request_id.quoted_date', string='Cotizada el')
    base_status = fields.Selection(related='base_request_id.quote_status')
    changes = fields.Text(string='¿Qué cambia?',
                          help='Opcional: lo que la clienta quiere distinto esta vez. Se agrega a la descripción.')

    @api.depends('order_id', 'base_request_id')
    def _compute_company_id(self):
        for wizard in self:
            wizard.company_id = wizard.order_id.company_id or wizard.base_request_id.company_id or self.env.company

    def action_requote(self):
        self.ensure_one()
        base = self.base_request_id
        order = self.order_id or base._requote_new_order()
        request = base._requote_into(order, self.changes)
        if request._get_capture_missing():
            return request.action_open_capture()
        request.action_send_to_workshop()
        return order._requote_open_action() if not self.order_id else {'type': 'ir.actions.act_window_close'}


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    base_request_id = fields.Many2one('workshop.quote.request', string='Recotización de', readonly=True,
                                      copy=False, index=True, help='La cotización anterior de la que salió esta.')
    base_quote_label = fields.Char(string='Cotización anterior', compute='_compute_base_quote_label')

    @api.depends('base_request_id')
    def _compute_base_quote_label(self):
        for request in self:
            base = request.base_request_id.sudo()
            if not base:
                request.base_quote_label = False
                continue
            parts = [base.display_name]
            if base.quoted_date:
                parts.append(_('cotizada el %s', fields.Date.to_string(fields.Date.context_today(request, base.quoted_date))))
            if base.workshop_price and request._is_pricer():
                parts.append(base._format_price())
            parts.append(dict(base._fields['quote_status'].selection).get(base.quote_status) or '')
            request.base_quote_label = ' · '.join(filter(None, parts))

    def _requote_new_order(self):
        """La clienta regresa: cotización nueva con sus datos, a nombre de quien recotiza."""
        self.ensure_one()
        old = self.sale_order_id
        values = {'partner_id': old.partner_id.id, 'company_id': old.company_id.id, 'user_id': self.env.user.id}
        if 'desk_order_type' in old._fields:
            values['desk_order_type'] = 'fabrication'
        return self.env['sale.order'].with_company(old.company_id).create(values)

    def _requote_into(self, order, changes=False):
        """Copia la pieza a la cotización: misma variante, opciones, descripción y fotos; sin precio."""
        self.ensure_one()
        if order.state not in ('draft', 'sent'):
            raise UserError(_('Solo se agregan piezas a una cotización que no se ha confirmado.'))
        old_line = self.sudo().sale_line_id
        notes = (self.notes or '').strip()
        if changes and changes.strip():
            notes = '%s\n\n%s %s' % (notes, _('Cambios:'), changes.strip()) if notes else changes.strip()
        sale_line = self.env['sale.order.line'].create({
            'order_id': order.id,
            'product_id': old_line.product_id.id,
            'product_uom_qty': 1,
            'product_no_variant_attribute_value_ids': [Command.set(old_line.product_no_variant_attribute_value_ids.ids)],
            'product_custom_attribute_value_ids': [
                Command.create({'custom_product_template_attribute_value_id': c.custom_product_template_attribute_value_id.id,
                                'custom_value': c.custom_value}) for c in old_line.product_custom_attribute_value_ids],
            'price_unit': 0,
        })
        client = client_specs(self.specs) if self.specs else sale_line.name
        sale_line.name = '%s\n\n%s' % (client, notes) if notes else client
        photos = self.env['ir.attachment']
        for photo in self.sudo().photo_ids.sorted('id'):
            photos |= photo.copy({'res_model': self._name, 'res_id': 0, 'res_field': False})
        engraving = {}
        if self.engraving_text:
            def copies(attachments):
                return [Command.set([a.copy({'res_model': self._name, 'res_id': 0, 'res_field': False}).id
                                     for a in attachments.sudo().sorted('id')])]
            engraving = {'engraving_text': self.engraving_text, 'engraving_font_id': self.engraving_font_id.id,
                         'engraving_file_ids': copies(self.engraving_file_ids),
                         'engraving_reference_ids': copies(self.engraving_reference_ids)}
        request = self.create({
            'sale_line_id': sale_line.id,
            'specs': self.specs,
            'notes': notes,
            'photo_ids': [Command.set(photos.ids)],
            'entry_type': 'quote',
            'base_request_id': self.id,
            **engraving,
        })
        order.sudo().message_post(body=_('Se recotiza %(piece)s a partir de la cotización %(base)s.',
                                         piece=self.product_tmpl_id.sudo().name, base=self.display_name))
        return request

    def action_open_requote(self):
        """Desde «Mis piezas» o la solicitud: recotizar esta pieza en una cotización nueva."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Recotizar con Taller'),
            'res_model': 'workshop.requote.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_base_request_id': self.id},
        }

    # ------------------------------------------------------------------ Taller
    def _copy_base_price_values(self):
        """Lo que se copia de la hoja anterior (los módulos de la hoja agregan sus campos)."""
        self.ensure_one()
        base = self.base_request_id.sudo()
        return {
            'labor_cost': base.labor_cost,
            'profit_percent': base.profit_percent,
            'cost_line_ids': [Command.clear()] + [
                Command.create({'phase': 'quote', 'sequence': l.sequence, 'kind': l.kind, 'description': l.description,
                                'quantity': l.quantity, 'uom': l.uom, 'unit_cost': l.unit_cost,
                                'waste_percent': l.waste_percent, 'supplied_by_company': l.supplied_by_company})
                for l in base.cost_line_ids.filtered(lambda l: l.phase == 'quote')],
        }

    def action_copy_base_price(self):
        """Taller parte de la cotización anterior: mismos gramos, renglones y utilidad; el oro, al precio de hoy."""
        self.ensure_one()
        if not self._is_pricer():
            raise UserError(_('Solo Taller copia la cotización anterior.'))
        if not self.base_request_id:
            raise UserError(_('Esta solicitud no es una recotización.'))
        if self.state not in ('requested', 'quoted'):
            raise UserError(_('Solo se cotiza una solicitud que está «Por cotizar» o «Cotizada».'))
        self.write(self._copy_base_price_values())
        self.message_post(body=_('Se partió de la cotización anterior %s; revisa el precio del oro de hoy antes de enviar.',
                                 self.base_request_id.sudo().display_name))
        return True

    def action_open_base_request(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.base_request_id.id,
                'view_mode': 'form', 'target': 'current'}


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_open_requote(self):
        self.ensure_one()
        self._check_workshop_quote_enabled()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Recotizar con Taller'),
            'res_model': 'workshop.requote.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_order_id': self.id},
        }

    def _requote_open_action(self):
        """Abre la cotización nueva: en «Mis ventas» si está instalado, si no en Ventas."""
        self.ensure_one()
        if self.env.ref('corpdiam_sales_desk.sale_order_action_desk', raise_if_not_found=False):
            action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sale_order_action_desk')
            action.update({'res_id': self.id, 'view_mode': 'form',
                           'views': [(v, m) for v, m in action.get('views', []) if m == 'form'] or [(False, 'form')]})
            return action
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.id,
                'view_mode': 'form', 'target': 'current'}
