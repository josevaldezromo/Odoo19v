# Desarrollado por Carolina Ruiz (Corpdiam).
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.corpdiam_workshop_quote.models.workshop_rules import skip_sunday

PLAN_FIELDS = ('planned_date_start', 'planned_date_end')
UNPLANNED_LIMIT = 150


# Marcas de la columna A (corpdiam_folio): clase de color y texto.
CALENDAR_MARKS = (('mark_semiprecious', 'o_folio_mark_semi', 'Semipreciosa'),
                  ('mark_external', 'o_folio_mark_ext', 'Pieza externa'),
                  ('mark_gold_delivery', 'o_folio_mark_gold', 'Oro a entregar'),
                  ('mark_engraving', 'o_folio_mark_engr', 'Grabado'))

class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    planned_by_id = fields.Many2one('res.users', string='Planeó', readonly=True, copy=False)
    plan_fixed = fields.Boolean(string='Planeación fija', readonly=True, copy=False,
                                help='La meta interna la puso la jefa de producción: los demás no la mueven.')
    work_slot_ids = fields.One2many('folio.work.slot', 'folio_id', string='Plan por joyero')
    work_category_id = fields.Many2one(
        'folio.work.category', string='Tipo de trabajo', compute='_compute_work_category_id', store=True,
        readonly=False, tracking=True, index=True,
        help='Anillo, Argolla, Churumbela, Joyería, Servicio, Garantía… Sale solo del tipo de pieza; se puede cambiar.')
    calendar_note = fields.Char(string='Observaciones', tracking=True,
                                help='Nota corta que se ve en el calendario de entregas.')

    @api.depends('tag_ids', 'work_kind', 'description')
    def _compute_work_category_id(self):
        Category = self.env['folio.work.category'].sudo()
        for folio in self:
            if folio.work_category_id and folio.work_category_id.kind == folio.work_kind \
                    and not folio.work_category_id.piece_tags:
                continue   # elegido a mano (Garantía, Inventario, Chequeo de oro…): no se pisa
            folio.work_category_id = Category._for_folio(folio) or folio.work_category_id

    # ------------------------------------------------------------------ reglas
    @api.model
    def _calendar_company(self):
        return self.env['res.company']._workshop_calendar_company()

    @api.model
    def _day_load(self, day, kind, exclude_ids=()):
        domain = [('planned_date_end', '=', day), ('work_kind', '=', kind), ('stage_id.is_final', '=', False)]
        if exclude_ids:
            domain.append(('id', 'not in', list(exclude_ids)))
        return self.sudo().search_count(domain)

    @api.model
    def _day_cap(self, kind):
        company = self._calendar_company()
        return company.workshop_cap_service if kind == 'service' else company.workshop_cap_fabrication

    def _check_plan_change(self, vals):
        """Quien no planea no mueve lo que fijó la jefa de producción, y solo llena días con cupo
        (o con una pieza exprés, ya negociada con Taller)."""
        if self.env.su or not self._calendar_company().workshop_calendar_enabled:
            return
        if self.env.user._is_workshop_planner():
            return
        for folio in self:
            changes = [f for f in PLAN_FIELDS if f in vals and fields.Date.to_date(vals[f]) != folio[f]]
            if changes and folio.plan_fixed:
                raise UserError(_('La meta interna del folio %(code)s la fijó %(who)s (planeación): no la puedes '
                                  'mover. Pídele el cambio.', code=folio.code,
                                  who=folio.planned_by_id.name or _('la jefa de producción')))
        day = fields.Date.to_date(vals.get('planned_date_end'))
        if not day:
            return
        moving = self.filtered(lambda f: f.planned_date_end != day)
        for kind in set(moving.mapped('work_kind')):
            group = moving.filtered(lambda f: f.work_kind == kind)
            if all(group.mapped('is_express')):
                continue
            load, cap = self._day_load(day, kind, group.ids), self._day_cap(kind)
            if load + len(group) > cap:
                label = _('servicios') if kind == 'service' else _('fabricaciones')
                raise UserError(_('El %(day)s ya tiene %(load)s de %(cap)s %(label)s (tope del día). Elige otro día, '
                                  'o márcala exprés y negócialo con planeación.',
                                  day=day.strftime('%d/%m'), load=load, cap=cap, label=label))

    def write(self, vals):
        if any(f in vals for f in PLAN_FIELDS):
            self._check_plan_change(vals)
            if 'planned_date_end' in vals and 'planned_by_id' not in vals:
                user = self.env.user
                vals = dict(vals, planned_by_id=user.id if vals['planned_date_end'] else False,
                            plan_fixed=bool(vals['planned_date_end']) and user._is_workshop_planner())
        return super().write(vals)

    # ------------------------------------------------------------------ calendario (RPC)
    def _calendar_item(self, is_planner):
        self.ensure_one()
        workshop = self.workshop_id
        return {
            'id': self.id,
            'code': self.code,
            'piece': self.piece_type or '',
            'kind': self.work_kind,
            'express': self.is_express,
            'state': self.schedule_state or '',
            'target': fields.Date.to_string(self.planned_date_end) if self.planned_date_end else False,
            'commitment': fields.Date.to_string(self.commitment_date) if self.commitment_date else False,
            'workshop': workshop.code or '',
            'workshop_name': workshop.name or '',
            'color': workshop.color or 0,
            'stage': self.stage_id.name or '',
            'seller': self.seller_id.name or '',
            'fixed': bool(self.plan_fixed and not is_planner),
            'ws_color': workshop.calendar_color or '',
            'category': self.work_category_id.name or '',
            'category_code': self.work_category_id.code or '',
            'category_color': self.work_category_id.color or '',
            'note': self.calendar_note or '',
            'marks': [{'cls': cls, 'label': label} for field, cls, label in CALENDAR_MARKS
                      if self.marks_enabled and self[field]],
            'client_date': fields.Date.to_string(self.client_date) if self.client_date else False,
        }

    @api.model
    def calendar_data(self, start, end, workshop_id=False, kind=False, date_field='target', category_id=False):
        start, end = fields.Date.to_date(start), fields.Date.to_date(end)
        user = self.env.user
        is_planner = user._is_workshop_planner()
        company = self._calendar_company()
        open_domain = [('stage_id.is_final', '=', False)]
        filters = []
        if workshop_id:
            filters.append(('workshop_id', '=', workshop_id))
        if kind:
            filters.append(('work_kind', '=', kind))
        if category_id:
            filters.append(('work_category_id', '=', category_id))
        # Entregas (calendario de Karen): por fecha compromiso. Planeación: por meta interna.
        day_field = 'commitment_date' if date_field == 'commitment' else 'planned_date_end'

        # Cupo: siempre de todo Taller (sin filtros), por meta interna.
        load = {}
        for day, wkind, count in self.sudo()._read_group(
                open_domain + [(day_field, '>=', start), (day_field, '<=', end)],
                ['%s:day' % day_field, 'work_kind'], ['__count']):
            load.setdefault(fields.Date.to_string(day), {})[wkind] = count

        items = self.search(open_domain + filters + [
            '|', '&', ('planned_date_end', '>=', start), ('planned_date_end', '<=', end),
            '&', ('commitment_date', '>=', start), ('commitment_date', '<=', end)],
            order='is_express desc, commitment_date asc, id asc')
        unplanned = self.search(open_domain + filters + [(day_field, '=', False)],
                                order='is_express desc, commitment_date asc, id asc', limit=UNPLANNED_LIMIT)
        to_assign = self.search(open_domain + filters + [('planned_date_end', '!=', False),
                                                         ('planned_date_end', '<=', end + timedelta(days=14))],
                                order='is_express desc, planned_date_end asc, id asc', limit=UNPLANNED_LIMIT)
        jeweler_group = self.env.ref('corpdiam_workshop_jeweler.group_workshop_jeweler')
        jewelers = self.env['res.users'].sudo().search([('all_group_ids', 'in', jeweler_group.ids)], order='name')
        slots = self.env['folio.work.slot'].search([('date', '>=', start), ('date', '<=', end)])
        workshops = self.env['folio.workshop'].search([])
        return {
            'enabled': company.workshop_calendar_enabled,
            'is_planner': is_planner,
            'today': fields.Date.to_string(fields.Date.context_today(self)),
            'caps': {'fabrication': company.workshop_cap_fabrication, 'service': company.workshop_cap_service,
                     'saturated': company.workshop_cap_saturated},
            'load': load,
            'items': [f._calendar_item(is_planner) for f in items],
            'unplanned': [f._calendar_item(is_planner) for f in unplanned],
            'unplanned_more': self.search_count(open_domain + filters + [(day_field, '=', False)])
            > UNPLANNED_LIMIT,
            'to_assign': [f._calendar_item(is_planner) for f in to_assign],
            'jewelers': [{'id': j.id, 'name': j.name, 'cap': j.workshop_daily_pieces} for j in jewelers],
            'slots': [{'id': s.id, 'folio_id': s.folio_id.id, 'code': s.folio_id.code, 'date': fields.Date.to_string(s.date),
                       'jeweler_id': s.jeweler_id.id, 'express': s.folio_id.is_express,
                       'piece': s.folio_id.piece_type or '', 'color': s.folio_id.workshop_id.color or 0,
                       'fixed': bool(s.by_planner and not is_planner)} for s in slots],
            'workshops': [{'id': w.id, 'code': w.code, 'name': w.name, 'color': w.color or 0,
                           'hex': w.calendar_color or ''} for w in workshops],
            'categories': [{'id': c.id, 'name': c.name, 'code': c.code or '', 'hex': c.color or '', 'kind': c.kind}
                           for c in self.env['folio.work.category'].search([])],
        }

    @api.model
    def calendar_plan(self, folio_id, day):
        """Arrastrar una pieza a un día: ese día es su meta interna."""
        folio = self.browse(folio_id)
        day = fields.Date.to_date(day) if day else False
        if not day:
            if not self.env.user._is_workshop_planner():
                raise UserError(_('Solo planeación regresa una pieza a «Sin planear».'))
            folio.write({'planned_date_end': False})
            return True
        if folio.commitment_date and day > folio.commitment_date:
            raise UserError(_('El %(day)s queda después de la fecha compromiso del folio %(code)s (%(commit)s).',
                              day=day.strftime('%d/%m'), code=folio.code,
                              commit=folio.commitment_date.strftime('%d/%m')))
        vals = {'planned_date_end': day}
        if not folio.planned_date_start or folio.planned_date_start > day:
            vals['planned_date_start'] = min(day, fields.Date.context_today(self))
        folio.write(vals)
        return True

    @api.model
    def calendar_set_commitment(self, folio_id, day):
        """Calendario de entregas: cambiar la fecha compromiso (la que se le da a la vendedora). La meta
        interna se recorre con el colchón, salvo que la haya fijado planeación."""
        folio = self.browse(folio_id)
        if not folio._is_folio_taller():
            raise UserError(_('Las fechas de entrega las pone Taller.'))
        day = fields.Date.to_date(day) if day else False
        vals = {'commitment_date': day}
        if day and not folio.plan_fixed:
            company = self.env['res.company']._workshop_calendar_company()
            target = skip_sunday(day - timedelta(days=company.workshop_buffer_days), company)
            today = fields.Date.context_today(self)
            vals['planned_date_end'] = max(min(target, day), min(today, day))
            if folio.planned_date_start and folio.planned_date_start > vals['planned_date_end']:
                vals['planned_date_start'] = vals['planned_date_end']
        elif day and folio.planned_date_end and folio.planned_date_end > day:
            raise UserError(_('La meta interna del folio %(code)s (%(target)s) la fijó planeación y quedaría después '
                              'de la nueva entrega. Pide el cambio a planeación.', code=folio.code,
                              target=folio.planned_date_end.strftime('%d/%m')))
        folio.write(vals)
        return True

    @api.model
    def calendar_set_note(self, folio_id, note):
        folio = self.browse(folio_id)
        if not folio._is_folio_taller():
            raise UserError(_('Las observaciones del calendario las escribe Taller.'))
        folio.write({'calendar_note': (note or '').strip() or False})
        return True
