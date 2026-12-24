# Desarrollado por Carolina Ruiz (Corpdiam).
import re

from markupsafe import Markup

from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools.mimetypes import guess_mimetype

from .folio_tag import NOT_APPLY, compact_description, normalize_text
from .image_tools import UNREADABLE_PHOTO_MSG, first_readable_image, is_readable_image

GROUP_TALLER = 'corpdiam_folio.group_folio_taller'
GROUP_MANAGER = 'corpdiam_folio.group_folio_manager'
MIN_PHOTOS = 3
# Campos de producción: solo Taller (Producción define taller y planeación).
TALLER_FIELDS = {'workshop_id', 'fabrication_method', 'planned_date_start', 'planned_date_end'}
# Custodia: solo la cambian los traslados (folio.transfer), nunca a mano.
CUSTODY_FIELDS = {'custody_workshop_id', 'transit_transfer_id'}
# Tarjeta del tablero: el tipo de pieza aparte y solo las etiquetas más útiles, en este orden.
CARD_TAG_PRIORITY = {'style': 0, 'stone': 1, 'cut': 2, 'size': 3, 'metal': 4, 'karat': 5, 'other': 6}
CARD_TAG_LIMIT = 6
# Colores de la columna A (SOP de Taller): palabras que encienden cada marca en la descripción.
MARK_WORDS = {
    'mark_semiprecious': ('semipreciosa', 'semiprecioso', 'semipreciosas', 'zafiro', 'zafiros', 'esmeralda',
                          'esmeraldas', 'rubi', 'rubies', 'amatista', 'topacio', 'aguamarina', 'tanzanita',
                          'morganita', 'turmalina', 'granate', 'opalo', 'citrino', 'peridoto', 'perla', 'perlas'),
    'mark_external': ('pieza externa', 'externa', 'pieza del cliente', 'joya del cliente'),
    'mark_gold_delivery': ('oro a entregar', 'entrega oro', 'trae oro', 'oro del cliente'),
    'mark_engraving': ('grabado', 'grabar', 'grabada'),
}
# «sin grabado», «no lleva grabado»: la palabra está negada y no enciende la marca.
MARK_NEGATIONS = ('sin', 'no', 'no lleva', 'no quiere', 'no va', 'no lleva ningun', 'sin ningun')
# «talla 6», «talla: 6.5», «talla 7,25» en la descripción.
SIZE_IN_TEXT = re.compile(r'\btalla\s*:?\s*(\d{1,2}(?:[.,]\d{1,2})?)\b', re.IGNORECASE)


def size_tag_name(value):
    """'6,5' -> 'Talla 6.5'."""
    return 'Talla %s' % str(value).strip().replace(',', '.')


class FolioFolio(models.Model):
    _name = 'folio.folio'
    _description = 'Folio operativo'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _rec_name = 'code'
    _rec_names_search = ['code', 'reentry_ids.full_code']
    _order = 'id desc'

    _code_uniq = models.Constraint(
        'UNIQUE(code)',
        'El código de folio debe ser único en todo el grupo.',
    )

    code = fields.Char(
        string='Folio', required=True, copy=False, readonly=True, default='/',
        help='Folio operativo de la pieza (ej. D00192). Único global, no editable.',
    )
    # Piezas hermanas (se piden juntas, p. ej. argollas de matrimonio): la primera lleva el número y
    # las demás continúan el folio con «.1», «.2»… Van juntas y salen juntas.
    set_parent_id = fields.Many2one('folio.folio', string='Folio base del juego', readonly=True, copy=False,
                                    index='btree_not_null', ondelete='restrict')
    set_child_ids = fields.One2many('folio.folio', 'set_parent_id', string='Piezas hermanas')
    set_label = fields.Char(string='Va junto con', compute='_compute_set_label',
                            help='Piezas que se pidieron juntas: van juntas y salen juntas.')
    company_id = fields.Many2one(
        'res.company', string='Empresa que lo asignó', required=True, readonly=True,
        default=lambda self: self.env.company, index=True,
        group_expand='_read_group_company_ids',
        help='Área que inicia el trabajo y asigna el folio; define el prefijo. '
             'Ven el folio esta empresa y Taller.',
    )
    stage_id = fields.Many2one(
        'folio.stage', string='Etapa', required=True, index=True, tracking=True,
        copy=False, ondelete='restrict', default=lambda self: self._default_stage_id(),
        group_expand='_read_group_stage_ids',
    )
    is_capture_stage = fields.Boolean(related='stage_id.is_capture')
    # Diseño preparado, NO implementado: station_id (estación) y jeweler_id (joyero)
    # irán aquí, con tracking, y sus reglas por etapa en folio.stage.
    description = fields.Text(string='Descripción de la pieza', tracking=True)
    in_design_catalog = fields.Boolean(
        string='En el catálogo de diseños', tracking=True, copy=False,
        help='Taller elige qué piezas son diseños internos para el catálogo (sirven para cotizar parecidos).')
    catalog_visible = fields.Boolean(compute='_compute_catalog_visible', search='_search_catalog_visible')
    summary = fields.Char(
        string='Resumen', compute='_compute_summary', store=True,
        help='La descripción en una sola línea (sin opciones N/A), para la lista, exportar e imprimir.')
    description_min = fields.Integer(related='company_id.folio_min_description_length',
                                     string='Mínimo de caracteres')
    reentry_ids = fields.One2many('folio.reentry', 'folio_id', string='Reentradas')
    reentry_count = fields.Integer(string='Nº de reentradas', compute='_compute_reentry_count')
    # Etiquetas: las automáticas salen de la descripción y se recalculan cuando cambia;
    # las manuales las pone la usuaria y nunca se tocan. tag_ids = ambas, para buscar y agrupar.
    auto_tag_ids = fields.Many2many(
        'folio.tag', 'folio_folio_auto_tag_rel', 'folio_id', 'tag_id',
        string='Etiquetas automáticas', compute='_compute_auto_tag_ids', store=True,
        help='Se calculan solas a partir de la descripción (tipo de pieza, metal, quilataje, piedras).',
    )
    manual_tag_ids = fields.Many2many(
        'folio.tag', 'folio_folio_manual_tag_rel', 'folio_id', 'tag_id',
        string='Otras etiquetas', help='Etiquetas que agregas tú. No cambian aunque cambie la descripción.',
    )
    # Lo que la vendedora eligió en la venta (talla, piedra, corte) y el corte de las piedras
    # del sobre. Lo llenan los módulos de Taller; no se edita a mano.
    spec_tag_ids = fields.Many2many(
        'folio.tag', 'folio_folio_spec_tag_rel', 'folio_id', 'tag_id',
        string='Etiquetas de la venta', readonly=True, copy=False,
        help='Talla, piedra y corte que se eligieron en la venta y los cortes de las piedras del sobre.',
    )
    tag_ids = fields.Many2many(
        'folio.tag', 'folio_folio_tag_rel', 'folio_id', 'tag_id',
        string='Etiquetas', compute='_compute_tag_ids', store=True,
    )
    size_label = fields.Char(string='Talla', compute='_compute_spec_labels', store=True)
    stone_label = fields.Char(string='Piedra', compute='_compute_spec_labels', store=True)
    cut_label = fields.Char(string='Corte', compute='_compute_spec_labels', store=True)
    piece_type = fields.Char(
        string='Tipo de pieza', compute='_compute_card_tags', store=True,
        help='Sale de las etiquetas de tipo de pieza (Anillo, Arete…).')
    card_tag_ids = fields.Many2many(
        'folio.tag', 'folio_folio_card_tag_rel', 'folio_id', 'tag_id',
        string='Etiquetas principales', compute='_compute_card_tags', store=True,
        help='Las que se ven en la tarjeta: estilo, piedra, metal y quilataje, hasta 6.')
    # Fotos y renders: ir.attachment del folio (res_model='folio.folio'), así los permisos
    # siguen a los del folio y el formato es el mismo que usa corpdiam_workshop_photos.
    # No se quitan (registro de lo acordado); solo el administrador, con nota en el historial.
    photo_ids = fields.Many2many(
        'ir.attachment', 'folio_folio_photo_rel', 'folio_id', 'attachment_id',
        string='Fotos', copy=False,
        help='Fotos de la pieza, referencias y renders. Solo imágenes. No se pueden quitar.',
    )
    photo_count = fields.Integer(string='Nº de fotos', compute='_compute_photo_count')
    # Vista previa para el tablero: copia reducida (256 px) de la primera foto, guardada
    # una sola vez; así el tablero no descarga ni redimensiona las fotos originales.
    cover_image = fields.Image(
        string='Vista previa', compute='_compute_cover_image', store=True,
        max_width=256, max_height=256,
    )
    stage_color = fields.Integer(related='stage_id.color', string='Color de etapa')
    is_final_stage = fields.Boolean(related='stage_id.is_final')
    date_stage_update = fields.Datetime(string='Último cambio de etapa', readonly=True, copy=False)
    delivered_date = fields.Date(
        string='Fecha de entrega', readonly=True, copy=False,
        help='Se llena sola cuando el folio llega a la etapa final.')
    age_days = fields.Integer(
        string='Antigüedad (días)', compute='_compute_age_days',
        help='Días desde que se asignó el folio.')
    delivered_days = fields.Integer(string='Días desde la entrega', compute='_compute_delivered')
    delivered_label = fields.Char(string='Entregado', compute='_compute_delivered')
    on_board = fields.Boolean(
        string='En el tablero', compute='_compute_delivered', search='_search_on_board',
        help='Piezas en proceso y las entregadas hace pocos días (Ajustes > Taller). '
             'Las demás siguen en Folios y en el Catálogo.')

    # ---- Producción: taller, tipo de fabricación y planeación de dos semanas
    workshop_id = fields.Many2one(
        'folio.workshop', string='Taller de trabajo', tracking=True, index=True, ondelete='restrict',
        group_expand='_read_group_workshop_ids',
        help='Lo define Producción según capacidades: Mississippi (MSS) o Reforma (RFM).')
    fabrication_method = fields.Selection(
        [('artisanal', 'Artesanal'), ('render', 'Por render / impresión'), ('mold', 'Con molde')],
        string='Tipo de fabricación', tracking=True)
    is_express = fields.Boolean(string='Exprés', tracking=True, help='Pieza urgente: va primero.')
    work_kind = fields.Selection([('fabrication', 'Fabricación'), ('service', 'Servicio')], string='Trabajo',
                                 default='fabrication', required=True, tracking=True,
                                 help='Fabricación (pieza nueva) o servicio (reparación, ajuste, grabado…). '
                                      'Tienen cupos distintos por día.')
    commitment_date = fields.Date(string='Fecha compromiso', tracking=True)
    planned_date_start = fields.Date(string='Planeado desde', tracking=True, copy=False)
    planned_date_end = fields.Date(string='Planeado hasta', tracking=True, copy=False)
    # Atraso real: «pasó la meta interna» todavía no es atraso (quedan los días de colchón);
    # atrasado = pasó la fecha compromiso. Guardado para agrupar; se refresca cada madrugada.
    schedule_state = fields.Selection(
        [('late', 'Atrasado'), ('buffer', 'Pasó la meta interna'), ('on_time', 'A tiempo'),
         ('no_date', 'Sin fecha')],
        string='¿Va a tiempo?', compute='_compute_schedule_state', store=True, index=True,
        help='Atrasado: ya pasó la fecha compromiso.\n'
             'Pasó la meta interna: todavía está dentro del colchón; no es atraso.\n'
             'A tiempo: no ha llegado a su meta interna.')
    # Colores de la columna A del Drive de Taller. Se marcan solos al leer la descripción
    # (solo se encienden; quitarlos es a mano) y se pueden marcar a mano.
    marks_enabled = fields.Boolean(related='company_id.folio_marks_enabled')
    mark_semiprecious = fields.Boolean(
        string='Piedra semipreciosa', compute='_compute_marks', store=True, readonly=False, tracking=True,
        help='Amarillo: trae una piedra semipreciosa (zafiro, esmeralda, rubí…); hay que tener cuidado.')
    mark_external = fields.Boolean(
        string='Pieza externa', compute='_compute_marks', store=True, readonly=False, tracking=True,
        help='Azul: la pieza no es nuestra (la trae el cliente o viene de otro lado).')
    mark_gold_delivery = fields.Boolean(
        string='Oro a entregar', compute='_compute_marks', store=True, readonly=False, tracking=True,
        help='Verde: el cliente entrega oro para la pieza.')
    mark_engraving = fields.Boolean(
        string='Lleva grabado', compute='_compute_marks', store=True, readonly=False, tracking=True,
        help='Naranja: la pieza lleva grabado.')

    # ---- Custodia (quién tiene la pieza físicamente); solo la cambian los traslados.
    custody_workshop_id = fields.Many2one(
        'folio.workshop', string='La tiene', readonly=True, copy=False, ondelete='restrict',
        help='Vacío = Administración.')
    transit_transfer_id = fields.Many2one(
        'folio.transfer', string='En camino (traslado)', readonly=True, copy=False, ondelete='set null')
    needs_transfer = fields.Boolean(
        string='Pendiente de traslado', compute='_compute_needs_transfer', store=True,
        help='Tiene taller asignado, pero la pieza todavía no está en ese taller ni va en camino.')
    custody_label = fields.Char(string='Dónde está', compute='_compute_custody_label')

    # Permisos de pantalla (los candados reales están en write()).
    can_change_stage = fields.Boolean(compute='_compute_user_permissions')
    can_edit_description = fields.Boolean(compute='_compute_user_permissions')
    # Intencionalmente sin datos del cliente: Taller ve los folios de todas las empresas.

    # ------------------------------------------------------------------ defaults
    @api.model
    def _default_stage_id(self):
        return self.env['folio.stage'].search([], limit=1)

    @api.model
    def _read_group_stage_ids(self, stages, domain):
        return self.env['folio.stage'].search([])

    @api.model
    def _read_group_company_ids(self, companies, domain):
        # Todas las empresas que asignan folios, aunque todavía no tengan ninguno.
        # sudo: un usuario solo puede leer sus propias empresas, pero el tablero las
        # muestra todas (Odoo también aplica sudo al resultado y al nombre de columna).
        return companies | self.env['res.company'].sudo().search([('folio_prefix', '!=', False)])

    @api.model
    def _read_group_workshop_ids(self, workshops, domain):
        return self.env['folio.workshop'].search([])

    def _compute_age_days(self):
        today = fields.Date.context_today(self)
        for folio in self:
            created = fields.Date.to_date(folio.create_date) if folio.create_date else today
            folio.age_days = (today - created).days

    @api.depends_context('company')
    @api.depends('delivered_date', 'stage_id.is_final')
    def _compute_delivered(self):
        today = fields.Date.context_today(self)
        keep = self.env.company.folio_board_delivered_days
        for folio in self:
            delivered = folio.stage_id.is_final and folio.delivered_date
            days = (today - delivered).days if delivered else 0
            folio.delivered_days = days
            folio.on_board = not folio.stage_id.is_final or bool(delivered and days < keep)
            if not delivered:
                folio.delivered_label = False
            elif days <= 0:
                folio.delivered_label = _('Entregado hoy')
            elif days == 1:
                folio.delivered_label = _('Entregado ayer')
            else:
                folio.delivered_label = _('Entregado hace %s días', days)

    def _search_on_board(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            return NotImplemented
        since = fields.Date.context_today(self) - timedelta(days=self.env.company.folio_board_delivered_days - 1)
        domain = ['|', ('stage_id.is_final', '=', False), ('delivered_date', '>=', since)]
        return domain if (operator == '=') == value else ['!', *domain]

    @api.depends('workshop_id', 'custody_workshop_id', 'transit_transfer_id', 'stage_id.is_final')
    def _compute_needs_transfer(self):
        for folio in self:
            folio.needs_transfer = bool(
                folio.workshop_id and not folio.stage_id.is_final and not folio.transit_transfer_id
                and folio.custody_workshop_id != folio.workshop_id)

    @api.depends('custody_workshop_id', 'transit_transfer_id')
    def _compute_custody_label(self):
        for folio in self:
            if folio.transit_transfer_id:
                folio.custody_label = _('En camino a %(dest)s (%(transfer)s)',
                                        dest=folio.transit_transfer_id.sudo()._place_name(
                                            folio.transit_transfer_id.sudo().dest_workshop_id),
                                        transfer=folio.transit_transfer_id.sudo().name)
            elif folio.custody_workshop_id:
                folio.custody_label = _('En %s', folio.custody_workshop_id.display_name)
            else:
                folio.custody_label = _('En Administración')

    @api.constrains('planned_date_start', 'planned_date_end')
    def _check_planned_dates(self):
        for folio in self:
            if folio.planned_date_start and folio.planned_date_end \
                    and folio.planned_date_end < folio.planned_date_start:
                raise ValidationError(_('En %s la fecha «Planeado hasta» es anterior a «Planeado desde».',
                                        folio.code))

    @api.depends('commitment_date', 'planned_date_end', 'stage_id.is_final')
    def _compute_schedule_state(self):
        today = fields.Date.context_today(self)
        for folio in self:
            if folio.stage_id.is_final:
                folio.schedule_state = False
            elif not folio.commitment_date:
                folio.schedule_state = 'no_date'
            elif folio.commitment_date < today:
                folio.schedule_state = 'late'
            elif folio.planned_date_end and folio.planned_date_end < today:
                folio.schedule_state = 'buffer'
            else:
                folio.schedule_state = 'on_time'

    @api.depends('description')
    def _compute_summary(self):
        for folio in self:
            folio.summary = compact_description(folio.description) or False

    @api.depends('description', 'company_id.folio_marks_enabled')
    def _compute_marks(self):
        for folio in self:
            found = folio._detect_marks() if folio.company_id.folio_marks_enabled else set()
            for mark in MARK_WORDS:
                folio[mark] = folio[mark] or mark in found

    def _detect_marks(self):
        """Marcas que se leen en la descripción, por palabra completa (sin acentos)."""
        self.ensure_one()
        # «TIPO DE GRABADO: N/A» no lleva grabado: se saltan las opciones que no aplican.
        lines = [line for line in (self.description or '').splitlines()
                 if not (':' in line and len(line.partition(':')[0]) <= 60
                         and normalize_text(line.partition(':')[2]) in NOT_APPLY)]
        text = ' %s ' % normalize_text('\n'.join(lines))
        for words in MARK_WORDS.values():
            for word in words:
                for negation in MARK_NEGATIONS:
                    text = text.replace(' %s %s ' % (negation, word), ' ')
        return {mark for mark, words in MARK_WORDS.items()
                if any(' %s ' % word in text for word in words)}

    @api.model
    def _cron_refresh_schedule_state(self):
        folios = self.search([('stage_id.is_final', '=', False)])
        self.env.add_to_compute(self._fields['schedule_state'], folios)
        folios.flush_recordset(['schedule_state'])

    def _is_18k(self):
        self.ensure_one()
        tag = self.env.ref('corpdiam_folio.tag_18k', raise_if_not_found=False)
        return bool(tag and tag in self.tag_ids)

    @api.constrains('workshop_id', 'tag_ids')
    def _check_18k_workshop(self):
        Workshop = self.env['folio.workshop'].sudo()
        gold_18k = Workshop.search([('works_18k', '=', True)])
        if not gold_18k:
            return  # ningún taller marcado: la regla está apagada
        for folio in self:
            if folio.workshop_id and not folio.workshop_id.works_18k and folio._is_18k():
                raise ValidationError(_(
                    'El folio %(code)s es de oro 18k y %(workshop)s no trabaja 18k. '
                    'Asígnalo a %(ok)s.', code=folio.code, workshop=folio.workshop_id.display_name,
                    ok=', '.join(gold_18k.mapped('display_name'))))

    @api.depends('reentry_ids')
    def _compute_reentry_count(self):
        for folio in self:
            folio.reentry_count = len(folio.reentry_ids)

    @api.depends('photo_ids')
    def _compute_photo_count(self):
        for folio in self:
            folio.photo_count = len(folio.photo_ids)

    @api.depends('photo_ids')
    def _compute_cover_image(self):
        for folio in self:
            folio.cover_image = first_readable_image(folio.photo_ids.sudo())

    @api.constrains('photo_ids')
    def _check_photos(self):
        for folio in self:
            for photo in folio.photo_ids.sudo().with_context(bin_size=False):
                # El tipo se comprueba por el contenido: Odoo lo deduce primero por el
                # nombre, y un PDF llamado "foto.png" pasaría por imagen.
                real_type = guess_mimetype(photo.raw or b'')
                if not (photo.mimetype or '').startswith('image/') or not real_type.startswith('image/'):
                    raise ValidationError(_(
                        '«%s» no es una imagen. En Fotos solo se pueden subir imágenes '
                        '(por ejemplo JPG o PNG).', photo.name))
                if not is_readable_image(photo.raw):
                    raise ValidationError(_(UNREADABLE_PHOTO_MSG, photo.name))
                # Las recién subidas (res_id=0) se vinculan en _link_new_photos.
                if photo.res_id and (photo.res_model, photo.res_id) != ('folio.folio', folio.id):
                    raise ValidationError(_(
                        'La imagen «%s» pertenece a otro documento. Súbela de nuevo desde este folio.',
                        photo.name))

    def _link_new_photos(self):
        # Una foto subida antes de guardar un folio nuevo llega sin documento (res_id=0) y
        # solo la vería quien la subió; aquí se le asigna este folio.
        for folio in self:
            orphans = folio.photo_ids.sudo().filtered(
                lambda a: not a.res_id and a.res_model in (False, 'folio.folio') and not a.res_field)
            if not self.env.su and orphans.filtered(lambda a: a.create_uid != self.env.user):
                raise UserError(_('Solo puedes agregar al folio fotos que subiste tú.'))
            if orphans:
                orphans.write({'res_model': 'folio.folio', 'res_id': folio.id})

    @api.depends('description')
    def _compute_auto_tag_ids(self):
        Rule = self.env['folio.tag.rule']
        for folio in self:
            tags = Rule._match_tags(folio.description)
            for size in dict.fromkeys(SIZE_IN_TEXT.findall(folio.description or '')):
                tags |= self.env['folio.tag']._get_or_create(size_tag_name(size), 'size')
            folio.auto_tag_ids = tags

    @api.depends('tag_ids', 'tag_ids.category', 'tag_ids.name')
    def _compute_card_tags(self):
        for folio in self:
            pieces = folio.tag_ids.filtered(lambda t: t.category == 'piece').sorted('name')
            others = (folio.tag_ids - pieces).sorted(lambda t: (CARD_TAG_PRIORITY.get(t.category, 9), t.name))
            folio.piece_type = ', '.join(pieces.mapped('name')) or False
            folio.card_tag_ids = others[:CARD_TAG_LIMIT]

    @api.depends('auto_tag_ids', 'manual_tag_ids', 'spec_tag_ids')
    def _compute_tag_ids(self):
        for folio in self:
            folio.tag_ids = folio.auto_tag_ids | folio.manual_tag_ids | folio.spec_tag_ids

    @api.depends('tag_ids', 'tag_ids.category', 'tag_ids.name')
    def _compute_spec_labels(self):
        for folio in self:
            def names(category):
                return ', '.join(folio.tag_ids.filtered(lambda t: t.category == category).sorted('name')
                                 .mapped('name')) or False
            # Talla: la de la venta manda sobre la que se escribió en la descripción.
            sizes = folio.spec_tag_ids.filtered(lambda t: t.category == 'size') or \
                folio.tag_ids.filtered(lambda t: t.category == 'size')
            folio.size_label = ', '.join(sizes.sorted('name').mapped('name')) or False
            folio.stone_label = names('stone')
            folio.cut_label = names('cut')

    # ------------------------------------------------------------------ permisos
    def _is_folio_admin(self):
        return self.env.su or self.env.user.has_group(GROUP_MANAGER)

    def _is_folio_taller(self):
        return self._is_folio_admin() or self.env.user.has_group(GROUP_TALLER)

    @api.depends_context('uid')
    @api.depends('stage_id')
    def _compute_user_permissions(self):
        is_admin = self._is_folio_admin()
        is_taller = self._is_folio_taller()
        for folio in self:
            folio.can_change_stage = is_taller
            folio.can_edit_description = is_admin or folio.stage_id.is_capture

    def _check_user_can_edit(self):
        """Taller y administrador modifican cualquier folio; el resto, solo los de sus empresas."""
        if self._is_folio_taller():
            return
        user_companies = self.env.user.company_ids
        for folio in self:
            if folio.company_id not in user_companies:
                raise UserError(_(
                    'No puedes modificar el folio %(code)s porque lo asignó %(company)s.\n'
                    'Solo %(company)s o Taller pueden modificarlo.',
                    code=folio.code, company=folio.company_id.sudo().name,
                ))

    # ------------------------------------------------------------------ etapa de captura
    def _get_capture_missing(self):
        """Lo que le falta al folio para salir de la etapa de captura (lista de textos)."""
        self.ensure_one()
        missing = []
        minimum = self.company_id.sudo().folio_min_description_length
        length = len((self.description or '').strip())
        if length < minimum:
            missing.append(_(
                'Descripción más completa: tiene %(have)s caracteres y se necesitan al menos '
                '%(need)s (faltan %(left)s).', have=length, need=minimum, left=minimum - length))
        need = self._required_photos()
        if self.work_kind == 'service' and missing and length:
            missing = []   # servicio: basta con que diga qué se hace (sale del producto de la venta)
        if self.photo_count < need:
            missing.append(_(
                'Fotos: tiene %(have)s y se necesitan al menos %(need)s (faltan %(left)s).',
                have=self.photo_count, need=need, left=need - self.photo_count))
        return missing

    def _required_photos(self):
        """Fotos que pide el folio para salir de captura. Los módulos de Taller lo bajan a 0 en
        las piezas de línea vendidas directo (basta la descripción). Los servicios no piden fotos."""
        return 0 if self.work_kind == 'service' else MIN_PHOTOS

    def _check_leave_capture(self, target_stage, origin_stages=None):
        """origin_stages: {folio.id: etapa de captura de la que sale} (para el mensaje)."""
        default_origin = self.env['folio.stage'].search([('is_capture', '=', True)], limit=1)
        for folio in self:
            missing = folio._get_capture_missing()
            if missing:
                raise UserError(_(
                    'El folio %(code)s todavía no puede pasar a «%(stage)s». Falta:\n\n%(missing)s\n\n'
                    'Mientras tanto puedes guardarlo en «%(current)s».',
                    code=folio.code, stage=target_stage.name,
                    current=(origin_stages or {}).get(folio.id, default_origin).name,
                    missing='\n'.join('• ' + item for item in missing),
                ))

    # ------------------------------------------------------------------ tablero por etapa
    @api.model
    def get_board_companies(self):
        """Botones del tablero por etapa: las empresas (con nombre corto) a las que entra la persona. Solo
        filtran; el de Taller trae también a sus clientes externos (sus folios son de la empresa Taller)."""
        company = self.env.company
        Feature = self.env.get('corpdiam.feature')
        if Feature is not None:
            on = Feature._is_on('folio_board_company_buttons', company, self.env.user)
        else:
            on = company.sudo().folio_board_buttons_enabled
        if not on:
            return []
        companies = self.env.user.company_ids.sudo().filtered('folio_board_label')
        def title(c):
            if 'is_workshop_company' in c._fields and c.is_workshop_company:
                return _('%s y sus clientes externos', c.name)
            return c.name
        return [{'id': c.id, 'label': c.folio_board_label.strip(), 'name': title(c)}
                for c in companies.sorted(lambda c: c.folio_board_label.strip().lower())]

    # ------------------------------------------------------------------ código
    @api.model
    def _next_code(self, company):
        if not company.folio_prefix:
            raise UserError(_(
                'La empresa "%s" no tiene prefijo de folio. '
                'Configúralo en la ficha de la empresa, pestaña Folio.',
                company.name,
            ))
        # Si un prefijo pasa de una empresa a otra, la nueva empresa empieza su contador en 1
        # y chocaría con folios que la anterior ya emitió con ese prefijo: se saltan los
        # números ya usados (el código es único en todo el grupo).
        sequence = company.sudo()._get_folio_sequence()
        taken = self.sudo().with_context(active_test=False)
        code = sequence.next_by_id()
        while taken.search_count([('code', '=', code)], limit=1):
            code = sequence.next_by_id()
        return code

    def _next_set_code(self):
        """Siguiente pieza hermana del folio base: D00223 → D00223.1, D00223.2…"""
        self.ensure_one()
        base = self.sudo()
        taken = set(base.with_context(active_test=False).search([('code', '=like', base.code + '.%')]).mapped('code'))
        n = 1
        while '%s.%d' % (base.code, n) in taken:
            n += 1
        return '%s.%d' % (base.code, n)

    @api.depends('set_parent_id', 'set_child_ids', 'set_parent_id.set_child_ids')
    def _compute_set_label(self):
        for folio in self:
            sudo = folio.sudo()
            base = sudo.set_parent_id or sudo
            members = (base | base.set_child_ids) - sudo
            folio.set_label = ', '.join(members.sorted('code').mapped('code')) if base.set_child_ids else False

    # ------------------------------------------------------------------ ORM
    @api.model_create_multi
    def create(self, vals_list):
        user_companies = self.env.user.company_ids
        for vals in vals_list:
            company = self.env['res.company'].browse(vals.get('company_id') or self.env.company.id)
            if not self.env.su and company not in user_companies:
                raise UserError(_(
                    'Solo puedes asignar folios a nombre de tus empresas. '
                    '«%s» no es una de tus empresas.', company.sudo().name,
                ))
            if (not vals.get('code') or vals['code'] == '/') and vals.get('set_parent_id'):
                vals['code'] = self.browse(vals['set_parent_id'])._next_set_code()
            if not vals.get('code') or vals['code'] == '/':
                vals['code'] = self._next_code(company)
            vals.setdefault('date_stage_update', fields.Datetime.now())
            if not self.env.su and set(vals) & CUSTODY_FIELDS:
                raise UserError(_('Dónde está la pieza solo cambia con un traslado.'))
        folios = super().create(vals_list)
        folios._link_new_photos()
        for folio in folios.filtered(lambda f: not f.stage_id.is_capture):
            folio._check_leave_capture(folio.stage_id)
        return folios

    def write(self, vals):
        if 'code' in vals and any(rec.code != vals['code'] for rec in self):
            raise UserError(_('El número de folio no se puede cambiar.'))
        if 'company_id' in vals and any(rec.company_id.id != vals['company_id'] for rec in self):
            raise UserError(_('La empresa que asignó el folio no se puede cambiar.'))
        if 'stage_id' in vals:
            vals = self._prepare_stage_dates(vals)
        if self.env.su:
            res = super().write(vals)
            if 'photo_ids' in vals:
                self._link_new_photos()
            return res

        self._check_user_can_edit()
        is_admin = self._is_folio_admin()
        if set(vals) & CUSTODY_FIELDS:
            raise UserError(_('Dónde está la pieza solo cambia con un traslado '
                              '(Folios > Taller > Traslados).'))
        if set(vals) & TALLER_FIELDS and not self._is_folio_taller():
            raise UserError(_('El taller de trabajo, el tipo de fabricación y la planeación '
                              'los define Producción (Taller).'))
        if 'workshop_id' in vals and self.filtered('transit_transfer_id'):
            raise UserError(_('El folio %s va en camino: espera a que se reciba para cambiarle el taller.',
                              self.filtered('transit_transfer_id')[0].code))
        if 'stage_id' in vals and not is_admin:
            self._check_can_start_fabrication(self.env['folio.stage'].browse(vals['stage_id']))
        leaving_capture = self.browse()
        if 'stage_id' in vals:
            new_stage = self.env['folio.stage'].browse(vals['stage_id'])
            changed = self.filtered(lambda f: f.stage_id != new_stage)
            if changed and not self._is_folio_taller():
                raise UserError(_('Solo Taller puede cambiar la etapa de un folio.'))
            if new_stage.is_capture and not is_admin:
                back = changed.filtered(lambda f: not f.stage_id.is_capture)
                if back:
                    raise UserError(_(
                        'El folio %(code)s ya salió de «%(stage)s» y no puede regresar.\n'
                        'Si es necesario, pide al administrador que lo regrese.',
                        code=back[0].code, stage=new_stage.name,
                    ))
            if not new_stage.is_capture:
                leaving_capture = changed.filtered(lambda f: f.stage_id.is_capture)
                origin_stages = {f.id: f.stage_id for f in leaving_capture}
        if 'description' in vals and not is_admin:
            locked = self.filtered(lambda f: not f.stage_id.is_capture)
            if locked:
                raise UserError(_(
                    'La descripción del folio %(code)s ya no se puede cambiar porque está en «%(stage)s».\n'
                    'Si hay un error, pide al administrador que la corrija.',
                    code=locked[0].code, stage=locked[0].stage_id.name,
                ))
        old_photos = {folio.id: folio.photo_ids for folio in self} if 'photo_ids' in vals else {}
        res = super().write(vals)
        if old_photos:
            self._link_new_photos()
            self._handle_removed_photos(old_photos, is_admin)
        # Con los valores ya guardados: si en el mismo guardado completó la
        # descripción y cambió de etapa, se valida lo nuevo.
        if leaving_capture:
            leaving_capture._check_leave_capture(leaving_capture[0].stage_id, origin_stages)
        return res

    def _prepare_stage_dates(self, vals):
        vals = dict(vals, date_stage_update=fields.Datetime.now())
        stage = self.env['folio.stage'].browse(vals['stage_id'])
        vals['delivered_date'] = fields.Date.context_today(self) if stage.is_final else False
        return vals

    def _check_can_start_fabrication(self, target_stage):
        """Una pieza empieza a fabricarse solo en manos de su taller: así una pieza de RFM no
        «arranca» mientras sigue en Administración o en camino. Aplica al pasar de una etapa
        anterior a la de inicio de fabricación a esa etapa o a una posterior (no final)."""
        fabrication = self.env['folio.stage']._get_fabrication_start()
        if not fabrication or target_stage.is_final or target_stage.sequence < fabrication.sequence:
            return
        for folio in self.filtered(lambda f: f.stage_id.sequence < fabrication.sequence):
            if not folio.workshop_id:
                raise UserError(_(
                    'El folio %(code)s no tiene taller de trabajo. Antes de pasarlo a «%(stage)s», '
                    'elige el taller (Mississippi o Reforma).', code=folio.code, stage=target_stage.name))
            if folio.custody_workshop_id != folio.workshop_id or folio.transit_transfer_id:
                raise UserError(_(
                    'El folio %(code)s todavía no está en %(workshop)s (%(where)s).\n'
                    'Pasa a «%(stage)s» solo cuando el taller confirme que lo recibió: '
                    'Folios > Taller > Traslados.',
                    code=folio.code, workshop=folio.workshop_id.display_name,
                    where=folio.custody_label, stage=target_stage.name))

    def _handle_removed_photos(self, old_photos, is_admin):
        for folio in self:
            removed = old_photos[folio.id] - folio.photo_ids
            if not removed:
                continue
            if not is_admin:
                raise UserError(_(
                    'Las fotos no se pueden quitar: quedan como registro de lo acordado.\n'
                    'Si se subió una foto por error, pide al administrador que la quite.'))
            names = removed.sudo().mapped('name')
            folio.message_post(body=Markup('%s<ul>%s</ul>') % (
                _('Fotos quitadas por el administrador:'),
                Markup().join(Markup('<li>%s</li>') % name for name in names),
            ))
            removed.sudo().with_context(folio_admin_photo_removal=True).unlink()

    def unlink(self):
        if not self.env.context.get('module_uninstall'):
            raise UserError(_('Un folio no se elimina.'))
        return super().unlink()

    @api.depends('in_design_catalog')
    @api.depends_context('company')
    def _compute_catalog_visible(self):
        curated = self.env.company.sudo().folio_catalog_curated
        for folio in self:
            folio.catalog_visible = folio.in_design_catalog or not curated

    def _search_catalog_visible(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            return NotImplemented
        wanted = value if operator == '=' else not value
        if not self.env.company.sudo().folio_catalog_curated:
            return Domain.TRUE if wanted else Domain.FALSE
        return [('in_design_catalog', '=', wanted)]

    # ------------------------------------------------------------------ acciones
    def _set_design_catalog(self, value):
        if not self._is_folio_taller():
            raise UserError(_('Solo Taller arma el catálogo de diseños.'))
        self.sudo().write({'in_design_catalog': value})
        return True

    def action_add_to_catalog(self):
        return self._set_design_catalog(True)

    def action_remove_from_catalog(self):
        return self._set_design_catalog(False)

    def action_register_reentry(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Registrar reentrada'),
            'res_model': 'folio.reentry',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_folio_id': self.id},
        }

    def action_create_transfer(self):
        """Desde el backlog: prepara un traslado con las piezas seleccionadas."""
        if not self._is_folio_taller():
            raise UserError(_('Solo Taller puede preparar traslados.'))
        folios = self.filtered('needs_transfer')
        if not folios:
            raise UserError(_('Ninguna de las piezas seleccionadas está pendiente de traslado.'))
        if len(folios.workshop_id) > 1 or len(folios.mapped('custody_workshop_id')) > 1:
            raise UserError(_('Selecciona piezas que salgan del mismo lugar y vayan al mismo taller.'))
        transfer = self.env['folio.transfer'].create({
            'origin_workshop_id': folios[0].custody_workshop_id.id,
            'dest_workshop_id': folios[0].workshop_id.id,
            'line_ids': [(0, 0, {'folio_id': f.id}) for f in folios],
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Traslado'),
            'res_model': 'folio.transfer',
            'res_id': transfer.id,
            'view_mode': 'form',
        }

    @api.model
    def action_open_planning(self):
        """Planeación de dos semanas: esta semana y la siguiente (de lunes a domingo)."""
        today = fields.Date.context_today(self)
        start = today - timedelta(days=today.weekday())
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_folio.folio_folio_action_planning')
        action['context'] = {
            'default_start_date': fields.Date.to_string(start),
            'default_stop_date': fields.Date.to_string(start + timedelta(days=13)),
            'search_default_open': 1,
        }
        return action

    def action_view_reentries(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reentradas de %s', self.code),
            'res_model': 'folio.reentry',
            'view_mode': 'list,form',
            'domain': [('folio_id', '=', self.id)],
            'context': {'default_folio_id': self.id},
        }
