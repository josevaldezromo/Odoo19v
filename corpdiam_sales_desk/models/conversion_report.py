# Desarrollado por Carolina Ruiz (Corpdiam).
"""V12 · Conversión por vendedora: sus prospectos del CRM (en contacto, cerrados y perdidos) y su % de cierre por mes.
Cerrado y perdido cuentan igual que en el tablero de Marketing: el «Estado del lead» de Marketing (Cerrado,
Perdido…) o el Ganado/Perdido de Odoo. Un renglón por prospecto; el % de cierre es el promedio de 100 (cerrado) y 0 (no cerrado), así que en cualquier corte
(vendedora, mes, canal) da cerrados ÷ prospectos."""
from odoo import fields, models, tools

RESULTS = [('open', 'En contacto'), ('won', 'Cerrado'), ('lost', 'Perdido')]


class SalesDeskConversion(models.Model):
    _name = 'sales.desk.conversion'
    _description = 'Conversión por vendedora'
    _auto = False
    _order = 'date desc'
    _rec_name = 'lead_id'

    lead_id = fields.Many2one('crm.lead', string='Prospecto', readonly=True)
    user_id = fields.Many2one('res.users', string='Vendedora', readonly=True)
    company_id = fields.Many2one('res.company', string='Empresa', readonly=True)
    channel_id = fields.Many2one('crm.mkt.option', string='Canal', readonly=True)
    date = fields.Date(string='Fecha de entrada', readonly=True)
    result = fields.Selection(RESULTS, string='Resultado', readonly=True)
    open_count = fields.Integer(string='En contacto', readonly=True)
    won_count = fields.Integer(string='Cerrados', readonly=True)
    lost_count = fields.Integer(string='Perdidos', readonly=True)
    close_rate = fields.Float(string='% de cierre', readonly=True, aggregator='avg')
    won_amount = fields.Float(string='Monto cerrado', readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT l.id AS id, l.id AS lead_id, l.user_id, l.company_id, l.mkt_channel_id AS channel_id,
                       COALESCE(l.mkt_entry_date, l.create_date::date) AS date,
                       r.result,
                       CASE WHEN r.result = 'open' THEN 1 ELSE 0 END AS open_count,
                       CASE WHEN r.result = 'won' THEN 1 ELSE 0 END AS won_count,
                       CASE WHEN r.result = 'lost' THEN 1 ELSE 0 END AS lost_count,
                       CASE WHEN r.result = 'won' THEN 100.0 ELSE 0.0 END AS close_rate,
                       CASE WHEN r.result = 'won' THEN COALESCE(l.expected_revenue, 0)
                            ELSE 0 END AS won_amount
                  FROM crm_lead l
                  CROSS JOIN LATERAL (SELECT CASE
                        WHEN l.won_status = 'won' OR l.mkt_won THEN 'won'
                        WHEN l.won_status = 'lost' OR l.mkt_lost THEN 'lost'
                        ELSE 'open' END AS result) r
                 WHERE l.user_id IS NOT NULL AND (l.active OR l.won_status = 'lost' OR l.mkt_lost)
            )""")
