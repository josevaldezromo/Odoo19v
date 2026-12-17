# Desarrollado por Carolina Ruiz (Corpdiam).
"""Fotos de prueba distintas entre sí (las 3 fotos a Taller no pueden ser la misma)."""
import io
import itertools
import random

from PIL import Image


_SEEDS = itertools.count(1000)


def sample_png(seed=None):
    """PNG de ruido: cada semilla da una foto distinta (sin semilla, una nueva cada vez)."""
    rnd = random.Random(next(_SEEDS) if seed is None else seed)
    image = Image.new('L', (32, 32))
    image.putdata([rnd.randrange(256) for _i in range(32 * 32)])
    out = io.BytesIO()
    image.save(out, format='PNG')
    return out.getvalue()
