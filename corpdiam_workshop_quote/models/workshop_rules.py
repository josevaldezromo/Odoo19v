# Desarrollado por Carolina Ruiz (Corpdiam).
"""Reglas de calendario de Taller (dic-2026): días hábiles, exprés por fecha y colchón."""
from datetime import timedelta

SATURDAY, SUNDAY = 5, 6


def business_days_until(start, end):
    """Días hábiles (lunes a viernes) después de «start» hasta «end», incluido."""
    if not start or not end or end <= start:
        return 0
    days, current = 0, start
    while current < end:
        current += timedelta(days=1)
        if current.weekday() < SATURDAY:
            days += 1
    return days


def express_limit(company, piece_type):
    """Días hábiles debajo de los cuales una pieza es exprés (0 = regla apagada)."""
    company = company.sudo()
    if not piece_type:
        return 0  # sin tipo de pieza no se adivina
    if piece_type == 'design':
        return company.workshop_express_design_days
    return company.workshop_express_line_days


def is_express_by_date(company, piece_type, date, today):
    limit = express_limit(company, piece_type)
    return bool(limit and date and business_days_until(today, date) < limit)


def skip_sunday(date, company):
    """La meta interna no cae en domingo: se adelanta al sábado."""
    if date and company.sudo().workshop_buffer_skip_sunday and date.weekday() == SUNDAY:
        return date - timedelta(days=1)
    return date
