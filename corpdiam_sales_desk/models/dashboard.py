# Desarrollado por Carolina Ruiz (Corpdiam).
"""Tablero de desempeño (Mis ventas > Desempeño > Tablero): venta total por vendedora (monto y número), cumplimiento de
metas por vendedora y por equipo, % de cierre de los prospectos, prospectos por región (plaza) y ventas por tipo de
producto. Todo se lee con los permisos de quien abre el tablero: la gerente comercial ve sus empresas, la líder su
equipo y la vendedora lo suyo. Cada número trae los ids o el dominio para abrir la lista que lo forma."""
from collections import defaultdict
from datetime import date, datetime, time

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models

from .goal import MONTHS

NO_TYPE = 'Sin tipo'
NO_METAL = 'Sin dato de metal'
LOOSE_STONE = 'Piedra suelta (sin metal)'
NO_REGION = 'Sin región'
# Tipo de pieza a partir del nombre del producto o del grupo de joyería del Vault (el primero que aparezca).
PIECE_WORDS = [
    ('churumbela', 'Churumbela'), ('argolla', 'Argolla'), ('anillo', 'Anillo'), ('montadura', 'Anillo'),
    ('stud', 'Aretes'), ('arete', 'Aretes'), ('dije', 'Dije'), ('colgante', 'Dije'), ('collar', 'Collar'),
    ('cadena', 'Cadena'), ('pulsera', 'Pulsera'), ('mancuerna', 'Mancuernas'),
]
GEM_KINDS = {'diamond_lab': 'Diamante lab', 'diamond_nat': 'Diamante natural', 'gem': 'Gema',
             'melee': 'Melee', 'jewelry': 'Joyería'}
STONE_KINDS = ('diamond_lab', 'diamond_nat', 'gem', 'melee')
METAL_COLORS = {'yellow': 'Oro amarillo', 'white': 'Oro blanco', 'rose': 'Oro rosa', 'two_tone': 'Dos tonos'}


def _piece_from_text(text):
    text = (text or '').lower()
    for word, label in PIECE_WORDS:
        if word in text:
            return label
    return False


def _metal_from_text(text):
    """«Oro Blanco 14K», «White Gold14k», «Rose gold 18k», «Oro Amarillo 14K (Brazo) - Oro Blanco 14K(Boquilla)»…"""
    text = (text or '').lower()
    if any(word in text for word in ('platin',)):
        return 'Platino'
    if any(word in text for word in ('plata', 'silver')):
        return 'Plata'
    colors = {label for words, label in ((('blanco', 'white'), 'Oro blanco'), (('rosa', 'rose'), 'Oro rosa'),
                                         (('amarillo', 'yellow'), 'Oro amarillo'))
              if any(word in text for word in words)}
    if len(colors) > 1 or 'bicolor' in text or 'dos tonos' in text:
        return 'Dos tonos'
    if colors:
        return colors.pop()
    if 'oro' in text or 'gold' in text:
        return 'Oro'
    return False


def _ratio(part, total):
    return (part / total * 100.0) if total else 0.0


class SalesDeskDashboard(models.AbstractModel):
    _name = 'sales.desk.dashboard'
    _description = 'Tablero de desempeño de ventas'

    # ------------------------------------------------------------------ filtros
    @api.model
    def _period(self, year, month):
        today = fields.Date.context_today(self)
        year = int(year or today.year)
        month = int(month or 0)
        if month:
            start = date(year, month, 1)
            return start, start + relativedelta(months=1), '%s %s' % (MONTHS[month - 1], year)
        return date(year, 1, 1), date(year + 1, 1, 1), _('Todo %s', year)

    @api.model
    def _teams(self):
        """Equipos que puede filtrar: la gerente, los de sus empresas; la líder, los suyos; la vendedora, ninguno."""
        scope = self.env['res.users']._desk_seller_scope()
        Team = self.env['crm.team'].sudo()
        if scope is None:
            return Team.search([('company_id', 'in', self.env.companies.ids)])
        return Team.search([('user_id', '=', self.env.uid)])

    @api.model
    def _seller_filter(self, team):
        if not team:
            return []
        return [('user_id', 'in', team.crm_team_member_ids.filtered('active').user_id.ids)]

    # ------------------------------------------------------------------ ventas
    @api.model
    def _classify(self, order, lines):
        """Tipo de pieza y metal de una venta, sin que la vendedora capture nada: lo que eligió (pieza, metal), si lo
        eligió; si no, la línea principal: la joya del Vault (grupo y color de oro), la piedra suelta, las opciones de
        «+ Fabricación» (Categoría, TIPO DE METAL) o el nombre del producto."""
        main = lines.sorted(lambda l: l.price_subtotal, reverse=True)
        piece = order.desk_piece_id.name
        metal = METAL_COLORS.get(order.desk_metal_color)
        if order.desk_karat == 'platinum':
            metal = 'Platino'
        elif order.desk_karat == 'silver':
            metal = 'Plata'
        for line in main:
            product = line.product_id
            lot = line.gem_lot_id.sudo() if 'gem_lot_id' in line._fields else None
            kind = lot.gem_kind if lot else False
            if not kind and 'gem_master_kind' in product._fields:
                kind = product.sudo().gem_master_kind
            values = (line.product_no_variant_attribute_value_ids | product.product_template_attribute_value_ids)
            if not piece:
                if lot and lot.gem_kind == 'jewelry':
                    piece = _piece_from_text(lot.gem_jewelry_group) or lot.gem_jewelry_group
                elif kind in STONE_KINDS:
                    piece = GEM_KINDS[kind]
                else:
                    category = values.filtered(lambda v: v.attribute_id.name.strip().lower() in ('categoría', 'categoria'))
                    piece = _piece_from_text(category[:1].name) or category[:1].name \
                        or _piece_from_text(product.name) or _piece_from_text(line.name)
                    if not piece and (order.desk_order_type == 'service' or 'servicio' in (product.categ_id.name or '').lower()):
                        piece = 'Servicio'
            if not metal:
                if lot and lot.gem_kind == 'jewelry':
                    metal = _metal_from_text(lot.gem_gold_color) or _metal_from_text(lot.gem_metal)
                elif kind in STONE_KINDS:
                    metal = LOOSE_STONE
                else:
                    metal_value = values.filtered(lambda v: 'metal' in v.attribute_id.name.lower())
                    metal = _metal_from_text(' '.join(metal_value.mapped('name'))) or _metal_from_text(line.name)
            if piece and metal:
                break
        return piece or NO_TYPE, metal or NO_METAL

    @api.model
    def _sales(self, domain):
        Order = self.env['sale.order']
        orders = Order.search(domain)
        count = len(orders)
        amount = sum(orders.mapped('amount_total'))
        by_seller = defaultdict(lambda: {'count': 0, 'amount': 0.0, 'ids': []})
        by_type = defaultdict(lambda: {'count': 0, 'amount': 0.0, 'ids': []})
        by_metal = defaultdict(lambda: {'count': 0, 'amount': 0.0, 'ids': []})
        by_month = defaultdict(lambda: {'count': 0, 'amount': 0.0})
        lines_by_order = defaultdict(lambda: self.env['sale.order.line'])
        for line in orders.order_line.filtered(lambda l: not l.display_type and l.product_id):
            lines_by_order[line.order_id.id] |= line
        for order in orders:
            piece, metal = self._classify(order, lines_by_order[order.id])
            by_month[order.date_order.month]['count'] += 1
            by_month[order.date_order.month]['amount'] += order.amount_total
            for bucket in (by_seller[order.user_id], by_type[piece], by_metal[metal]):
                bucket['count'] += 1
                bucket['amount'] += order.amount_total
                bucket['ids'].append(order.id)

        def rows(groups, label):
            result = [dict(values, label=label(key), id=getattr(key, 'id', False),
                           count_pct=_ratio(values['count'], count), amount_pct=_ratio(values['amount'], amount))
                      for key, values in groups.items()]
            return sorted(result, key=lambda r: (-r['amount'], -r['count'], r['label']))

        return {
            'count': count,
            'amount': amount,
            'average': amount / count if count else 0.0,
            'by_seller': rows(by_seller, lambda user: user.name or _('Sin vendedora')),
            'by_type': rows(by_type, lambda name: name),
            'by_metal': rows(by_metal, lambda name: name),
            'by_month': by_month,
        }

    # ------------------------------------------------------------------ metas
    @api.model
    def _goals(self, start, end, companies, team):
        domain = [('month', '>=', start), ('month', '<', end), ('company_id', 'in', companies.ids)]
        if team:
            members = team.crm_team_member_ids.filtered('active').user_id
            domain += ['|', ('team_id', '=', team.id), ('user_id', 'in', members.ids)]
        groups = {}
        for goal in self.env['sales.desk.goal'].search(domain):
            key = (goal.scope, goal.user_id.id, goal.team_id.id, goal.measure)
            row = groups.setdefault(key, {
                'scope': goal.scope, 'measure': goal.measure, 'label': goal.name, 'user_id': goal.user_id.id,
                'team_id': goal.team_id.id, 'target': 0.0, 'achieved': 0.0, 'goal_ids': []})
            row['target'] += goal.target
            row['achieved'] += goal.achieved
            row['goal_ids'].append(goal.id)
        rows = []
        for row in groups.values():
            row['percent'] = _ratio(row['achieved'], row['target'])
            rows.append(row)
        rows.sort(key=lambda r: (-r['percent'], r['label'] or ''))
        amount_rows = [r for r in rows if r['measure'] == 'amount']
        main = [r for r in amount_rows if r['scope'] == 'team'] or [r for r in amount_rows if r['scope'] == 'seller']
        target = sum(r['target'] for r in main)
        return {
            'sellers': [r for r in rows if r['scope'] == 'seller'],
            'teams': [r for r in rows if r['scope'] == 'team'],
            'overall': _ratio(sum(r['achieved'] for r in main), target) if target else None,
        }

    @api.model
    def _monthly(self, year, by_month, companies, team):
        """Año mes por mes: lo vendido y la meta en monto (las de equipo si hay; si no, la suma de las de vendedora)."""
        Goal = self.env['sales.desk.goal']
        domain = [('month', '>=', date(year, 1, 1)), ('month', '<', date(year + 1, 1, 1)),
                  ('company_id', 'in', companies.ids), ('measure', '=', 'amount')]
        if team:
            members = team.crm_team_member_ids.filtered('active').user_id
            domain += ['|', ('team_id', '=', team.id), ('user_id', 'in', members.ids)]
        goals = Goal.search(domain)
        today = fields.Date.context_today(self)
        months = []
        for number, name in enumerate(MONTHS, start=1):
            month_goals = goals.filtered(lambda g: g.month.month == number)
            main = month_goals.filtered(lambda g: g.scope == 'team') or month_goals.filtered(lambda g: g.scope == 'seller')
            target = sum(main.mapped('target'))
            sold = by_month.get(number, {})
            amount = sold.get('amount', 0.0)
            months.append({'month': number, 'label': name[:3], 'name': name, 'amount': amount,
                           'count': sold.get('count', 0), 'target': target,
                           'percent': _ratio(amount, target) if target else None,
                           'future': date(year, number, 1) > today})
        return months

    # ------------------------------------------------------------------ prospectos
    @api.model
    def _leads(self, start, end, companies, team):
        Conversion = self.env['sales.desk.conversion']
        domain = [('date', '>=', start), ('date', '<', end), '|', ('company_id', '=', False),
                  ('company_id', 'in', companies.ids)] + self._seller_filter(team)
        rows = Conversion.search(domain)
        per_seller = defaultdict(lambda: {'open': 0, 'won': 0, 'lost': 0, 'lead_ids': []})
        for row in rows:
            bucket = per_seller[row.user_id]
            bucket[row.result] += 1
            bucket['lead_ids'].append(row.lead_id.id)
        sellers = []
        for user, values in per_seller.items():
            total = values['open'] + values['won'] + values['lost']
            sellers.append(dict(values, label=user.name, id=user.id, total=total,
                                close_rate=_ratio(values['won'], total)))
        sellers.sort(key=lambda r: (-r['close_rate'], -r['total'], r['label']))
        total = len(rows)
        won = sum(1 for row in rows if row.result == 'won')

        regions = defaultdict(lambda: {'total': 0, 'won': 0, 'lead_ids': []})
        for lead in rows.lead_id.sudo():
            label = lead.mkt_plaza_id.name or lead.state_id.name or NO_REGION
            regions[label]['total'] += 1
            regions[label]['lead_ids'].append(lead.id)
        won_ids = set(rows.filtered(lambda r: r.result == 'won').lead_id.ids)
        for values in regions.values():
            values['won'] = len(won_ids.intersection(values['lead_ids']))
        region_rows = [dict(values, label=label, pct=_ratio(values['total'], total),
                            close_rate=_ratio(values['won'], values['total']))
                       for label, values in regions.items()]
        region_rows.sort(key=lambda r: (r['label'] == NO_REGION, -r['total'], r['label']))
        return {
            'total': total,
            'won': won,
            'lost': sum(1 for row in rows if row.result == 'lost'),
            'close_rate': _ratio(won, total),
            'sellers': sellers,
            'regions': region_rows,
        }

    @api.model
    def action_open_sales(self, domain, title=''):
        action = self.env['ir.actions.act_window']._for_xml_id('corpdiam_sales_desk.sale_order_action_desk')
        action.update(name=title or _('Ventas'), domain=domain, context={})
        return action

    # ------------------------------------------------------------------ todo junto
    @api.model
    def get_data(self, year=None, month=None, company_id=None, team_id=None):
        start, end, label = self._period(year, month)
        companies = self.env.companies
        if company_id and int(company_id) in companies.ids:
            companies = companies.browse(int(company_id))
        teams = self._teams()
        team = teams.filtered(lambda t: t.id == int(team_id or 0))
        sales_domain = [('state', '=', 'sale'), ('company_id', 'in', companies.ids),
                        ('date_order', '>=', fields.Datetime.to_string(datetime.combine(start, time.min))),
                        ('date_order', '<', fields.Datetime.to_string(datetime.combine(end, time.min)))] + self._seller_filter(team)
        today = fields.Date.context_today(self)
        sales = self._sales(sales_domain)
        by_month = sales.pop('by_month')
        return {
            'period': {'label': label, 'year': start.year, 'month': int(month or 0),
                       'years': list(range(today.year - 2, today.year + 1))},
            'months': [{'id': i + 1, 'label': name} for i, name in enumerate(MONTHS)],
            'currency_id': companies[:1].currency_id.id,
            'companies': [{'id': c.id, 'label': c.name, 'color': c.color or 0} for c in self.env.companies],
            'company_id': companies.id if len(companies) == 1 and len(self.env.companies) > 1 else 0,
            'teams': [{'id': t.id, 'label': t.name} for t in teams.filtered(lambda t: t.company_id in companies)],
            'team_id': team.id or 0,
            'sales_domain': sales_domain,
            'sales': sales,
            'monthly': [] if month else self._monthly(start.year, by_month, companies, team),
            'goals': self._goals(start, end, companies, team),
            'leads': self._leads(start, end, companies, team),
        }
