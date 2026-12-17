# Desarrollado por Carolina Ruiz (Corpdiam).
from odoo.fields import Command

from . import models


def grant_price_group_to_admins(env):
    """El permiso de ajustar precios empieza con los administradores de hoy; las demás
    personas autorizadas se agregan después en Cotizaciones y precios > Quién tiene acceso."""
    group = env.ref('corpdiam_sale_quote_validity.group_quote_price')
    admins = env['res.users'].search([
        ('share', '=', False), ('all_group_ids', 'in', env.ref('base.group_system').id)])
    admins -= env.ref('base.user_root')
    group.write({'user_ids': [Command.link(uid) for uid in admins.ids]})


def post_init_hook(env):
    """Cotizaciones que ya existían: su precio se calculó cuando se crearon, así que la
    vigencia corre desde su fecha de creación (las viejas quedan vencidas y se recotizan)."""
    env.cr.execute("""
        UPDATE sale_order SET price_start_date = create_date
         WHERE price_start_date IS NULL OR state IN ('draft', 'sent')
    """)
    orders = env['sale.order'].search([('state', 'in', ('draft', 'sent'))])
    orders.invalidate_recordset(['price_start_date'])
    env.add_to_compute(orders._fields['price_valid_until'], orders)
    orders.flush_recordset()
    orders._sync_validity_date()
    grant_price_group_to_admins(env)
