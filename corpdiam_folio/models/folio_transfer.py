# Desarrollado por Carolina Ruiz (Corpdiam).
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

GROUP_TALLER = 'corpdiam_folio.group_folio_taller'


class FolioTransfer(models.Model):
    """Bitácora de traslado de piezas (cambio de custodia).

    - A un taller con traslado (RFM): se prepara, se envía (fecha y hora, folios, quién lo
      lleva, fotos de evidencia) y el taller confirma lo que recibió contra lo enviado.
    - A un taller sin traslado (MSS): entrega directa en un solo paso, que igual deja
      registro de quién recibió y cuándo.
    Al recibirse en el taller, las piezas que estaban en espera (etapa «Espera de taller»)
    pasan solas a la etapa «Inicio de fabricación». Así el inicio no depende de que alguien
    se acuerde de moverlas, y no hay falsos inicios de piezas que siguen en camino.
    """
    _name = 'folio.transfer'
    _description = 'Traslado de piezas'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char(string='Traslado', required=True, readonly=True, copy=False, default='/')
    origin_workshop_id = fields.Many2one(
        'folio.workshop', string='Sale de', ondelete='restrict', tracking=True,
        help='Vacío = Administración.')
    dest_workshop_id = fields.Many2one(
        'folio.workshop', string='Va a', ondelete='restrict', tracking=True,
        help='Vacío = Administración (por ejemplo, piezas que regresan para entregarse).')
    needs_transport = fields.Boolean(compute='_compute_needs_transport', store=True)
    state = fields.Selection(
        [('draft', 'Preparando'), ('sent', 'En camino'),
         ('discrepancy', 'Recibido con faltantes'), ('received', 'Recibido')],
        string='Estado', default='draft', required=True, readonly=True, tracking=True, copy=False)
    line_ids = fields.One2many('folio.transfer.line', 'transfer_id', string='Piezas', copy=False)
    folio_count = fields.Integer(string='Nº de piezas', compute='_compute_counts')
    missing_count = fields.Integer(string='Faltan por llegar', compute='_compute_counts')
    carrier = fields.Char(string='Quién lo lleva', tracking=True)
    sent_date = fields.Datetime(string='Enviado el', readonly=True, copy=False)
    sent_by = fields.Many2one('res.users', string='Envió', readonly=True, copy=False)
    received_date = fields.Datetime(string='Recibido el', readonly=True, copy=False)
    received_by = fields.Many2one('res.users', string='Recibió (responsable)', readonly=True, copy=False)
    photo_ids = fields.Many2many(
        'ir.attachment', 'folio_transfer_photo_rel', 'transfer_id', 'attachment_id',
        string='Fotos de evidencia', copy=False,
        help='Fotos del paquete y de las piezas al salir. Obligatorias si el taller requiere traslado.')
    note = fields.Text(string='Notas')

    @api.depends('origin_workshop_id.needs_transport', 'dest_workshop_id.needs_transport')
    def _compute_needs_transport(self):
        for transfer in self:
            transfer.needs_transport = bool(
                transfer.origin_workshop_id.needs_transport or transfer.dest_workshop_id.needs_transport)

    @api.depends('line_ids.received')
    def _compute_counts(self):
        for transfer in self:
            transfer.folio_count = len(transfer.line_ids)
            transfer.missing_count = len(transfer.line_ids.filtered(lambda l: not l.received))

    @api.constrains('origin_workshop_id', 'dest_workshop_id')
    def _check_route(self):
        for transfer in self:
            if transfer.origin_workshop_id == transfer.dest_workshop_id:
                raise ValidationError(_('El traslado debe ir a un lugar distinto del que sale.'))

    def _place_name(self, workshop):
        return workshop.display_name if workshop else self.env._('Administración')

    @api.depends('name', 'dest_workshop_id')
    def _compute_display_name(self):
        for transfer in self:
            transfer.display_name = '%s → %s' % (transfer.name, self._place_name(transfer.dest_workshop_id))

    # ------------------------------------------------------------------ permisos
    def _check_taller(self):
        if not (self.env.su or self.env.user.has_group(GROUP_TALLER)):
            raise UserError(_('Solo Taller puede registrar traslados de piezas.'))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_taller()
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('folio.transfer') or '/'
        return super().create(vals_list)

    def write(self, vals):
        self._check_taller()
        locked = set(vals) & {'origin_workshop_id', 'dest_workshop_id', 'carrier'}
        if locked and not self.env.su and self.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Un traslado que ya salió no se puede cambiar. '
                              'Solo se marca lo que llegó.'))
        old_photos = {t.id: t.photo_ids for t in self} if 'photo_ids' in vals else {}
        res = super().write(vals)
        for transfer in self.filtered(lambda t: t.id in old_photos and t.state != 'draft'):
            if old_photos[transfer.id] - transfer.photo_ids:
                raise UserError(_('Las fotos de evidencia no se pueden quitar.'))
        return res

    def unlink(self):
        if self.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Un traslado que ya salió no se elimina: es la bitácora.'))
        return super().unlink()

    # ------------------------------------------------------------------ validaciones
    def _check_can_send(self):
        for transfer in self:
            if transfer.state != 'draft':
                raise UserError(_('El traslado %s ya salió.', transfer.name))
            if not transfer.line_ids:
                raise UserError(_('Agrega al menos una pieza al traslado.'))
            if transfer.needs_transport and not transfer.photo_ids:
                raise UserError(_(
                    'Falta la evidencia: sube al menos una foto del paquete o de las piezas '
                    'antes de enviar a %s.', self._place_name(transfer.dest_workshop_id)))
            problems = []
            for folio in transfer.line_ids.folio_id:
                if folio.transit_transfer_id:
                    problems.append(_('%(code)s ya va en camino en %(transfer)s.',
                                      code=folio.code, transfer=folio.transit_transfer_id.name))
                elif folio.custody_workshop_id != transfer.origin_workshop_id:
                    problems.append(_('%(code)s no está en %(place)s, está en %(where)s.',
                                      code=folio.code, place=self._place_name(transfer.origin_workshop_id),
                                      where=self._place_name(folio.custody_workshop_id)))
                elif transfer.dest_workshop_id and folio.workshop_id != transfer.dest_workshop_id:
                    problems.append(_('%(code)s está asignado a %(assigned)s, no a %(dest)s.',
                                      code=folio.code, dest=transfer.dest_workshop_id.display_name,
                                      assigned=folio.workshop_id.display_name or _('ningún taller')))
            if problems:
                raise UserError(_('No se puede enviar %(transfer)s:\n\n%(problems)s',
                                  transfer=transfer.name,
                                  problems='\n'.join('• ' + p for p in problems)))

    # ------------------------------------------------------------------ acciones
    def action_send(self):
        """Sale el paquete: las piezas quedan «en camino» hasta que el destino confirme."""
        self._check_taller()
        self._check_can_send()
        for transfer in self:
            transfer.write({'state': 'sent', 'sent_date': fields.Datetime.now(), 'sent_by': self.env.user.id})
            transfer.line_ids.folio_id.sudo().write({'transit_transfer_id': transfer.id})
            for folio in transfer.line_ids.folio_id:
                folio.message_post(body=_(
                    'Salió de %(origin)s hacia %(dest)s en el traslado %(transfer)s.',
                    origin=self._place_name(transfer.origin_workshop_id),
                    dest=self._place_name(transfer.dest_workshop_id), transfer=transfer.name))
        return True

    def action_deliver_direct(self):
        """Entrega directa (taller sin traslado, como MSS): sale y se recibe en un solo paso.
        Lo confirma quien recibe; queda como responsable."""
        self._check_taller()
        if self.filtered('needs_transport'):
            raise UserError(_('Este traslado requiere envío y recepción por separado.'))
        self.action_send()
        self.line_ids.write({'received': True})
        return self.action_confirm_receipt()

    def action_confirm_receipt(self):
        """El destino confirma lo que llegó (las casillas «Llegó»). Lo que no llegó se queda
        «en camino» y el traslado queda con faltantes, hasta que se marque y se confirme."""
        self._check_taller()
        fabrication = self.env['folio.stage']._get_fabrication_start()
        for transfer in self:
            if transfer.state not in ('sent', 'discrepancy'):
                raise UserError(_('El traslado %s todavía no sale.', transfer.name))
            new_lines = transfer.line_ids.filtered(lambda l: l.received and not l.processed)
            if not new_lines and transfer.state == 'sent':
                raise UserError(_('Marca en «Llegó» las piezas que recibiste.'))
            for line in new_lines:
                folio = line.folio_id.sudo()
                vals = {'custody_workshop_id': transfer.dest_workshop_id.id, 'transit_transfer_id': False}
                start = transfer.dest_workshop_id and folio.stage_id.is_queue and fabrication
                if start:
                    vals['stage_id'] = fabrication.id
                folio.write(vals)
                folio.message_post(body=_(
                    'Recibido en %(dest)s por %(user)s (traslado %(transfer)s).%(stage)s',
                    dest=self._place_name(transfer.dest_workshop_id), user=self.env.user.name,
                    transfer=transfer.name,
                    stage=_(' Pasa a «%s».', fabrication.name) if start else ''))
            new_lines.sudo().write({'processed': True})
            missing = transfer.line_ids.filtered(lambda l: not l.received)
            transfer.write({
                'state': 'discrepancy' if missing else 'received',
                'received_date': fields.Datetime.now(),
                'received_by': self.env.user.id,
            })
            if missing:
                transfer.message_post(body=Markup('%s<ul>%s</ul>') % (
                    _('Recibido con faltantes. No llegaron:'),
                    Markup().join(Markup('<li>%s</li>') % c for c in missing.folio_id.mapped('code'))))
        return True


class FolioTransferLine(models.Model):
    _name = 'folio.transfer.line'
    _description = 'Pieza en traslado'
    _order = 'id'

    _folio_uniq = models.Constraint('UNIQUE(transfer_id, folio_id)', 'La pieza ya está en este traslado.')

    transfer_id = fields.Many2one('folio.transfer', required=True, ondelete='cascade', index=True)
    folio_id = fields.Many2one('folio.folio', string='Folio', required=True, ondelete='restrict', index=True)
    cover_image = fields.Image(related='folio_id.cover_image', string='Foto')
    stage_id = fields.Many2one(related='folio_id.stage_id', string='Etapa')
    description = fields.Text(related='folio_id.description')
    received = fields.Boolean(string='Llegó', help='Márcalo al recibir la pieza.')
    processed = fields.Boolean(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not self.env.su and lines.transfer_id.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('Un traslado que ya salió no admite piezas nuevas. Haz otro traslado.'))
        return lines

    def unlink(self):
        if not self.env.su and self.transfer_id.filtered(lambda t: t.state != 'draft'):
            raise UserError(_('No se quitan piezas de un traslado que ya salió.'))
        return super().unlink()

    def write(self, vals):
        if not self.env.su:
            if set(vals) - {'received'}:
                raise UserError(_('Las piezas de un traslado no se cambian; solo se marca si llegó.'))
            if self.filtered('processed') and not vals.get('received', True):
                raise UserError(_('Esa pieza ya se recibió y no se puede desmarcar.'))
            if self.transfer_id.filtered(lambda t: t.state == 'draft'):
                raise UserError(_('Primero envía el traslado; «Llegó» se marca al recibir.'))
        return super().write(vals)
