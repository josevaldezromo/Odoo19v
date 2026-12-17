# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo import _, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    # ---- De Taller a la clienta: revisión de Valeria, entrega de la vendedora y sobre de regreso
    logistics_handoff_enabled = fields.Boolean(
        string='Revisión de piezas y sobre de regreso',
        help='Cuando Taller termina una pieza, la encargada del material (Valeria) la revisa con checklist y foto '
             'y la marca «Listo para entrega»; la vendedora la entrega con su comprobante y regresa el sobre. '
             'Apagado: la pieza queda lista en cuanto Taller la termina, como antes.')
    logistics_envelope_days = fields.Integer(
        string='Días para regresar el sobre', default=2,
        help='Después de entregar, la vendedora tiene estos días para regresar el sobre a Valeria.')
    logistics_commission_needs_envelope = fields.Boolean(
        string='Comisión hasta que regrese el sobre', default=True,
        help='La comisión de una venta con fabricación no se aprueba ni se paga hasta que la pieza está entregada '
             'y Valeria recibió el sobre (con el módulo de Comisiones).')

    # ---- Recepciones por origen (Taller, Corpdiam, proveedores)
    logistics_receipts_enabled = fields.Boolean(
        string='Recepciones por origen',
        help='Lo que llega de Taller y de Corpdiam entra a su propia ubicación de recepción; de ahí se pasa a '
             'Existencias. Lo de proveedores sigue su recepción normal.')
    logistics_corpdiam_company_id = fields.Many2one(
        'res.company', string='Recibe de (Corpdiam)',
        help='Empresa del grupo que le surte piedras y piezas (Corpdiam, con Itzel).')
    logistics_taller_location_id = fields.Many2one('stock.location', string='Ubicación «Recibido de Taller»',
                                                   readonly=True)
    logistics_corpdiam_location_id = fields.Many2one('stock.location', string='Ubicación «Recibido de Corpdiam»',
                                                     readonly=True)
    logistics_taller_type_id = fields.Many2one('stock.picking.type', string='Operación «Recibir de Taller»',
                                               readonly=True)
    logistics_corpdiam_type_id = fields.Many2one('stock.picking.type', string='Operación «Recibir de Corpdiam»',
                                                 readonly=True)
    logistics_putaway_type_id = fields.Many2one('stock.picking.type', string='Operación «Pasar a Existencias»',
                                                readonly=True)

    # ---- Melees por cajón
    logistics_melee_enabled = fields.Boolean(
        string='Melees por cajón',
        help='Los melees que llegan de Corpdiam en quilates se cuentan en piezas al recibirlos y se guardan por '
             'tamaño en su cajón (con código), con aviso cuando quedan pocos.')
    logistics_melee_location_id = fields.Many2one('stock.location', string='Ubicación «Cajones de melees»',
                                                  readonly=True)

    # ---- Vendidos y resurtidos
    logistics_restock_enabled = fields.Boolean(
        string='Vendidos y resurtidos',
        help='Lo que más se vende por categoría y periodo, listas de favoritos y la solicitud de compra para '
             'resurtir el stock.')
    logistics_top_n = fields.Integer(string='Cuántos en el top', default=5)

    # ------------------------------------------------------------------ preparación
    def _logistics_warehouse(self, strict=True):
        self.ensure_one()
        warehouse = self.env['stock.warehouse'].sudo().search([('company_id', '=', self.id)], order='sequence, id',
                                                              limit=1)
        if not warehouse and strict:
            raise UserError(_('La empresa %s no tiene almacén en Inventario. Créalo primero (Inventario > '
                              'Configuración > Almacenes).', self.name))
        return warehouse

    def _logistics_location(self, name, parent):
        """La ubicación interna con ese nombre bajo «parent»; si no existe, se crea."""
        Location = self.env['stock.location'].sudo()
        return Location.search([('name', '=', name), ('location_id', '=', parent.id), ('company_id', '=', self.id)],
                               limit=1) or Location.create({'name': name, 'usage': 'internal',
                                                            'location_id': parent.id, 'company_id': self.id})

    def _logistics_receipts_setup(self):
        """Ubicaciones «Recibido de Taller» y «Recibido de Corpdiam» (fuera de Existencias: no se venden hasta
        que Valeria las pasa) y sus operaciones. No toca lo que ya existe."""
        PickingType = self.env['stock.picking.type'].sudo()
        for company in self.sudo():
            warehouse = company._logistics_warehouse()
            vals = {}
            if not company.logistics_taller_location_id:
                vals['logistics_taller_location_id'] = company._logistics_location(
                    _('Recibido de Taller'), warehouse.view_location_id).id
            if not company.logistics_corpdiam_location_id:
                vals['logistics_corpdiam_location_id'] = company._logistics_location(
                    _('Recibido de Corpdiam'), warehouse.view_location_id).id
            if vals:
                company.write(vals)
            receipt = warehouse.in_type_id
            if not company.logistics_taller_type_id:
                company.logistics_taller_type_id = PickingType.create({
                    'name': _('Recibir de Taller'), 'code': 'incoming', 'sequence_code': 'RTL',
                    'warehouse_id': warehouse.id, 'company_id': company.id, 'sequence': (receipt.sequence or 1) + 1,
                    'default_location_dest_id': company.logistics_taller_location_id.id})
            if not company.logistics_corpdiam_type_id:
                company.logistics_corpdiam_type_id = PickingType.create({
                    'name': _('Recibir de Corpdiam'), 'code': 'incoming', 'sequence_code': 'RCD',
                    'warehouse_id': warehouse.id, 'company_id': company.id, 'sequence': (receipt.sequence or 1) + 2,
                    'default_location_dest_id': company.logistics_corpdiam_location_id.id})
            if not company.logistics_putaway_type_id:
                company.logistics_putaway_type_id = PickingType.create({
                    'name': _('Pasar a Existencias'), 'code': 'internal', 'sequence_code': 'PEX',
                    'warehouse_id': warehouse.id, 'company_id': company.id,
                    'default_location_src_id': company.logistics_corpdiam_location_id.id,
                    'default_location_dest_id': warehouse.lot_stock_id.id})
            if not company.logistics_corpdiam_company_id and 'workshop_supplier_company_id' in company._fields:
                company.logistics_corpdiam_company_id = company.workshop_supplier_company_id
        return True

    def _logistics_melee_setup(self):
        """«Cajones de melees» dentro de Existencias (lo que hay en los cajones se puede usar en los sobres)."""
        for company in self.sudo():
            if not company.logistics_melee_location_id:
                warehouse = company._logistics_warehouse()
                company.logistics_melee_location_id = company._logistics_location(_('Cajones de melees'),
                                                                                  warehouse.lot_stock_id)
        return True

    def _logistics_partner_origin(self, partner):
        """'taller' / 'corpdiam' si el contacto es esa empresa del grupo; si no, 'supplier'."""
        self.ensure_one()
        commercial = partner.commercial_partner_id
        if not commercial:
            return 'supplier'
        taller = self.env['res.company'].sudo().search([('is_workshop_company', '=', True)], limit=1)
        if taller and commercial == taller.partner_id:
            return 'taller'
        corpdiam = self.sudo().logistics_corpdiam_company_id
        if corpdiam and commercial == corpdiam.partner_id:
            return 'corpdiam'
        return 'supplier'

    def action_logistics_putaway(self):
        """Traslados «Pasar a Existencias» de la empresa activa (de «Recibido de…» a Existencias o Showroom)."""
        self.ensure_one()
        picking_type = self.sudo().logistics_putaway_type_id
        if not picking_type:
            raise UserError(_('Enciende «Recepciones por origen» para %s en Ajustes > Taller.', self.name))
        return {
            'type': 'ir.actions.act_window', 'name': _('Pasar a Existencias'), 'res_model': 'stock.picking',
            'view_mode': 'list,form', 'domain': [('picking_type_id', '=', picking_type.id)],
            'context': {'default_picking_type_id': picking_type.id, 'restricted_picking_type_code': 'internal'},
            'help': _('<p class="o_view_nocontent_smiling_face">Pasa a Existencias lo que recibiste</p><p>Lo que llega '
                      'de Taller y de Corpdiam queda en «Recibido de…»; las vendedoras lo ven cuando lo pasas a '
                      'Existencias (o a Showroom).</p>'),
        }
