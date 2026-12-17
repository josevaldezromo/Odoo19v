# Desarrollado por Carolina Ruiz (Corpdiam).
def migrate(cr, version):
    """El mínimo de la descripción baja de 150 a 100 caracteres (solo donde seguía el valor de antes)."""
    cr.execute("UPDATE res_company SET folio_min_description_length = 100 "
               "WHERE folio_min_description_length = 150")
