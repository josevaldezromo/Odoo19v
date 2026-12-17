# Desarrollado por Carolina Ruiz (Corpdiam).
"""Datos del tablero de Marketing y ventas. Todo sale de los contactos del CRM (crm.lead) y de
«Resultados por mes» (pauta y cifras de resúmenes). Cada renglón trae los ids de sus contactos para
abrir la lista en crudo desde el tablero."""
import re
from collections import defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

from .crm_lead import MANAGER
from .mkt_month import MONTHS
from .mkt_option import ORIGINS

ORIGIN_LABELS = dict(ORIGINS + [('unknown', 'Sin clasificar')])
ORIGIN_ORDER = ['paid', 'organic', 'referral', 'no_appointment', 'other', 'unknown']
NONE = 'Sin capturar'
RESULTS = {
    'won': lambda r: r['won'],
    'with_amount': lambda r: r['won'] and r['amount'] > 0,
    'without_amount': lambda r: r['won'] and r['amount'] <= 0,
    'open': lambda r: not r['won'] and not r['lost'],
    'lost': lambda r: r['lost'],
    'qualified': lambda r: r.get('qualified'),
}


def _phone_key(phone):
    digits = re.sub(r'\D', '', phone or '')
    return digits[-10:] if len(digits) >= 8 else ''


def _ratio(a, b):
    return (a / b) if b else 0.0


class CrmLeadMktDashboard(models.Model):
    _inherit = 'crm.lead'

    # ------------------------------------------------------------------ entrada
    @api.model
    def mkt_dashboard_data(self, params=None):
        if not self.env.user.has_group(MANAGER):
            raise AccessError(_('El tablero de Marketing es solo para la administradora de Marketing.'))
        params = params or {}
        today = fields.Date.context_today(self)
        # Las empresas activas en el selector de Odoo (como el resto de Odoo): así el tablero y la lista
        # en crudo siempre cuadran.
        user_companies = self.env.companies.filtered('crm_mkt_dashboard_enabled')
        hidden_companies = (self.env.user.company_ids - self.env.companies).filtered('crm_mkt_dashboard_enabled')
        companies = user_companies
        if params.get('company_ids'):
            companies = companies.filtered(lambda c: c.id in params['company_ids'])
        Lead = self.with_context(active_test=False, allowed_company_ids=(companies or user_companies).ids or
                                 self.env.companies.ids)
        year = int(params.get('year') or today.year)
        month = int(params.get('month') or 0)
        date_from = date(year, month or 1, 1)
        date_to = date_from + relativedelta(months=1 if month else 12)

        company_domain = [('company_id', 'in', companies.ids + [False])] if not params.get('company_ids') \
            else [('company_id', 'in', companies.ids)]
        filters = []
        for key, field in (('plaza_id', 'mkt_plaza_id'), ('channel_id', 'mkt_channel_id'),
                           ('piece_id', 'mkt_piece_id'), ('user_id', 'user_id'), ('lead_type_id', 'mkt_lead_type_id'),
                           ('status_id', 'mkt_status_id')):
            if key in params and params[key] is not None and params[key] != '':
                filters.append((field, '=', params[key] or False))
        if params.get('origin'):
            filters.append(('mkt_origin', '=', params['origin']))

        period_domain = company_domain + [('mkt_entry_date', '>=', date_from), ('mkt_entry_date', '<', date_to)]
        raw = self._mkt_read(Lead, period_domain + filters)
        leads, duplicates = self._mkt_dedupe(raw)
        year_leads, _dups = self._mkt_dedupe(self._mkt_read(Lead, company_domain + [
            ('mkt_entry_date', '>=', date(year, 1, 1)), ('mkt_entry_date', '<', date(year + 1, 1, 1))]))

        thresholds = {c.id: c.crm_mkt_qualified_budget for c in companies}
        default_threshold = self.env.company.crm_mkt_qualified_budget
        for lead in leads + year_leads:
            lead['qualified'] = bool(lead['budget']) and lead['budget'] >= thresholds.get(lead['company_id'], default_threshold)
        # Filtro por resultado (clic en «Marcados cerrado», «Cerrados con monto», «En proceso»…).
        result = params.get('result')
        if result in RESULTS:
            leads = [lead for lead in leads if RESULTS[result](lead)]

        months = self.env['crm.mkt.month'].search([
            ('company_id', 'in', companies.ids), ('month', '>=', date(year, 1, 1)), ('month', '<', date(year + 1, 1, 1))])
        monthly = self._mkt_monthly(year, year_leads, months, today)
        in_period = [m for m in monthly if (not month or m['month'] == month)]
        kpis = self._mkt_kpis(in_period)

        open_statuses = self.env['crm.mkt.option'].search([('kind', '=', 'status'), ('mkt_bucket', '=', 'open')])
        status_cols = [{'id': s.id, 'label': s.name} for s in open_statuses]
        detail = self._mkt_detail(leads, duplicates, raw)
        data = {
            'period': {
                'year': year, 'month': month,
                'label': ('%s %s' % (MONTHS[month - 1], year)) if month else _('Año %s', year),
                'partial': date_from <= today < date_to,
                'cut': fields.Date.to_string(min(today, date_to - relativedelta(days=1))),
                'options': self._mkt_period_options(Lead, company_domain, today),
            },
            'companies': [{'id': c.id, 'name': c.name} for c in user_companies],
            'hidden_companies': hidden_companies.mapped('name'),
            'company_ids': params.get('company_ids') or [],
            'currency': self.env.company.currency_id.name or 'MXN',
            'kpis': kpis,
            'monthly': monthly,
            'detail': detail,
            'by_plaza': self._mkt_group(leads, 'plaza'),
            'by_piece': self._mkt_group(leads, 'piece'),
            'by_channel': self._mkt_group(leads, 'channel'),
            'by_origin': self._mkt_group(leads, 'origin', order=ORIGIN_ORDER),
            'by_status': self._mkt_group(leads, 'status'),
            'by_user': self._mkt_group(leads, 'user'),
            'by_company': self._mkt_by_company(leads, months, month),
            'channel_origin': self._mkt_matrix(leads, 'channel', 'origin',
                                               [{'id': o, 'label': ORIGIN_LABELS[o]} for o in ORIGIN_ORDER]),
            'channel_pending': self._mkt_matrix(leads, 'channel', 'status', status_cols, prune=True),
            'user_origin': self._mkt_matrix(leads, 'user', 'origin',
                                            [{'id': o, 'label': ORIGIN_LABELS[o]} for o in ORIGIN_ORDER]),
            'user_pending': self._mkt_matrix(leads, 'user', 'status', status_cols, prune=True),
            'origin_cards': {o: self._mkt_origin_card(leads, o, kpis if o == 'paid' else None)
                             for o in ('paid', 'organic')},
            'closings_by_month': self._mkt_closings_by_month(Lead, company_domain + filters),
            'filters': self._mkt_filter_options(),
            'qualified_budget': default_threshold,
            'raw_views': {
                'list': self.env.ref('corpdiam_crm_marketing_dashboard.crm_lead_view_list_mkt_raw').id,
                'pivot': self.env.ref('corpdiam_crm_marketing_dashboard.crm_lead_view_pivot_mkt_raw').id,
                'search': self.env.ref('corpdiam_crm_marketing_dashboard.crm_lead_view_search_mkt_raw').id,
            },
        }
        data['quality'] = self._mkt_quality(leads, duplicates, in_period)
        data['tips'] = self._mkt_tips(data)
        return data

    # ------------------------------------------------------------------ lectura
    @api.model
    def _mkt_read(self, Lead, domain):
        fnames = ['name', 'partner_name', 'contact_name', 'email_from', 'phone', 'company_id', 'user_id',
                  'mkt_plaza_id', 'mkt_channel_id', 'mkt_piece_id', 'mkt_status_id', 'mkt_lead_type_id',
                  'mkt_origin', 'mkt_won', 'mkt_lost', 'mkt_budget', 'mkt_hubspot_id', 'mkt_entry_date',
                  'date_closed']
        records = Lead.search(domain, order='mkt_entry_date, id')
        amounts = {r.id: r.mkt_amount for r in records.sudo()}
        rows = []
        for r in records.read(fnames):
            rel = lambda f: (r[f][0], r[f][1]) if r[f] else (False, NONE)
            rows.append({
                'id': r['id'],
                'email': (r['email_from'] or '').strip().lower(),
                'phone': _phone_key(r['phone']),
                'company_id': r['company_id'] and r['company_id'][0],
                'company': rel('company_id'),
                'plaza': rel('mkt_plaza_id'),
                'channel': rel('mkt_channel_id'),
                'piece': rel('mkt_piece_id'),
                'status': rel('mkt_status_id'),
                'user': rel('user_id') if r['user_id'] else (False, _('Sin responsable')),
                'origin': (r['mkt_origin'] or 'unknown', ORIGIN_LABELS[r['mkt_origin'] or 'unknown']),
                'won': r['mkt_won'],
                'lost': r['mkt_lost'],
                'amount': amounts.get(r['id'], 0.0) or 0.0,
                'budget': r['mkt_budget'] or 0.0,
                'hubspot': bool(r['mkt_hubspot_id']),
                'entry': r['mkt_entry_date'],
                'closed_on': r['date_closed'] and r['date_closed'].date(),
            })
        return rows

    @api.model
    def _mkt_dedupe(self, rows):
        """Contactos únicos: el mismo correo o teléfono en la misma empresa cuenta una vez (se queda el
        primero; si alguno de los repetidos está cerrado, se queda el cerrado)."""
        seen, unique, duplicates = {}, [], []
        for row in rows:
            keys = [k for k in (('e', row['email']) if row['email'] else None,
                                ('p', row['phone']) if row['phone'] else None) if k]
            first = next((seen[(row['company_id'],) + k] for k in keys if (row['company_id'],) + k in seen), None)
            if first is None:
                unique.append(row)
                for k in keys:
                    seen[(row['company_id'],) + k] = row
                continue
            if row['won'] and not first['won']:
                unique[unique.index(first)] = row
                duplicates.append(first)
                for k in keys:
                    seen[(row['company_id'],) + k] = row
            else:
                duplicates.append(row)
        return unique, duplicates

    # ------------------------------------------------------------------ agregados
    @staticmethod
    def _mkt_stats(rows):
        won = [r for r in rows if r['won']]
        with_amount = [r for r in won if r['amount'] > 0]
        amount = sum(r['amount'] for r in with_amount)
        return {
            'contacts': len(rows),
            'won': len(won),
            'won_pct': _ratio(len(won), len(rows)) * 100,
            'with_amount': len(with_amount),
            'without_amount': len(won) - len(with_amount),
            'amount': amount,
            'ticket': _ratio(amount, len(with_amount)),
            'qualified': sum(1 for r in rows if r.get('qualified')),
            'ids': [r['id'] for r in rows],
            'won_ids': [r['id'] for r in won],
        }

    @classmethod
    def _mkt_group(cls, rows, key, order=None):
        groups = defaultdict(list)
        labels = {}
        for row in rows:
            k, label = row[key]
            groups[k].append(row)
            labels[k] = label
        result = []
        for k, items in groups.items():
            result.append(dict(cls._mkt_stats(items), key=k, label=labels[k]))
        if order:
            result.sort(key=lambda g: order.index(g['key']) if g['key'] in order else 99)
        else:
            result.sort(key=lambda g: (-g['amount'], -g['won'], -g['contacts'], g['label']))
        return result

    @staticmethod
    def _mkt_matrix(rows, row_key, col_key, columns, prune=False):
        """prune: quita las columnas sin ningún contacto (estados que nadie tiene)."""
        if prune:
            used = {row[col_key][0] for row in rows}
            columns = [c for c in columns if c['id'] in used]
        table = defaultdict(lambda: defaultdict(list))
        labels = {}
        for row in rows:
            rk, rlabel = row[row_key]
            labels[rk] = rlabel
            table[rk][row[col_key][0]].append(row['id'])
        col_ids = [c['id'] for c in columns]
        result = []
        for rk, cells in table.items():
            result.append({
                'key': rk, 'label': labels[rk],
                'cells': [{'count': len(cells.get(c, [])), 'ids': cells.get(c, [])} for c in col_ids],
                'total': sum(len(v) for v in cells.values()),
            })
        result.sort(key=lambda r: (-r['total'], r['label']))
        return {'columns': columns, 'rows': result}

    @api.model
    def _mkt_monthly(self, year, year_leads, months, today):
        by_month = defaultdict(list)
        for lead in year_leads:
            by_month[lead['entry'].month].append(lead)
        records = defaultdict(lambda: self.env['crm.mkt.month'])
        for rec in months:
            records[rec.month.month] |= rec
        result = []
        for m in range(1, 13):
            if date(year, m, 1) > today:
                break
            stats = self._mkt_stats(by_month.get(m, []))
            recs = records[m]
            # Por empresa: si el resumen trae la cifra, manda el resumen; si no, lo que dicen los contactos.
            sales = closings = qualified = 0
            reported = False
            companies = set(recs.company_id.ids) | {l['company_id'] for l in by_month.get(m, [])}
            for cid in companies:
                rec = recs.filtered(lambda r: r.company_id.id == cid)
                mine = self._mkt_stats([l for l in by_month.get(m, []) if l['company_id'] == cid])
                sales += rec.reported_sales or mine['amount']
                closings += rec.reported_closings or mine['won']
                qualified += rec.reported_qualified or mine['qualified']
                reported = reported or bool(rec.reported_sales or rec.reported_closings or rec.reported_qualified)
            spend = sum(recs.mapped('ad_spend'))
            result.append({
                'month': m, 'label': MONTHS[m - 1], 'short': MONTHS[m - 1][:3],
                'partial': date(year, m, 1) <= today < date(year, m, 1) + relativedelta(months=1),
                'ad_spend': spend, 'agency_fee': sum(recs.mapped('agency_fee')),
                'has_spend': bool(recs.filtered('ad_spend')),
                'sales': sales, 'detail_amount': stats['amount'], 'closings': closings, 'qualified': qualified,
                'contacts': stats['contacts'], 'reported': reported,
                'spend_per_qualified': _ratio(spend, qualified),
                'record_ids': recs.ids,
                'ids': stats['ids'],
            })
        return result

    @staticmethod
    def _mkt_kpis(months):
        spend = sum(m['ad_spend'] for m in months)
        sales = sum(m['sales'] for m in months)
        closings = sum(m['closings'] for m in months)
        qualified = sum(m['qualified'] for m in months)
        return {
            'sales': sales, 'ad_spend': spend, 'agency_fee': sum(m['agency_fee'] for m in months),
            'closings': closings, 'qualified': qualified,
            'spend_per_qualified': _ratio(spend, qualified),
            'spend_per_closing': _ratio(spend, closings),
            'roas': _ratio(sales, spend),
            'has_spend': any(m['has_spend'] for m in months),
        }

    def _mkt_detail(self, leads, duplicates, raw):
        stats = self._mkt_stats(leads)
        won = [r for r in leads if r['won']]
        return dict(stats,
                    raw=len(raw),
                    duplicates=len(duplicates), duplicate_ids=[r['id'] for r in duplicates],
                    no_hubspot=sum(1 for r in leads if not r['hubspot']),
                    won_with_date=sum(1 for r in won if r['closed_on']),
                    open=sum(1 for r in leads if not r['won'] and not r['lost']),
                    open_ids=[r['id'] for r in leads if not r['won'] and not r['lost']],
                    qualified_ids=[r['id'] for r in leads if r.get('qualified')])

    def _mkt_origin_card(self, leads, origin, kpis):
        rows = [r for r in leads if r['origin'][0] == origin]
        stats = self._mkt_stats(rows)
        channels = self._mkt_group(rows, 'channel')
        top = max(channels, key=lambda g: g['contacts']) if channels else None
        return dict(stats, label=ORIGIN_LABELS[origin],
                    share=_ratio(len(rows), len(leads)) * 100,
                    top_channel=top and '%s · %s' % (top['label'], top['contacts']),
                    ad_spend=kpis['ad_spend'] if kpis else None)

    def _mkt_by_company(self, leads, months, month):
        groups = self._mkt_group(leads, 'company')
        for g in groups:
            recs = months.filtered(lambda r: r.company_id.id == g['key'] and (not month or r.month.month == month))
            g['ad_spend'] = sum(recs.mapped('ad_spend'))
            g['roas'] = _ratio(g['amount'], g['ad_spend'])
        return groups

    def _mkt_closings_by_month(self, Lead, domain):
        """Cierres por fecha de cierre (todo el archivo, no solo el periodo), como «Ventas por fecha de cierre»."""
        rows = [r for r in self._mkt_read(Lead, domain + [('mkt_won', '=', True)])]
        groups = defaultdict(list)
        for r in rows:
            key = (r['closed_on'].year, r['closed_on'].month) if r['closed_on'] else (0, 0)
            groups[key].append(r)
        result = []
        for key in sorted(groups, reverse=True):
            items = groups[key]
            stats = self._mkt_stats(items)
            label = '%s %s' % (MONTHS[key[1] - 1], key[0]) if key[0] else _('Sin fecha de cierre')
            result.append(dict(stats, label=label))
        return result[:13]

    def _mkt_period_options(self, Lead, company_domain, today):
        first = Lead.search(company_domain + [('mkt_entry_date', '!=', False)], order='mkt_entry_date', limit=1)
        start_year = min(first.mkt_entry_date.year if first else today.year, today.year)
        options = []
        for y in range(today.year, start_year - 1, -1):
            options.append({'year': y, 'month': 0, 'label': _('Año %s', y)})
            last = today.month if y == today.year else 12
            for m in range(last, 0, -1):
                partial = y == today.year and m == today.month
                options.append({'year': y, 'month': m,
                                'label': '%s%s %s' % (MONTHS[m - 1], _(' (parcial)') if partial else '', y)})
        return options

    def _mkt_filter_options(self):
        Option = self.env['crm.mkt.option']
        opts = lambda kind: [{'id': o.id, 'label': o.name} for o in Option.search([('kind', '=', kind)])]
        users = self.env['crm.lead'].with_context(active_test=False).search(
            [('user_id', '!=', False), ('mkt_entry_date', '!=', False)]).user_id
        return {
            'plaza': opts('plaza'), 'channel': opts('channel'), 'piece': opts('piece'),
            'lead_type': opts('lead_type'),
            'status': opts('status'),
            'origin': [{'id': o, 'label': ORIGIN_LABELS[o]} for o in ORIGIN_ORDER],
            'user': [{'id': u.id, 'label': u.name} for u in users.sorted('name')],
        }

    # ------------------------------------------------------------------ control y avisos
    def _mkt_quality(self, leads, duplicates, months):
        def check(label, rows, hint, level='warning'):
            return {'label': label, 'count': len(rows), 'ids': [r['id'] for r in rows], 'hint': hint,
                    'level': level if rows else 'ok'}
        won = [r for r in leads if r['won']]
        checks = [
            check(_('Duplicados retirados'), duplicates,
                  _('Mismo correo o teléfono en la misma empresa: cuentan una sola vez.'), 'info'),
            check(_('Sin origen (ni tipo de lead ni canal que lo indique)'),
                  [r for r in leads if r['origin'][0] == 'unknown'],
                  _('Captura el «Tipo de lead»: sin él no se puede comparar pauta contra orgánico.')),
            check(_('Sin canal'), [r for r in leads if not r['channel'][0]], _('Captura el «Canal».')),
            check(_('Sin plaza'), [r for r in leads if not r['plaza'][0]], _('Captura la «Plaza».')),
            check(_('Sin pieza de interés'), [r for r in leads if not r['piece'][0]], _('Captura la «Pieza de interés».')),
            check(_('Sin estado del lead'), [r for r in leads if not r['status'][0]], _('Captura el «Estado del lead».')),
            check(_('Sin responsable'), [r for r in leads if not r['user'][0]], _('Asigna la asesora.')),
            check(_('Sin budget'), [r for r in leads if not r['budget']],
                  _('Sin budget no se puede saber si es calificado.'), 'info'),
            check(_('Cerrados sin monto'), [r for r in won if r['amount'] <= 0],
                  _('Liga la venta de Odoo al lead o captura el «Monto reportado».'), 'danger'),
            check(_('Cerrados sin fecha de cierre'), [r for r in won if not r['closed_on']],
                  _('Sin fecha no salen en «Ventas por fecha de cierre».'), 'info'),
            check(_('Sin ID de HubSpot'), [r for r in leads if not r['hubspot']],
                  _('Normal en los que nacen en Odoo; sirve para cruzar con los exports de HubSpot.'), 'info'),
        ]
        missing_spend = [m['label'] for m in months if not m['has_spend']]
        checks.append({'label': _('Meses sin pauta capturada'), 'count': len(missing_spend), 'ids': [],
                       'hint': ', '.join(missing_spend) or _('Todos los meses tienen pauta.'),
                       'level': 'warning' if missing_spend else 'ok', 'months': True})
        return checks

    def _mkt_tips(self, data):
        tips = []
        detail = data['detail']
        if not detail['contacts']:
            return [{'title': _('Sin contactos'), 'text': _('No hay contactos en este periodo con estos filtros.')}]
        unknown = next((g for g in data['by_origin'] if g['key'] == 'unknown'), None)
        if unknown and unknown['contacts']:
            tips.append({'title': _('Origen'), 'ids': unknown['ids'], 'text': _(
                '%(n)s de %(t)s contactos quedaron sin clasificar por origen (%(p)s%%). Captura el tipo de lead '
                'para comparar pauta contra orgánico.', n=unknown['contacts'], t=detail['contacts'],
                p=round(_ratio(unknown['contacts'], detail['contacts']) * 100))})
        channels = data['by_channel']
        if channels:
            top = max(channels, key=lambda g: g['contacts'])
            row = next((r for r in data['channel_origin']['rows'] if r['key'] == top['key']), None)
            paid = row['cells'][0]['count'] if row else 0
            tips.append({'title': top['label'], 'ids': top['ids'], 'text': _(
                'Es el canal con más contactos (%(n)s). %(paid)s de %(n)s tienen origen de pauta identificado.',
                n=top['contacts'], paid=paid)})
            pending = max(data['channel_pending']['rows'], key=lambda r: sum(c['count'] for c in r['cells']),
                          default=None)
            if pending and sum(c['count'] for c in pending['cells']):
                tips.append({'title': _('Seguimiento'),
                             'ids': [i for c in pending['cells'] for i in c['ids']], 'text': _(
                    '%(ch)s concentra %(n)s contactos por atender, cotizando o en seguimiento.',
                    ch=pending['label'], n=sum(c['count'] for c in pending['cells']))})
            best = [g for g in channels if g['contacts'] >= 3 and g['won']]
            if best:
                b = max(best, key=lambda g: g['won_pct'])
                tips.append({'title': _('Mejor conversión'), 'ids': b['won_ids'], 'text': _(
                    '%(ch)s cierra el %(p)s%% de sus contactos (%(w)s de %(n)s).', ch=b['label'],
                    p=round(b['won_pct'], 1), w=b['won'], n=b['contacts'])})
        if detail['without_amount']:
            tips.append({'title': _('Montos'), 'ids': [], 'text': _(
                '%s cierres no tienen monto: no entran en ventas ni en ticket promedio.', detail['without_amount'])})
        users = [g for g in data['by_user'] if g['key']]
        if users:
            u = max(data['user_pending']['rows'], key=lambda r: sum(c['count'] for c in r['cells']), default=None)
            if u and u['key'] and sum(c['count'] for c in u['cells']):
                tips.append({'title': _('Área comercial'), 'ids': [i for c in u['cells'] for i in c['ids']], 'text': _(
                    '%(u)s tiene %(n)s contactos abiertos por atender.', u=u['label'],
                    n=sum(c['count'] for c in u['cells']))})
        kpis = data['kpis']
        if not kpis['has_spend']:
            tips.append({'title': _('Pauta'), 'ids': [], 'text': _(
                'No hay inversión en pauta capturada para el periodo: captúrala en «Resultados por mes» para ver '
                'pauta por cierre y ventas sobre pauta.')})
        return tips
