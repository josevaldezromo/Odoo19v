# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, fields, models
from odoo.exceptions import UserError

# Datos de producción que registra Taller en cualquier folio (sin cambiar quién edita el resto del folio).
PRODUCTION_FIELDS = {'station_employee_id', 'gold_weight_delivered', 'gold_weight_cast', 'gold_weight_final',
                     'cast_tree_id', 'needs_render', 'weight_photo_cast', 'weight_photo_final'}
# Peso → su foto y su renglón en la bitácora.
WEIGHT_PHOTOS = {'gold_weight_cast': ('weight_photo_cast', 'cast'), 'gold_weight_final': ('weight_photo_final', 'final')}


class FolioFolio(models.Model):
    _inherit = 'folio.folio'

    production_id = fields.Many2one('mrp.production', string='Orden de fabricación', readonly=True, copy=False)
    workorder_ids = fields.One2many(related='production_id.workorder_ids', string='Estaciones')
    current_workorder_id = fields.Many2one('mrp.workorder', string='Estación actual',
                                           compute='_compute_current_workorder')
    current_station = fields.Char(string='Va en', compute='_compute_current_workorder')
    current_station_state = fields.Char(string='Estado de la estación', compute='_compute_current_workorder')
    station_employee_id = fields.Many2one('hr.employee', string='Joyero', compute='_compute_current_workorder',
                                          inverse='_inverse_station_employee', domain="[('company_id', '=', taller_company_id)]",
                                          help='Quién trabaja la pieza en la estación actual.')
    taller_company_id = fields.Many2one('res.company', compute='_compute_taller_company')
    needs_render = fields.Boolean(string='Lleva render', copy=False,
                                  help='La pieza se diseña en render y el cliente debe aprobar una versión antes de resina/casteo.')
    render_ids = fields.One2many('folio.render', 'folio_id', string='Renders')
    approved_render_id = fields.Many2one('folio.render', string='Render aprobado', readonly=True, copy=False)
    extra_render_count = fields.Integer(string='Renders adicionales (se cobran)', compute='_compute_render_counts')
    cast_tree_id = fields.Many2one('workshop.cast.tree', string='Árbol de casteo', copy=False, tracking=True)
    gold_weight_delivered = fields.Float(string='Oro entregado al joyero (g)', digits=(12, 3), copy=False, tracking=True)
    gold_weight_cast = fields.Float(string='Oro vaciado (g)', digits=(12, 3), copy=False, tracking=True)
    gold_weight_final = fields.Float(string='Peso final de la pieza (g)', digits=(12, 3), copy=False, tracking=True)
    weight_photo_cast = fields.Image(string='Foto del oro vaciado', max_width=1600, max_height=1600, copy=False,
                                     help='La báscula con el número de folio visible.')
    weight_photo_final = fields.Image(string='Foto del peso final', max_width=1600, max_height=1600, copy=False,
                                      help='La báscula con el número de folio visible.')
    weight_log_ids = fields.One2many('folio.weight.log', 'folio_id', string='Pesos registrados')
    weight_pending = fields.Selection([('cast', 'Oro vaciado'), ('final', 'Peso final')], string='Por pesar',
                                      compute='_compute_weight_pending', search='_search_weight_pending',
                                      help='Terminó casteo o fabricación y falta registrar el peso con la foto de la '
                                           'báscula (folio y sobre visibles). La siguiente estación espera.')
    planned_minutes = fields.Float(string='Minutos planeados', compute='_compute_minutes', digits=(12, 0))
    real_minutes = fields.Float(string='Minutos reales', compute='_compute_minutes', digits=(12, 0))

    def write(self, vals):
        if not self.env.su and vals and set(vals) <= PRODUCTION_FIELDS:
            if not self._is_workshop_side():
                raise UserError(_('Los datos de producción (joyero, pesos de oro, árbol, render) los registra Taller.'))
            res = super(FolioFolio, self.sudo()).write(vals)
        else:
            res = super().write(vals)
        self._log_weights(vals)
        return res

    def _weight_pending(self):
        """'cast' / 'final' si ya terminó esa estación y falta el peso (o su foto, si la empresa la pide)."""
        self.ensure_one()
        folio = self.sudo()
        production = folio.production_id
        if not production:
            return False
        done = set(production.workorder_ids.filtered(lambda w: w.state == 'done').mapped('station_kind'))
        need_photo = production.company_id.workshop_weight_photo_required
        for kind, station, weight, photo in (('cast', 'casting', 'gold_weight_cast', 'weight_photo_cast'),
                                              ('final', 'fabrication', 'gold_weight_final', 'weight_photo_final')):
            if station in done and (not folio[weight] or (need_photo and not folio[photo])):
                return kind
        return False

    @api.depends('gold_weight_cast', 'gold_weight_final', 'weight_photo_cast', 'weight_photo_final',
                 'production_id.workorder_ids.state')
    def _compute_weight_pending(self):
        for folio in self:
            folio.weight_pending = folio._weight_pending()

    def _search_weight_pending(self, operator, value):
        # Odoo 19 puede mandar «!= False» como «not in [False]»: se normaliza a un conjunto de valores.
        values = {value} if value is None or isinstance(value, (str, bool)) else set(value)
        candidates = self.sudo().search([('production_id', '!=', False), ('stage_id.is_final', '=', False)])
        states = {folio.id: folio._weight_pending() for folio in candidates}
        if operator in ('=', 'in'):
            ids = [fid for fid, state in states.items() if state in values]
            return [('id', 'in', ids)] if False not in values else [('id', 'not in', [f for f, st in states.items() if st])]
        if operator in ('!=', 'not in'):
            ids = [fid for fid, state in states.items() if state and state not in values]
            if False in values:
                return [('id', 'in', ids)]
            return [('id', 'not in', [f for f, st in states.items() if st in values])]
        raise UserError(_('Búsqueda no soportada.'))

    def action_register_weight(self):
        self.ensure_one()
        if not self._is_workshop_side():
            raise UserError(_('El peso lo registra Taller.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('Registrar peso · %s', self.code),
            'res_model': 'folio.weight.wizard', 'view_mode': 'form', 'target': 'new',
            'context': {'default_folio_id': self.id, 'default_kind': self._weight_pending() or 'final'},
        }

    def _log_weights(self, vals):
        """Cada peso o foto nueva queda en la bitácora con quién pesó (el usuario real, aunque se
        escriba con permisos de sistema)."""
        Log = self.env['folio.weight.log'].sudo()
        for weight_field, (photo_field, kind) in WEIGHT_PHOTOS.items():
            if weight_field not in vals and photo_field not in vals:
                continue
            for folio in self.sudo():
                if folio[weight_field] or folio[photo_field]:
                    Log.create({'folio_id': folio.id, 'kind': kind, 'weight': folio[weight_field],
                                'photo': folio[photo_field], 'user_id': self.env.uid})

    def _compute_taller_company(self):
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        for folio in self:
            folio.taller_company_id = taller

    @api.depends('production_id.workorder_ids.state', 'production_id.state')
    def _compute_current_workorder(self):
        for folio in self:
            current = folio.sudo()._workshop_current_workorder()
            folio.current_workorder_id = current
            folio.current_station_state = current.state if current else False
            folio.station_employee_id = current.employee_assigned_ids[:1] if current else False
            # La orden se lee con sudo: Taller y las vendedoras ven la estación sin permisos de Fabricación.
            production = folio.sudo().production_id
            if current:
                folio.current_station = current.workcenter_id.name
            elif production.state == 'done' or (production and production.workorder_ids
                                                and all(w.state in ('done', 'cancel') for w in production.workorder_ids)):
                folio.current_station = _('Terminada')
            else:
                folio.current_station = False

    def _inverse_station_employee(self):
        for folio in self:
            current = folio.sudo()._workshop_current_workorder()
            if current:
                current.employee_assigned_ids = folio.station_employee_id

    @api.depends('render_ids.is_extra')
    def _compute_render_counts(self):
        for folio in self:
            folio.extra_render_count = len(folio.render_ids.filtered('is_extra'))

    def _compute_minutes(self):
        for folio in self:
            workorders = folio.sudo().production_id.workorder_ids
            folio.planned_minutes = sum(workorders.mapped('duration_expected'))
            folio.real_minutes = sum(workorders.mapped('duration'))

    def _workshop_current_workorder(self):
        """La estación en curso; si no hay, la siguiente por hacer (en el orden de la plantilla)."""
        self.ensure_one()
        workorders = self.production_id.workorder_ids.sorted(lambda w: (w.operation_id.sequence or 0, w.id))
        return (workorders.filtered(lambda w: w.state == 'progress')[:1]
                or workorders.filtered(lambda w: w.state not in ('done', 'cancel'))[:1])

    # ------------------------------------------------------------------ orden de fabricación
    def _workshop_create_production(self, workshop=False, date_start=False):
        """Orden de fabricación del folio en la empresa Taller, con la plantilla de la pieza.
        La fabricación va al taller elegido; sin render, no lleva diseño ni resina."""
        self.ensure_one()
        if self.production_id:
            return self.production_id
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        if not taller or not taller.workshop_stations_enabled:
            return self.env['mrp.production']
        taller._workshop_mrp_setup()
        request = self._workshop_request()
        bom = self._workshop_production_bom(request, taller)
        workshop = workshop or self.workshop_id
        picking_type = self.env['stock.picking.type'].sudo().search([
            ('code', '=', 'mrp_operation'), ('company_id', '=', taller.id),
            ('warehouse_id', '=', workshop.warehouse_id.id)], limit=1) if workshop.warehouse_id else False
        Production = self.env['mrp.production'].sudo().with_company(taller).with_context(allowed_company_ids=taller.ids)
        vals = {
            'product_id': bom.product_id.id or bom.product_tmpl_id.product_variant_id.id,
            'bom_id': bom.id, 'product_qty': 1, 'company_id': taller.id, 'folio_id': self.id,
            'origin': ' / '.join(filter(None, [self.code, self.sale_order_name])),
        }
        if picking_type:
            vals['picking_type_id'] = picking_type.id
        if date_start:
            vals['date_start'] = fields.Datetime.to_datetime(date_start)
        production = Production.create(vals)
        workorders = production.workorder_ids
        if not self.needs_render:
            workorders.filtered(lambda w: w.station_kind in ('render', 'resin')).unlink()
        # Cada estación del taller elegido (si existe la misma estación ahí).
        for workorder in production.workorder_ids.filtered(lambda w: w.station_workshop_id and w.station_workshop_id != workshop):
            same = (workorder.workcenter_id | workorder.workcenter_id.alternative_workcenter_ids).filtered(
                lambda c: c.workshop_id == workshop)[:1]
            if same and workorder.station_kind == 'fabrication':
                workorder.workcenter_id = same
        production.action_confirm()
        self.sudo().production_id = production
        self.sudo().message_post(body=_('Orden de fabricación %(mo)s creada con %(count)s estaciones (%(stations)s).',
                                        mo=production.name, count=len(production.workorder_ids),
                                        stations=', '.join(production.workorder_ids.sorted(
                                            lambda w: (w.operation_id.sequence or 0, w.id)).workcenter_id.mapped('name'))))
        return production

    def _workshop_production_bom(self, request, taller):
        """Plantilla de estaciones: la de la fabricación (producto) o la general de Taller."""
        return request.product_tmpl_id.sudo().workshop_template_bom_id or taller.workshop_template_bom_id

    def _workshop_sync_stage(self):
        """El folio se ve en la etapa de la estación en la que va; al terminar todo, en la final."""
        final = self.env['folio.stage'].search([('is_final', '=', True)], limit=1)
        for folio in self.sudo().filtered('production_id'):
            production = folio.production_id
            workorders = production.workorder_ids
            if workorders and all(w.state in ('done', 'cancel') for w in workorders):
                target = final
                if production.state not in ('done', 'cancel'):
                    try:
                        with self.env.cr.savepoint():
                            production.qty_producing = production.product_qty
                            production.with_context(skip_backorder=True, skip_consumption=True).button_mark_done()
                    except Exception:  # noqa: BLE001 — la orden se cierra a mano si algo falta
                        pass
            else:
                current = folio._workshop_current_workorder()
                target = current.workcenter_id.folio_stage_id if current and current.state == 'progress' else False
            if target and folio.stage_id != target:
                folio.write({'stage_id': target.id})

    # ------------------------------------------------------------------ botones del folio (Taller)
    def _check_station_user(self):
        if not (self.env.su or self._is_workshop_side()):
            raise UserError(_('Solo Taller mueve la pieza entre estaciones.'))

    def action_station_start(self):
        """Empieza la estación actual (con el joyero elegido, si hay)."""
        self.ensure_one()
        self._check_station_user()
        current = self.sudo()._workshop_current_workorder()
        if not current:
            raise UserError(_('El folio %s no tiene estaciones pendientes.', self.code))
        if current.state == 'progress':
            raise UserError(_('«%s» ya está en curso.', current.workcenter_id.name))
        if current.state == 'blocked':
            raise UserError(_('«%s» espera que termine la estación anterior.', current.workcenter_id.name))
        employee = current.employee_assigned_ids[:1]
        if employee:
            current.start_employee(employee.id)
        else:
            current.with_context(mrp_display=False).button_start(bypass=True)
        return True

    def action_station_finish(self):
        self.ensure_one()
        self._check_station_user()
        current = self.sudo()._workshop_current_workorder()
        if not current or current.state != 'progress':
            raise UserError(_('Primero pulsa «Empezar» en la estación actual.'))
        current.button_finish()
        return True

    def action_open_production(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'mrp.production', 'res_id': self.production_id.id,
                'view_mode': 'form', 'context': {'allowed_company_ids': self.production_id.company_id.ids}}

    def action_create_production(self):
        """Para folios que ya estaban en Taller antes de tener estaciones."""
        self.ensure_one()
        self._check_station_user()
        if not self.workshop_id:
            raise UserError(_('Elige primero el taller de trabajo del folio.'))
        if not self._workshop_create_production(self.workshop_id, self.planned_date_start):
            raise UserError(_('Las estaciones de fabricación están apagadas para Taller (Ajustes > Taller).'))
        return True

    def action_new_render(self):
        self.ensure_one()
        self._check_station_user()
        return {
            'type': 'ir.actions.act_window', 'name': _('Nueva versión de render · %s', self.code),
            'res_model': 'folio.render', 'view_mode': 'form', 'target': 'new',
            'context': {'default_folio_id': self.id},
        }


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    workshop_template_bom_id = fields.Many2one(
        'mrp.bom', string='Plantilla de estaciones',
        help='Estaciones por las que pasa esta fabricación en Taller. Vacío: la plantilla general.')


class WorkshopQuoteRequest(models.Model):
    _inherit = 'workshop.quote.request'

    render_ids = fields.One2many(related='folio_id.render_ids', string='Renders')
    render_waiting = fields.Boolean(string='Render por confirmar', compute='_compute_render_waiting')

    @api.depends('render_ids.state')
    def _compute_render_waiting(self):
        for request in self:
            request.render_waiting = any(r.state == 'sent' for r in request.sudo().render_ids)
