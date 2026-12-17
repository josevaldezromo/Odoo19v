# Desarrollado por Carolina Ruiz (Corpdiam).
import re

PHONE_CHARS = re.compile(r'^[\d\s\-\+\(\)\.]+$')


def phone_digits(value):
    """Solo los dígitos del número, sin lada de país de México: «+52 1 (492) 123-4567» → «4921234567».
    Así se encuentra igual con o sin +52, espacios o guiones."""
    digits = re.sub(r'\D', '', value or '')
    if len(digits) > 10 and digits.startswith('52'):
        digits = digits[2:]
        if len(digits) == 11 and digits.startswith('1'):  # celular viejo: +52 1 …
            digits = digits[1:]
    return digits


def looks_like_phone(value):
    """Lo que se escribió en el buscador parece un teléfono (al menos 6 dígitos y nada más que números y signos)."""
    return bool(value) and bool(PHONE_CHARS.match(value.strip())) and len(re.sub(r'\D', '', value)) >= 6
