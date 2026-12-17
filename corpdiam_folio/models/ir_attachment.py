# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, api, models
from odoo.exceptions import UserError

# Campos que, si cambian, alteran qué archivo es o a qué documento pertenece.
_CONTENT_KEYS = frozenset({'datas', 'raw', 'db_datas', 'store_fname'})
_PROTECTED_KEYS = _CONTENT_KEYS | {'url', 'type', 'res_model', 'res_id', 'res_field'}


class IrAttachment(models.Model):
    """Los archivos de un folio (fotos, renders) quedan como registro de lo acordado:
    nadie los borra ni los reemplaza. El administrador de folios puede quitar una foto
    solo desde el folio, y queda anotado en el historial (FolioFolio.write)."""
    _inherit = 'ir.attachment'

    def _folio_locked(self):
        # res_field: copias técnicas de campos imagen (p. ej. la miniatura de portada),
        # no son las fotos que suben las personas.
        return self.filtered(lambda a: a.res_model == 'folio.folio' and a.res_id and not a.res_field)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            folio_ids = {v['res_id'] for v in vals_list if v.get('res_model') == 'folio.folio' and v.get('res_id')}
            if folio_ids:
                self.env['folio.folio'].browse(folio_ids)._check_user_can_edit()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and _PROTECTED_KEYS.intersection(vals):
            for att in self.sudo()._folio_locked():
                for fname in _PROTECTED_KEYS.intersection(vals):
                    if fname in _CONTENT_KEYS or att[fname] != vals[fname]:
                        raise UserError(_(
                            'El archivo «%s» pertenece a un folio y no se puede reemplazar ni '
                            'mover: queda como registro de lo acordado.', att.name))
        return super().write(vals)

    def unlink(self):
        if not self.env.su and not self.env.context.get('folio_admin_photo_removal'):
            locked = self.sudo()._folio_locked()
            if locked:
                raise UserError(_(
                    'El archivo «%s» pertenece a un folio y no se puede borrar: queda como '
                    'registro de lo acordado. Si se subió por error, pide al administrador '
                    'que lo quite desde la sección Fotos del folio.', locked[0].name))
        return super().unlink()

