# Desarrollado por Carolina Ruiz (Corpdiam).
def migrate(cr, version):
    """La vigencia del precio de Taller baja de 48 a 24 horas (solo donde seguía el valor de antes)."""
    cr.execute("UPDATE res_company SET quote_validity_hours = 24 WHERE quote_validity_hours = 48")
