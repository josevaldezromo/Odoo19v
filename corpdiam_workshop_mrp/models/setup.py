# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.fields import Command

# Estaciones de Taller (centros de trabajo). Se crean una sola vez y luego se editan en
# Fabricación > Configuración > Centros de trabajo (nombre, minutos, taller, empleados).
# (clave, nombre, taller, tipo, etapa del folio, minutos estándar)
STATIONS = [
    ('VAL', 'Validación de Taller', None, 'validation', 'stage_workshop', 20),
    ('RND', 'Diseño / Render', None, 'render', 'stage_design', 120),
    ('RES', 'Impresión / Resina', 'mss', 'resin', 'stage_printing', 60),
    ('CST', 'Casteo', 'mss', 'casting', 'stage_casting', 60),
    ('FRF', 'Fabricación · Reforma', 'rfm', 'fabrication', 'stage_fabrication', 480),
    ('FMS', 'Fabricación · Mississippi', 'mss', 'fabrication', 'stage_fabrication', 480),
    ('MMS', 'Montado / Engaste · Mississippi', 'mss', 'setting', 'stage_setting', 180),
    ('MRF', 'Montado / Engaste · Reforma', 'rfm', 'setting', 'stage_setting', 180),
    ('AMS', 'Acabados · Mississippi', 'mss', 'finishing', 'stage_finishing', 60),
    ('ARF', 'Acabados · Reforma', 'rfm', 'finishing', 'stage_finishing', 60),
    ('ROD', 'Rodinado / Platinado', 'mss', 'plating', 'stage_finishing', 30),
    ('QC', 'Control de calidad', None, 'quality', 'stage_done', 15),
    ('DRA', 'Check Dra', None, 'quality', 'stage_done', 15),
    ('ADM', 'Check Admin', None, 'quality', 'stage_done', 10),
    ('LPE', 'Listo para entrega (LPE)', None, 'ready', 'stage_delivered', 10),
]
# Orden de la plantilla general; la clave alterna es la misma estación en el otro taller.
TEMPLATE = [('VAL', None), ('RND', None), ('RES', None), ('CST', None), ('FRF', 'FMS'), ('MMS', 'MRF'),
            ('AMS', 'ARF'), ('ROD', None), ('QC', None), ('DRA', None), ('ADM', None), ('LPE', None)]
STAGE_XMLIDS = ['stage_workshop', 'stage_design', 'stage_printing', 'stage_casting', 'stage_fabrication',
                'stage_setting', 'stage_finishing', 'stage_done', 'stage_delivered']


class FolioWorkshop(models.Model):
    _inherit = 'folio.workshop'

    warehouse_id = fields.Many2one('stock.warehouse', string='Almacén de Taller',
                                   help='Almacén de la empresa Taller donde se fabrica (MSS o RFM).')


class ResCompany(models.Model):
    _inherit = 'res.company'

    workshop_stations_enabled = fields.Boolean(
        string='Estaciones de fabricación', default=True,
        help='Empresa Taller: al autorizar una pieza se crea su orden de fabricación con estaciones, tiempos y joyeros. '
             'Apagado: el folio se mueve de etapa a mano, como antes.')
    workshop_weight_photo_required = fields.Boolean(
        string='Peso con foto', default=True,
        help='Después de casteo y de fabricación, Taller (Anahí) pesa la pieza con la foto de la báscula, con el '
             'folio y el sobre visibles; la siguiente estación espera. Queda en Folios > Taller > Pesos.')
    workshop_render_reminder = fields.Boolean(
        string='Recordar el render a la vendedora', default=True,
        help='Cuando Taller manda un render, la vendedora recibe una tarea con fecha para enseñárselo al cliente y '
             'registrar su respuesta; sin esa aprobación la pieza no pasa a resina/casteo.')
    workshop_template_bom_id = fields.Many2one(
        'mrp.bom', string='Plantilla general de Taller',
        help='Lista de materiales con las estaciones que se usa cuando la fabricación no tiene plantilla propia.')

    def _workshop_mrp_setup(self):
        """Crea (si faltan) las etapas nuevas, las estaciones y la plantilla general del Taller."""
        Stage = self.env['folio.stage'].sudo()
        stages = {xmlid: self.env.ref('corpdiam_folio.%s' % xmlid, raise_if_not_found=False) or Stage
                  for xmlid in STAGE_XMLIDS}
        workshops = {'mss': self.env.ref('corpdiam_folio.workshop_mss'), 'rfm': self.env.ref('corpdiam_folio.workshop_rfm')}
        for company in self.sudo():
            for key, workshop in workshops.items():
                if not workshop.warehouse_id:
                    workshop.warehouse_id = self.env['stock.warehouse'].sudo().search(
                        [('company_id', '=', company.id), ('code', '=', workshop.code)], limit=1)
            Workcenter = self.env['mrp.workcenter'].sudo().with_company(company)
            centers = {}
            for code, name, shop, kind, stage_xmlid, minutes in STATIONS:
                center = Workcenter.search([('workshop_station_code', '=', code), ('company_id', '=', company.id)], limit=1)
                if not center:
                    center = Workcenter.create({
                        'name': name, 'code': code, 'workshop_station_code': code, 'company_id': company.id,
                        'workshop_id': workshops[shop].id if shop else False, 'station_kind': kind,
                        'folio_stage_id': stages.get(stage_xmlid, Stage).id, 'workshop_default_minutes': minutes})
                centers[code] = center
            for code, alt in TEMPLATE:
                if alt and alt in centers:
                    centers[code].alternative_workcenter_ids |= centers[alt]
            if not company.workshop_template_bom_id:
                company.workshop_template_bom_id = company._workshop_create_template(_('Plantilla general'), centers)
        return True

    def _workshop_template_product(self):
        self.ensure_one()
        Product = self.env['product.product'].sudo()
        return Product.search([('default_code', '=', 'TLR-FOLIO'), ('company_id', '=', self.id)], limit=1) or Product.create({
            'name': _('Pieza en Taller (folio)'), 'default_code': 'TLR-FOLIO', 'type': 'consu',
            'is_storable': False, 'company_id': self.id, 'sale_ok': False, 'purchase_ok': False})

    def _workshop_create_template(self, name, centers, template=TEMPLATE):
        """Plantilla = lista de materiales sin componentes, solo con las estaciones en orden."""
        self.ensure_one()
        template = [(code, alt) for code, alt in template if code in centers]
        product = self._workshop_template_product()
        return self.env['mrp.bom'].sudo().create({
            'product_tmpl_id': product.product_tmpl_id.id, 'company_id': self.id, 'type': 'normal',
            'code': name,
            'operation_ids': [Command.create({
                'name': centers[code].name, 'workcenter_id': centers[code].id, 'sequence': (index + 1) * 10,
                'time_mode': 'manual', 'time_cycle_manual': centers[code].workshop_default_minutes,
            }) for index, (code, _alt) in enumerate(template)],
        })
