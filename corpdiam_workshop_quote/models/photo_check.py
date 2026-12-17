# Desarrollado por Carolina Ruiz (Corpdiam).
"""Las 3 fotos que la vendedora manda a Taller deben ser de ángulos distintos: no cuenta subir la
misma foto varias veces (ni la misma foto reducida o vuelta a guardar) para completar el mínimo."""
import io

from PIL import Image

# Huella de la imagen (dHash de 64 bits): dos fotos con 4 bits o menos de diferencia son la misma
# foto (copiada, comprimida o cambiada de tamaño); dos ángulos distintos difieren mucho más.
SAME_PHOTO_BITS = 4


def _dhash(raw):
    try:
        image = Image.open(io.BytesIO(raw))
        image.draft('L', (64, 64))   # en JPG lee en baja resolución: rápido con fotos grandes
        pixels = list(image.convert('L').resize((9, 8), Image.Resampling.LANCZOS).getdata())
    except Exception:  # noqa: BLE001 — una imagen que no se puede leer no se compara
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return bits


def same_photo_groups(attachments):
    """Grupos de fotos que son la misma imagen, como listas de nombres. Vacío = todas distintas."""
    seen = []   # [(checksum, huella, [nombres])]
    # bin_size=False: el cliente web lee con bin_size y entonces raw/datas traen el tamaño
    # («12 Kb») en vez de la imagen; sin esto la pantalla decía «distintas» y al guardar no.
    for photo in attachments.sudo().with_context(bin_size=False).sorted('id'):
        raw = photo.raw or b''
        checksum, fingerprint = photo.checksum, _dhash(raw)
        for group in seen:
            if (checksum and checksum == group[0]) or (
                    fingerprint is not None and group[1] is not None
                    and bin(fingerprint ^ group[1]).count('1') <= SAME_PHOTO_BITS):
                group[2].append(photo.name or 'foto')
                break
        else:
            seen.append((checksum, fingerprint, [photo.name or 'foto']))
    return [names for _checksum, _fp, names in seen if len(names) > 1]


def distinct_photo_count(attachments):
    groups = same_photo_groups(attachments)
    return len(attachments) - sum(len(names) - 1 for names in groups), groups


def same_photo_message(env, groups):
    return env._('Hay fotos repetidas (%s). Sube fotos del anillo desde ángulos distintos.',
             '; '.join(' = '.join('«%s»' % n for n in names) for names in groups))
