# -*- coding: utf-8 -*-
from html import escape
from odoo import http
from odoo.http import request


class CorpdiamLaredoVoucherController(http.Controller):

    @http.route("/corpdiam/laredo/<int:delivery_id>/nota_pago", type="http", auth="user")
    def laredo_nota_pago(self, delivery_id, **kwargs):
        rec = request.env["corpdiam.laredo.delivery"].sudo().browse(int(delivery_id))
        if not rec.exists():
            return request.make_response("Nota de Pago no encontrada.", status=404)

        if (rec.total_transport_usd or 0.0) <= 0:
            rec.action_populate_and_calculate()

        st_labels = {"draft": "Programada", "notified": "Efectivo Solicitado", "paid": "Pagado"}
        st_lbl = st_labels.get(rec.state, rec.state or "")
        guides = ", ".join(rec.shipment_ids.mapped("name")) or "—"
        min_badge = '<span class="badge-warn">Mínimo Prorrateado Aplicado</span>' if rec.applied_minimum else ""

        rows_html = []
        for idx, ln in enumerate(rec.line_ids, start=1):
            desc = escape(ln.description or (ln.lot_id.name if ln.lot_id else "Pieza"))
            guide_nm = escape(ln.shipment_id.name if ln.shipment_id else "—")
            sis = escape(ln.sister_company or "CORP")
            rows_html.append(
                f"<tr>"
                f"<td>{idx}</td>"
                f"<td class='mono'>{guide_nm}</td>"
                f"<td>{desc}</td>"
                f"<td><span class='pill'>{sis}</span></td>"
                f"<td class='num'>${ln.piece_cost_usd:,.2f}</td>"
                f"<td class='num bold'>${ln.transport_usd:,.2f}</td>"
                f"</tr>"
            )
        if not rows_html:
            rows_html.append("<tr><td colspan='6' style='text-align:center;color:#777;padding:18px;'>Sin piezas registradas en esta entrega.</td></tr>")

        html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8"/>
<title>Nota de Pago · {escape(rec.name)}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background:#f5f4f0; color:#1c1b1f; margin:0; padding:24px; }}
  .sheet {{ max-width:820px; margin:0 auto; background:#fff; border:1px solid #e6e2d8; border-radius:14px; padding:32px; box-shadow:0 8px 28px rgba(0,0,0,.06); }}
  .top {{ display:flex; justify-content:space-between; align-items:flex-start; gap:16px; border-bottom:2px solid #1c1b1f; padding-bottom:16px; margin-bottom:20px; }}
  .brand {{ font-size:11px; letter-spacing:.14em; text-transform:uppercase; color:#8b7355; font-weight:700; }}
  h1 {{ margin:4px 0 4px; font-size:22px; }}
  .meta {{ font-size:12.5px; color:#555; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  .badge {{ display:inline-block; padding:4px 10px; border-radius:999px; font-size:11.5px; font-weight:700; background:#1c1b1f; color:#fff; }}
  .badge-warn {{ display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:600; background:#fef3c7; color:#92400e; margin-left:6px; }}
  .kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:22px; }}
  .kpi {{ border:1px solid #ece8df; border-radius:10px; padding:12px 14px; background:#faf9f6; }}
  .kpi .lbl {{ font-size:10.5px; text-transform:uppercase; letter-spacing:.06em; color:#6b665c; font-weight:600; }}
  .kpi .val {{ font-size:18px; font-weight:800; margin-top:4px; color:#1c1b1f; }}
  .kpi.total {{ background:#1c1b1f; border-color:#1c1b1f; }}
  .kpi.total .lbl {{ color:#d4c4ab; }}
  .kpi.total .val {{ color:#fff; }}
  table {{ width:100%; border-collapse:collapse; font-size:12.5px; margin-bottom:22px; }}
  th {{ text-align:left; font-size:10.5px; text-transform:uppercase; letter-spacing:.06em; color:#6b665c; border-bottom:1.5px solid #dcd6ca; padding:8px; }}
  td {{ padding:9px 8px; border-bottom:1px solid #f0ece3; }}
  .num {{ text-align:right; font-variant-numeric:tabular-nums; }}
  .bold {{ font-weight:700; }}
  .pill {{ display:inline-block; padding:2px 8px; border-radius:6px; font-size:11px; font-weight:600; background:#f1ede4; color:#5a4a33; }}
  .sigs {{ display:grid; grid-template-columns:1fr 1fr; gap:36px; margin-top:34px; }}
  .sig {{ border-top:1px solid #999; padding-top:8px; text-align:center; font-size:12px; color:#555; }}
  .foot {{ margin-top:22px; padding-top:12px; border-top:1px dashed #dcd6ca; font-size:11px; color:#777; display:flex; justify-content:space-between; }}
  .actions {{ max-width:820px; margin:0 auto 14px; display:flex; justify-content:flex-end; gap:8px; }}
  .btn {{ border:none; border-radius:8px; padding:9px 16px; font-size:13px; font-weight:600; cursor:pointer; background:#1c1b1f; color:#fff; }}
  @media print {{ body {{ background:#fff; padding:0; }} .actions {{ display:none; }} .sheet {{ box-shadow:none; border:none; padding:12px; }} }}
</style>
</head>
<body>
  <div class="actions">
    <button class="btn" onclick="window.print()">Imprimir / Guardar PDF</button>
  </div>
  <div class="sheet">
    <div class="top">
      <div>
        <div class="brand">CORPDIAM · Nota de Pago Interna (Referencia)</div>
        <h1>Transporte Laredo {rec.rate_pct or 1.5}% · <span class="mono">{escape(rec.name)}</span></h1>
        <div class="meta">Fecha Entrega MTY: <strong>{escape(rec.delivery_date.isoformat() if rec.delivery_date else '—')}</strong> · Guías: <strong>{escape(guides)}</strong> {min_badge}</div>
      </div>
      <div style="text-align:right;">
        <span class="badge">{escape(st_lbl)}</span>
        <div class="meta" style="margin-top:6px;">Valor base piezas: <strong>${rec.total_piece_cost_usd:,.2f} USD</strong></div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="lbl">CORPDIAM</div><div class="val">${rec.total_corp_usd:,.2f} USD</div></div>
      <div class="kpi"><div class="lbl">DIDIAMANT</div><div class="val">${rec.total_didi_usd:,.2f} USD</div></div>
      <div class="kpi"><div class="lbl">BORNMINE</div><div class="val">${rec.total_born_usd:,.2f} USD</div></div>
      <div class="kpi total"><div class="lbl">Total Transporte</div><div class="val">${rec.total_transport_usd:,.2f} USD</div></div>
    </div>
    {f'<div class="meta" style="margin-bottom:14px;">DIDIAMANT CDMX: <strong>${rec.total_dc_usd:,.2f} USD</strong></div>' if rec.total_dc_usd else ''}

    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>Guía</th>
          <th>Pieza / Concepto</th>
          <th>Empresa</th>
          <th class="num">Valor Pieza (USD)</th>
          <th class="num">Transporte (USD)</th>
        </tr>
      </thead>
      <tbody>
        {''.join(rows_html)}
      </tbody>
    </table>

    <div class="sigs">
      <div class="sig">Solicitó · Área de Logística</div>
      <div class="sig">Autorizó / Entregó Efectivo · Finanzas</div>
    </div>

    <div class="foot">
      <span>Documento interno de referencia · <strong>No genera asiento contable</strong></span>
      <span>Generado por Odoo CORPDIAM</span>
    </div>
  </div>
</body>
</html>"""
        return request.make_response(html, headers=[("Content-Type", "text/html; charset=utf-8")])
