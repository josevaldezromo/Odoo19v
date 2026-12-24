# Desarrollado por Carolina Ruiz (Corpdiam).
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Listas de Productos (y variantes) de los menús estándar: aquí se esconden los de Taller.
# Las que abren productos «de algo» (ubicación, plantilla) o las de Taller no se tocan.
PRODUCT_ACTIONS = (
    'product.product_template_action_all', 'product.product_template_action', 'product.product_normal_action',
    'product.product_normal_action_sell',
    'stock.product_template_action_product', 'stock.stock_product_normal_action', 'stock.action_product_stock_view',
    'sale.product_template_action',
    'purchase.product_normal_action_puchased', 'purchase.product_product_action',
    'account.product_product_action_sellable', 'account.product_product_action_purchasable',
    'mrp.product_template_action', 'mrp.mrp_product_variant_action',
    'approvals.product_template_action', 'approvals.product_product_action',
)


class ResCompany(models.Model):
    _inherit = 'res.company'

    product_area_enabled = fields.Boolean(
        string='Esconder productos de Taller',
        help='En las listas de Productos de esta empresa no salen los de Taller (materiales, costeo, '
             'fabricaciones, servicios). Taller la deja apagada.')


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    product_area_enabled = fields.Boolean(related='company_id.product_area_enabled', readonly=False)


class ResUsers(models.Model):
    _inherit = 'res.users'

    def _product_area_on(self):
        """¿Esta persona, en su empresa activa, ve las listas de Productos sin los de Taller?"""
        self.ensure_one()
        company = self.env.company
        if not company.sudo().product_area_enabled:
            return False
        return self._corpdiam_feature_on('product_area', company)


class ProductCategory(models.Model):
    _inherit = 'product.category'

    cd_taller_area = fields.Boolean(
        string='Productos de Taller',
        help='Esta categoría y las que cuelgan de ella son de Taller: no salen en las listas de Productos de las '
             'empresas que tienen encendido «Esconder productos de Taller».')

    @api.model
    def _cd_taller_category_ids(self):
        roots = self.sudo().search([('cd_taller_area', '=', True)])
        return self.sudo().search([('id', 'child_of', roots.ids)]).ids if roots else []


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    @api.model
    def _cd_classify_taller_products(self):
        """Acomoda en el árbol «Taller» lo que ya se sabe que es de Taller. No mueve lo que ya está ahí."""
        Template = self.sudo().with_context(active_test=False)
        cat = {key: self.env.ref('corpdiam_product_area.categ_taller_%s' % key, raise_if_not_found=False)
               for key in ('costing', 'fabrication', 'service')}
        taller_ids = self.env['product.category']._cd_taller_category_ids()
        moved = 0
        if 'workshop_kind' in Template._fields:
            for kind, key in (('fabrication', 'fabrication'), ('service', 'service')):
                products = Template.search([('workshop_kind', '=', kind), ('categ_id', 'not in', taller_ids)])
                if products and cat[key]:
                    products.write({'categ_id': cat[key].id})
                    moved += len(products)
        if 'workshop.cost.rule' in self.env and cat['costing']:
            rules = self.env['workshop.cost.rule'].sudo().with_context(active_test=False).search([])
            products = rules.product_id.product_tmpl_id.filtered(lambda t: t.categ_id.id not in taller_ids)
            products.write({'categ_id': cat['costing'].id})
            moved += len(products)
        _logger.info('Productos por área: %s productos acomodados en Taller', moved)
        return moved


class IrActionsActWindow(models.Model):
    _inherit = 'ir.actions.act_window'

    def _get_action_dict(self):
        result = super()._get_action_dict()
        if result.get('res_model') not in ('product.template', 'product.product'):
            return result
        xmlid = self.get_external_id().get(self.id)
        if xmlid not in PRODUCT_ACTIONS or not self.env.user._product_area_on():
            return result
        hidden = self.env['product.category']._cd_taller_category_ids()
        if not hidden:
            return result
        extra = "('categ_id', 'not in', %r)" % hidden
        domain = (result.get('domain') or '').strip() if isinstance(result.get('domain'), str) else result.get('domain')
        if not domain or domain == '[]':
            result['domain'] = '[%s]' % extra
        elif isinstance(domain, str) and domain.startswith('[') and domain.endswith(']'):
            # Lista de condiciones: la nuestra se suma con Y al final.
            result['domain'] = '%s, %s]' % (domain[:-1].rstrip().rstrip(','), extra)
        elif isinstance(domain, list):
            result['domain'] = domain + [('categ_id', 'not in', hidden)]
        return result
