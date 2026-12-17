# Desarrollado por Carolina Ruiz (Corpdiam).
"""Disponibilidad de Taller para la vendedora: un vistazo por día, sin el calendario detallado.

Cada día que el cliente podría pedir la pieza sale en un color:
- gris: no se puede en tiempo normal (Taller lleno ese día, antes del tiempo normal → exprés, o domingo);
- amarillo: se está llenando;
- normal: hay cupo.
Solo colores: la vendedora no ve folios ni cuántas piezas hay (los tiempos reales no se le muestran).
"""
from datetime import timedelta

from odoo import _, api, fields, models

from odoo.addons.corpdiam_workshop_quote.models.workshop_rules import (
    SUNDAY, business_days_until, express_limit, skip_sunday)

from .res_users import GROUP_PLANNER

PREVIEW_DAYS = 42          # seis semanas a la vista
FILLING_SHARE = 0.6        # desde el 60 % del cupo, «se está llenando»


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    @api.model
    def _workshop_availability(self, company, kind, piece_type, days=PREVIEW_DAYS):
        """Lista de días desde mañana: {'date', 'status', 'label'}. status: closed, express, full,
        filling, free. El cupo se cuenta como lo cuenta Taller: por la meta interna (la fecha que
        pide el cliente menos el colchón de la empresa que vende)."""
        taller = self.env['res.company']._workshop_calendar_company()
        if not taller.workshop_calendar_enabled:
            return []
        company = (company or self.env.company).sudo()
        kind = kind or 'fabrication'
        today = fields.Date.context_today(self)
        first, last = today + timedelta(days=1), today + timedelta(days=days)
        buffer = company.workshop_buffer_days or 0
        targets = {}
        for offset in range(days):
            day = first + timedelta(days=offset)
            target = max(skip_sunday(day - timedelta(days=buffer), company), today)
            targets[day] = target
        load = dict(self.sudo()._read_group(
            [('stage_id.is_final', '=', False), ('work_kind', '=', kind),
             ('planned_date_end', '>=', today), ('planned_date_end', '<=', last)],
            ['planned_date_end:day'], ['__count']))
        load = {fields.Date.to_date(day): count for day, count in load.items()}
        cap = taller.workshop_cap_service if kind == 'service' else taller.workshop_cap_fabrication
        limit = express_limit(company, piece_type) if kind == 'fabrication' else 0
        result = []
        for day, target in targets.items():
            count = load.get(target, 0)
            if day.weekday() == SUNDAY:
                status, label = 'closed', _('Domingo')
            elif limit and business_days_until(today, day) < limit:
                status, label = 'express', _('Antes del tiempo normal: solo exprés')
            elif count >= cap:
                status, label = 'full', _('Taller lleno: solo exprés negociado')
            elif count >= max(1, round(cap * FILLING_SHARE)):
                status, label = 'filling', _('Se está llenando')
            else:
                status, label = 'free', _('Hay cupo')
            result.append({'date': fields.Date.to_string(day), 'status': status, 'label': label})
        return result


class WorkshopFabricationWizard(models.TransientModel):
    _inherit = 'workshop.fabrication.wizard'

    availability = fields.Json(string='Disponibilidad de Taller', compute='_compute_availability')

    @api.depends('kind', 'product_tmpl_id', 'company_id')
    def _compute_availability(self):
        Folio = self.env['folio.folio']
        for wizard in self:
            wizard.availability = Folio._workshop_availability(
                wizard.company_id, wizard.kind, wizard.piece_type) if wizard.product_tmpl_id else []


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    def _entry_partners(self):
        """Planeación (Anahí) también recibe el aviso de piezas por autorizar entrada."""
        planners = self.env.ref(GROUP_PLANNER).sudo().user_ids.filtered(lambda u: u.active and not u.share)
        return super()._entry_partners() | planners.partner_id
