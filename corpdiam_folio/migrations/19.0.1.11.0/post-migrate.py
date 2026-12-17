# Desarrollado por Carolina Ruiz (Corpdiam).
def migrate(cr, version):
    """Orden real del proceso: Impresión / Resina va antes de Fabricación (Casteo y Acabados son
    etapas nuevas que crea el archivo de datos). Solo si nadie lo cambió a mano."""
    cr.execute("""
        UPDATE folio_stage SET sequence = 25
         WHERE sequence = 40
           AND id = (SELECT res_id FROM ir_model_data WHERE module = 'corpdiam_folio' AND name = 'stage_printing')
    """)
