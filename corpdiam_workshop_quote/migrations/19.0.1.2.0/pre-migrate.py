# Desarrollado por Carolina Ruiz (Corpdiam).
def migrate(cr, version):
    # Las líneas ya cotizadas se quedan como se cobraron: «Lo entrega la empresa» nace en falso
    # para ellas (si no, Odoo lo calcularía y un diamante ya cobrado pasaría a $0).
    cr.execute("ALTER TABLE workshop_quote_cost_line ADD COLUMN IF NOT EXISTS supplied_by_company boolean")
    cr.execute("UPDATE workshop_quote_cost_line SET supplied_by_company = false WHERE supplied_by_company IS NULL")
