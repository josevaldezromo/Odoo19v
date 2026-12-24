# Desarrollado por Carolina Ruiz (Corpdiam).
"""Metas por equipo: la vendedora deja de ser obligatoria y la regla de «una meta por mes» pasa a un índice que
también cubre los equipos. Se quita la restricción vieja (solo vendedora)."""


def migrate(cr, version):
    cr.execute("ALTER TABLE sales_desk_goal DROP CONSTRAINT IF EXISTS sales_desk_goal_unique_goal")
    cr.execute("ALTER TABLE sales_desk_goal DROP CONSTRAINT IF EXISTS sales_desk_goal__unique_goal")
    cr.execute("ALTER TABLE sales_desk_goal ADD COLUMN IF NOT EXISTS scope varchar")
    cr.execute("UPDATE sales_desk_goal SET scope = 'seller' WHERE scope IS NULL")
