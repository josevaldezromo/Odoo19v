# Desarrollado por Carolina Ruiz (Corpdiam).
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    _folio_prefix_uniq = models.Constraint(
        'UNIQUE(folio_prefix)',
        'Ya existe otra empresa con ese prefijo de folio.',
    )

    folio_prefix = fields.Char(
        string='Prefijo de folio',
        copy=False,
        help='Prefijo temporal del folio que asigna esta empresa (B, V, D, T). '
             'Solo mayúsculas y números, hasta 5 caracteres. Debe ser único en el grupo.',
    )
    folio_min_description_length = fields.Integer(
        string='Mínimo de caracteres en la descripción',
        default=100,
        help='Para pasar un folio de esta empresa a taller, la descripción debe tener al '
             'menos estos caracteres.',
    )

    folio_board_delivered_days = fields.Integer(
        string='Días que se ven las piezas entregadas',
        default=8,
        help='En los tableros, una pieza entregada se ve con «Entregado hace N días» y deja de '
             'verse al llegar a estos días. Sigue existiendo: se busca en Folios o en el Catálogo.',
    )

    folio_catalog_curated = fields.Boolean(
        string='Catálogo de diseños elegido por Taller', default=True,
        help='En el Catálogo de diseños salen solo las piezas que Taller agrega desde el folio. Apagado: salen '
             'todos los folios, como antes.')

    folio_board_buttons_enabled = fields.Boolean(
        string='Botones de empresa en el tablero por etapa', default=True,
        help='Arriba del tablero por etapa, un botón por empresa (DIDI, DIDI CDMX, BORN, TALLER…) que filtra sus '
             'piezas. Solo filtran: no cambian nada.')
    folio_board_label = fields.Char(
        string='Nombre corto en el tablero',
        help='Con este nombre sale el botón de la empresa en el tablero por etapa (por ejemplo «DIDI CDMX»). '
             'Vacío: la empresa no tiene botón.')

    folio_marks_enabled = fields.Boolean(
        string='Marcas de colores en el folio', default=True,
        help='Semipreciosa (amarillo), pieza externa (azul), oro a entregar (verde) y grabado (naranja), '
             'como la columna A del Drive de Taller. Se encienden solas al leer la descripción.')

    @api.constrains('folio_board_delivered_days')
    def _check_folio_board_delivered_days(self):
        for company in self:
            if company.folio_board_delivered_days < 1:
                raise ValidationError(_('Las piezas entregadas deben verse al menos 1 día en el tablero.'))

    @api.constrains('folio_prefix')
    def _check_folio_prefix_format(self):
        for company in self:
            if company.folio_prefix and not re.fullmatch(r'[A-Z0-9]{1,5}', company.folio_prefix):
                raise ValidationError(_(
                    'El prefijo de folio debe tener de 1 a 5 caracteres, solo mayúsculas y números.'
                ))

    def _get_folio_sequence(self):
        """Devuelve (y crea si falta) la secuencia de folios de la empresa."""
        self.ensure_one()
        Sequence = self.env['ir.sequence'].sudo()
        sequence = Sequence.search([
            ('code', '=', 'folio.folio'),
            ('company_id', '=', self.id),
        ], limit=1)
        if not sequence:
            sequence = Sequence.create({
                'name': 'Folio - %s' % self.name,
                'code': 'folio.folio',
                'company_id': self.id,
                'prefix': self.folio_prefix,
                'padding': 5,
                'number_next': 1,
                'number_increment': 1,
                'implementation': 'standard',
            })
        return sequence

    def write(self, vals):
        res = super().write(vals)
        if 'folio_prefix' in vals:
            # El cambio de prefijo aplica solo a folios nuevos; los existentes no se tocan.
            sequences = self.env['ir.sequence'].sudo().search([
                ('code', '=', 'folio.folio'),
                ('company_id', 'in', self.ids),
            ])
            for sequence in sequences:
                sequence.write({'prefix': sequence.company_id.folio_prefix or False})
        return res
