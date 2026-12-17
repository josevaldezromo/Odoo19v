# Desarrollado por Carolina Ruiz (Corpdiam).
import base64

from odoo.tools.image import base64_to_image

UNREADABLE_PHOTO_MSG = ('«%s» está en un formato que Odoo no puede mostrar (por ejemplo AVIF, o HEIC de iPhone). '
                        'Guárdala o tómale captura como JPG o PNG y súbela de nuevo.')


def is_readable_image(raw):
    """True si Odoo (Pillow) puede abrir la imagen. AVIF/HEIC u otros formatos raros no."""
    if not raw:
        return False
    try:
        base64_to_image(base64.b64encode(raw))
    except Exception:  # noqa: BLE001 — cualquier error = no se puede mostrar
        return False
    return True


def first_readable_image(attachments):
    """datas (base64) de la primera foto que sí se puede mostrar; las demás se saltan para que
    una foto en un formato raro no rompa las tarjetas."""
    # bin_size=False: con bin_size (lecturas del cliente web) datas/raw traen el tamaño, no la imagen.
    for attachment in attachments.with_context(bin_size=False).sorted('id'):
        if attachment.datas and is_readable_image(attachment.raw):
            return attachment.datas
    return False
