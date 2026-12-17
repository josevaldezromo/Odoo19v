# Desarrollado por Carolina Ruiz (Corpdiam).
import base64
import csv
import io
import unicodedata

from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.phone import phone_digits

# Encabezados del export de HubSpot (español o inglés) → campo. Se comparan sin acentos ni mayúsculas.
HEADERS = {
    'hubspot_id': ('record id', 'id de registro', 'id del registro', 'id'),
    'first': ('nombre', 'first name'),
    'last': ('apellidos', 'apellido', 'last name'),
    'email': ('correo', 'correo electronico', 'email', 'e-mail'),
    'phone': ('numero de movil', 'mobile phone number', 'numero de telefono', 'phone number', 'telefono', 'movil',
              'celular'),
    'channel': ('canal',),
    'piece': ('pieza de interes', 'pieza de interes o servicio'),
    'instagram': ('usuario de instagram', 'instagram'),
    'identifier': ('identificador',),
    'referred': ('referido por',),
}


def _norm(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode()
    return ' '.join(text.lower().replace('_', ' ').split())


class SalesDeskImportContacts(models.TransientModel):
    """Carga de clientes desde el export de HubSpot (un archivo por vendedora). Se puede volver a correr: no
    duplica (ID de HubSpot, correo o teléfono) y solo llena lo que falta."""
    _name = 'sales.desk.import.contacts'
    _description = 'Importar clientes de HubSpot'

    file = fields.Binary(string='Archivo de HubSpot (CSV o Excel)', required=True)
    filename = fields.Char()
    seller_id = fields.Many2one('res.users', string='Vendedora de estos clientes', required=True,
                                domain=[('share', '=', False)])
    result = fields.Text(string='Resultado', readonly=True)

    def _rows(self):
        raw = base64.b64decode(self.file)
        name = (self.filename or '').lower()
        if name.endswith(('.xlsx', '.xlsm')):
            from openpyxl import load_workbook
            sheet = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
            values = list(sheet.iter_rows(values_only=True))
            if not values:
                return []
            header = [_norm(h) for h in values[0]]
            return [dict(zip(header, row)) for row in values[1:]]
        text = raw.decode('utf-8-sig', errors='replace')
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=',;\t')
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        rows = list(reader)
        if not rows:
            return []
        header = [_norm(h) for h in rows[0]]
        return [dict(zip(header, row)) for row in rows[1:]]

    @staticmethod
    def _pick(row, key):
        for alias in HEADERS[key]:
            value = row.get(alias)
            if value not in (None, ''):
                return str(value).strip()
        return ''

    def _option(self, kind, name):
        if not name:
            return False
        Option = self.env['crm.mkt.option'].sudo().with_context(active_test=False)
        return (Option.search([('kind', '=', kind), ('name', '=ilike', name)], limit=1)
                or Option.create({'kind': kind, 'name': name})).id

    def action_import(self):
        self.ensure_one()
        if not self.env.user.has_group('sales_team.group_sale_manager'):
            raise UserError(_('La importación la hace la gerente comercial o el administrador.'))
        rows = self._rows()
        if not rows:
            raise UserError(_('El archivo está vacío.'))
        if not any(alias in rows[0] for key in ('first', 'email', 'phone') for alias in HEADERS[key]):
            raise UserError(_('No reconozco las columnas. Debe traer al menos Nombre, Correo o Número de teléfono.'))
        Partner = self.env['res.partner'].sudo()
        created = updated = other_seller = skipped = 0
        notes = []
        for index, row in enumerate(rows, start=2):
            name = ' '.join(filter(None, [self._pick(row, 'first'), self._pick(row, 'last')]))
            email = self._pick(row, 'email').lower()
            phone = self._pick(row, 'phone')
            digits = phone_digits(phone)
            hubspot_id = self._pick(row, 'hubspot_id')
            if not (name or email or digits):
                skipped += 1
                continue
            partner = Partner.browse()
            if hubspot_id:
                partner = Partner.search([('desk_hubspot_id', '=', hubspot_id)], limit=1)
            if not partner and email:
                partner = Partner.search([('email', '=ilike', email)], limit=1)
            if not partner and len(digits) >= 10:
                partner = Partner.search([('desk_phone_digits', '=', digits)], limit=1)
            vals = {
                'name': name or email or phone, 'email': email or False, 'phone': phone or False,
                'desk_hubspot_id': hubspot_id or False,
                'desk_channel_id': self._option('channel', self._pick(row, 'channel')),
                'desk_piece_id': self._option('piece', self._pick(row, 'piece')),
                'desk_instagram': self._pick(row, 'instagram').lstrip('@') or False,
                'desk_identifier': self._pick(row, 'identifier') or False,
            }
            if partner:
                # Solo se llena lo que falta; no se pisa lo que ya capturaron en Odoo.
                partner.write({key: value for key, value in vals.items() if value and not partner[key]})
                if not partner.user_id:
                    partner.user_id = self.seller_id
                elif partner.user_id != self.seller_id:
                    other_seller += 1
                    notes.append(_('Renglón %(row)s: %(client)s ya es de %(seller)s (no se cambió).', row=index,
                                   client=partner.name, seller=partner.user_id.name))
                updated += 1
            else:
                Partner.create(dict(vals, user_id=self.seller_id.id, company_id=False))
                created += 1
        self.result = '\n'.join([_('Nuevos: %s', created), _('Ya existían (se completaron): %s', updated),
                                 _('De otra vendedora: %s', other_seller), _('Renglones vacíos: %s', skipped)]
                                + notes[:50])
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form',
                'target': 'new'}
