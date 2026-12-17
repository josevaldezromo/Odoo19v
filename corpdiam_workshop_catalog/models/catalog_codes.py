# Desarrollado por Carolina Ruiz (Corpdiam).
"""Catálogo de Taller («Variables según el producto», dic-2026): familias, variables y opciones con
sus códigos, y cómo se reconocen por nombre en los productos que ya existen.

Todo se compara con normalize_text (sin acentos, minúsculas, solo palabras): «3/4» → «3 4»,
«Media Caña» → «media cana», «1.8 mm» → «1 8 mm». Por eso las palabras clave van escritas así.
"""
import re

from odoo.addons.corpdiam_folio.models.folio_tag import NOT_APPLY, normalize_text

FAMILIES = [
    ('S', 'Solitario'), ('M', 'Moño'), ('TRE', 'Trecillo'), ('TI', 'Tiffany'), ('H', 'Halo'),
    ('P', 'Pavé'), ('CRU', 'Cruzado'), ('LD', 'Lady Di'), ('CA', 'Catedral'), ('PE', 'Petite'),
    ('TYY', 'Tú y Yo'), ('TO', 'Torcido'), ('D', 'Diseño'), ('CH', 'Churumbela'), ('AR', 'Argolla'),
    ('DJ', 'Dije'), ('ST', 'Studs'), ('CAD', 'Cadena'), ('PUL', 'Pulsera'), ('TB', 'Tennis Bracelet'),
    ('TN', 'Tennis Necklace'), ('ART', 'Aretes'), ('DIS', 'Joyería de diseño'),
]

# Familia por nombre del producto o del «Tipo de anillo» (el primero que aparece gana).
FAMILY_WORDS = [
    ('tennis bracelet', 'TB'), ('tennis necklace', 'TN'), ('churumbela', 'CH'), ('argolla', 'AR'),
    ('studs', 'ST'), ('dije', 'DJ'), ('dijes', 'DJ'), ('cadena', 'CAD'), ('pulsera', 'PUL'),
    ('aretes', 'ART'), ('lady di', 'LD'), ('tu y yo', 'TYY'), ('trecillo', 'TRE'), ('tiffany', 'TI'),
    ('halo', 'H'), ('catedral', 'CA'), ('petite', 'PE'), ('cruzado', 'CRU'), ('torcido', 'TO'),
    ('mono', 'M'), ('solitario', 'S'), ('pave', 'P'), ('diseno', 'D'),
]

# Variable por nombre del atributo: el nombre completo tiene que EMPEZAR con estas palabras.
VARIABLE_WORDS = [
    ('churumbelas tipo de montado', 'TC'), ('tipo de montado churumbela', 'TC'),
    ('cobertura', 'CP'), ('tamano de piedra churumbela', 'TP'),
    ('tipo de anillo', 'TA'), ('tipo de brazo', 'BB'), ('brazo', 'BB'),
    ('tipo de boquilla', 'CB'), ('boquilla', 'CB'),
    ('numero de unas', 'DU'), ('tipo una', 'ETU'), ('tipo de una', 'ETU'),
    ('ancho de brazo', 'FG'), ('grosor', 'FG'),
    ('tamano de meeles para pave', 'TMP'), ('tamano de melees para pave', 'TMP'),
    ('tipo de meeles para pave', 'TIMP'), ('tipo de melees para pave', 'TIMP'),
    ('tamano de meeles para halo', 'TMH'), ('tamano de melees para halo', 'TMH'),
    ('tipo meeles para halo', 'TIMH'), ('tipo de meeles para halo', 'TIMH'),
    ('pave', 'GP'), ('halo', 'HH'), ('tipo de montado', 'ITP'),
    ('tipo de piedra', 'PD'), ('tipo de metal', 'MAT'), ('color de oro', 'MAT'),
    ('corte de piedras', 'CORTE'), ('estilo argolla', 'EST'), ('acabados argolla', 'ACA'), ('ancho argolla', 'ANCHO'),
    ('diamante argolla', 'DIA'), ('cantidad de piedras', 'CANT'), ('cantidad de diamantes', 'CANT'),
    ('tamano de diamante', 'CT'), ('talla', 'TALLA'), ('cortes diamante', 'CORTE'),
]
VARIABLES = {
    'TA': 'Tipo de anillo', 'BB': 'Brazo', 'CB': 'Boquilla', 'DU': 'Número de uñas', 'ETU': 'Tipo de uña',
    'FG': 'Grosor', 'GP': 'Pavé', 'HH': 'Halo', 'ITP': 'Tipo de montado', 'TC': 'Tipo de churumbela',
    'CP': 'Cobertura', 'TP': 'Tamaño de piedra', 'PD': 'Tipo de piedra', 'MAT': 'Material',
    'EST': 'Estilo de argolla', 'ACA': 'Acabado', 'ANCHO': 'Ancho', 'DIA': 'Diamantes', 'CANT': 'Cantidad de piedras',
    'TMP': 'Tamaño de melees (pavé)', 'TIMP': 'Tipo de melees (pavé)', 'TMH': 'Tamaño de melees (halo)',
    'TIMH': 'Tipo de melees (halo)', 'CT': 'Tamaño del centro (ct)', 'TALLA': 'Talla', 'CORTE': 'Corte',
}
# Orden del código de configuración: S-BAL-CPRED-DU4-ETU1-FG1-…
CODE_ORDER = ['BB', 'CB', 'DU', 'ETU', 'FG', 'GP', 'HH', 'ITP', 'TC', 'CP', 'TP', 'PD', 'EST', 'ACA', 'MAT']

# Opción por variable: palabras (normalizadas) que tiene que contener el texto antes de «:».
VALUE_WORDS = {
    'TA': [(word, code) for word, code in FAMILY_WORDS],
    'BB': [('setting dos aguas', 'BSDA'), ('setting', 'BPSET'), ('predeterminado', 'BPRED'),
           ('alambre', 'BAL'), ('dos aguas', 'BDA'), ('media cana', 'BMC'), ('mono', 'BMO'),
           ('cuadrado', 'BCUA'), ('plano', 'BCUA'), ('pave', 'BPV'), ('lady di', 'BLD'), ('catedral', 'BCAT'),
           ('petite', 'BPE'), ('tu y yo', 'BTYY'), ('cruzado', 'BCRU'), ('personalizado', 'BPZ'),
           ('tiffany', 'BPRED')],
    'CB': [('predeterminad', 'CPRED'), ('cintillo', 'CCIN'), ('bisel', 'CBI'), ('canasta', 'CCA'),
           ('halo', 'CHL'), ('personalizad', 'CPZ')],
    'ETU': [('no aplica', 'ETU0'), ('boleada', 'ETU1'), ('personalizada', 'ETU2')],
    'GP': [('no aplica', 'GP0'), ('medio brazo', 'GP1'), ('3 3 2 2 1 1', 'GP3'), ('3 2 1', 'GP2'),
           ('3 4', 'GP5'), ('doble', 'GP6'), ('triple', 'GP7'), ('en u', 'GP8'), ('infinito', 'GP9'),
           ('canal', 'GP10')],
    'HH': [('no aplica', 'HH0'), ('hidden', 'HH2'), ('doble', 'HH4'), ('cuadrado', 'HH3'),
           ('redondo', 'HH1'), ('pera', 'HH5')],
    'ITP': [('no aplica', 'ITP0'), ('compartido', 'ITP2'), ('predeterminado', 'ITP1'), ('tradicional', 'ITP1')],
    'TC': [('poste doble', 'P2'), ('tradicional', 'T'), ('compartid', 'C'), ('en u', 'U'), ('canal', 'CA'),
           ('poste', 'P1'), ('bisel', 'B'), ('canasta', 'CAN'), ('diseno', 'D')],
    'CP': [('un cuarto', 'CP4'), ('1 4', 'CP4'), ('medio', 'CP1'), ('tres cuartos', 'CP2'), ('3 4', 'CP2'),
           ('completa', 'CP3'), ('personaliz', 'CP5')],
    'PD': [('natural', 'PDN'), ('lab', 'PDL'), ('moissan', 'PDM'), ('zirconia', 'PDM'), ('gema', 'PDG'),
           ('color', 'PDG')],
    'EST': [('media cana', 'MC'), ('plana', 'PL'), ('cuadrada', 'PL'), ('doble acabado', 'DA'),
            ('incrustado', 'DI'), ('torno', 'CU'), ('didiamant', 'DD'), ('diadiamant', 'DD'),
            ('milgrain', 'MG'), ('carrucha', 'MG'), ('golpeada', 'GP'), ('dos agua', 'AG'), ('diseno', 'DS')],
    'ACA': [('espejo', 'ES'), ('pulido', 'ES'), ('matte', 'MT'), ('doble', 'DA'), ('canal', 'CN'),
            ('golpeada', 'GP')],
}
# Grosor por número (mm).
FG_BY_MM = {1.8: 'FG1', 2.3: 'FG2', 2.0: 'FG3', 1.5: 'FG4', 2.4: 'FG5', 2.5: 'FG6', 1.7: 'FG7', 1.3: 'FG8',
            1.4: 'FGPRED'}
# «Ninguno» / «N/A» en estas variables es la opción «No aplica» del catálogo.
ZERO_CODES = {'DU': 'DU0', 'ETU': 'ETU0', 'GP': 'GP0', 'HH': 'HH0', 'ITP': 'ITP0'}
NONE_WORDS = {'no aplica', 'ninguno', 'ninguna', 'n a', 'na', 'no', 'sin'}
# Variables cuyas opciones llevan código; las demás (talla, corte, tamaños) se revisan por número o vacío.
CODED_VARIABLES = ['TA', 'BB', 'CB', 'DU', 'ETU', 'FG', 'GP', 'HH', 'ITP', 'TC', 'CP', 'TP', 'PD', 'MAT', 'EST', 'ACA']
ENGLISH_GOLD = [('yellow gold', 'oro amarillo'), ('white gold', 'oro blanco'), ('rose gold', 'oro rosa')]
TP_BY_CT = {0.01: 'TP01', 0.02: 'TP02', 0.03: 'TP03', 0.05: 'TP05'}

NUMBER = re.compile(r'\d+(?:[.,]\d+)?|[.,]\d+')


def first_number(text):
    """«Predeterminado (1.8 mm)» → 1.8; «.05 ct» → 0.05; sin número → None."""
    match = NUMBER.search(text or '')
    return float(match.group(0).replace(',', '.')) if match else None


def option_label(name):
    """El texto antes de «:» (las opciones traen explicación: «Bisel: la piedra rodeada…»)."""
    return (name or '').partition(':')[0]


def is_empty_option(name):
    text = normalize_text(option_label(name))
    return text in NOT_APPLY - {'otro', 'otra', 'no aplica'} or not text.strip()


def _words_match(text, words):
    padded = ' %s ' % text
    for word, code in words:
        if ' %s ' % word in padded or (len(word) > 4 and word in text):
            return code
    return None


def family_from_text(text):
    return _words_match(normalize_text(text), FAMILY_WORDS)


def variable_code(attribute_name):
    text = normalize_text(attribute_name)
    for words, code in VARIABLE_WORDS:
        if text == words or text.startswith(words + ' ') or text.startswith(words + 's'):
            return code
    return None


def material_code(name):
    """«Oro Amarillo 14K (Brazo) - Oro Blanco 14K(Boquilla)» → OBA14; «Oro Rosa 18K / Oro Blanco 14K» → OR18OB14."""
    text = re.sub(r'([a-z])(\d)', r'\1 \2', normalize_text(name))   # «rosa14k» → «rosa 14k»
    for english, spanish in ENGLISH_GOLD:
        text = text.replace(english, spanish)
    if 'platino' in text and 'oro' not in text:
        return 'PT'
    karats = re.findall(r'\b(\d\d)k\b', text)
    default = karats[-1] if karats else None
    found = {}
    for color, karat in re.findall(r'oro (blanco|amarillo|rosa)(?: (\d\d)k\b)?', text):
        letter = {'blanco': 'B', 'amarillo': 'A', 'rosa': 'R'}[color]
        found.setdefault(letter, karat or default)
    if not found:
        return 'O24' if default == '24' else None
    if None in found.values():
        return None
    if len(found) == 1:
        (letter, karat), = found.items()
        return 'O%s%s' % (letter, karat)
    if len(found) == 2:
        first, second = next((pair for pair in (('A', 'B'), ('R', 'B'), ('R', 'A')) if set(pair) == set(found)))
        if found[first] == found[second]:
            return {('A', 'B'): 'OBA', ('R', 'B'): 'ORB', ('R', 'A'): 'ORA'}[(first, second)] + found[first]
        return 'O%s%sO%s%s' % (first, found[first], second, found[second])
    karats3 = (found['B'], found['A'], found['R'])
    if len(set(karats3)) == 1:
        return 'OBAR' + karats3[0]
    mixed = {('14', '14', '18'): 1, ('18', '18', '14'): 2, ('14', '18', '18'): 3, ('18', '14', '14'): 4}
    return 'OBARM%d' % mixed[karats3] if karats3 in mixed else None


def value_code(variable, name):
    """Código de la opción del catálogo, o None si no se reconoce (se pone a mano)."""
    if not variable:
        return None
    label = option_label(name)
    text = normalize_text(label)
    if variable in ZERO_CODES and text in NONE_WORDS:
        return ZERO_CODES[variable]
    if is_empty_option(name):
        return None
    if variable == 'MAT':
        return material_code(label)
    if variable == 'DU':
        if 'no aplica' in text:
            return 'DU0'
        number = first_number(label)
        return 'DU%d' % number if number in (3, 4, 5, 6) else None
    if variable == 'FG':
        number = first_number(label)
        if number is not None:
            return FG_BY_MM.get(round(number, 2))
        return 'FGPRED' if 'predeterminado' in text else 'FGPZ' if 'personaliz' in text else None
    if variable == 'TP':
        number = first_number(label)
        if number is not None:
            return TP_BY_CT.get(round(number, 3))
        return 'TPZ' if 'personaliz' in text or text == 'otro' else None
    words = VALUE_WORDS.get(variable)
    return _words_match(text, words) if words else None


def fmt_mm(value):
    """2.30 → '2.3'; 2.0 → '2'."""
    return ('%.3f' % value).rstrip('0').rstrip('.')
