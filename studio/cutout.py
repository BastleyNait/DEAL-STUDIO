"""Recorte de la laptop: le saca el fondo a la foto con BiRefNet.

Se eligió BiRefNet (birefnet-general, vía rembg) después de compararlo con
IS-Net (@imgly/background-removal-node) en 16 fotos reales de la tienda:
IS-Net dejaba el teclado semitransparente y borraba pantallas claras (BIOS);
BiRefNet las recortó bien todas. En CPU tarda 10-45 s por foto, que para
esto alcanza.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageFilter

# El modelo trabaja a 1024 px: más grande no mejora el borde y tarda más.
MAX_INPUT = 2048
# Lado mayor del PNG que se sube: la plantilla lo muestra a ~600 px.
MAX_OUTPUT = 1400


@dataclass
class Cutout:
    png: bytes
    width: int
    height: int
    # Aviso si el recorte se ve dudoso; None si está bien.
    note: str | None


class Cutter:
    def __init__(self, model: str = "birefnet-general") -> None:
        # rembg tarda en importarse (onnxruntime); solo cuando se usa.
        from rembg import new_session

        self._session = new_session(model)

    def cut(self, photo: bytes) -> Cutout:
        from rembg import remove

        image = Image.open(io.BytesIO(photo))
        image = _upright(image).convert("RGB")
        image.thumbnail((MAX_INPUT, MAX_INPUT))

        mask = remove(image, session=self._session, only_mask=True).convert("L")
        mask = _peel_rim(image, mask)
        mask = _clean_mask(mask)

        rgba = image.copy()
        rgba.putalpha(mask)
        box = mask.point(lambda a: 255 if a > 24 else 0).getbbox()
        if box is None:
            raise ValueError("No se encontró ninguna laptop en la foto.")

        note = _quality_note(box, image.size, mask)
        # Un margen chico para que el borde suave no quede pegado al corte.
        pad = 6
        box = (
            max(box[0] - pad, 0),
            max(box[1] - pad, 0),
            min(box[2] + pad, image.width),
            min(box[3] + pad, image.height),
        )
        rgba = rgba.crop(box)
        rgba.thumbnail((MAX_OUTPUT, MAX_OUTPUT), Image.LANCZOS)

        out = io.BytesIO()
        rgba.save(out, "PNG", optimize=True)
        return Cutout(out.getvalue(), rgba.width, rgba.height, note)


def _upright(image: Image.Image) -> Image.Image:
    """Las fotos del celular vienen giradas por EXIF."""
    from PIL import ImageOps

    return ImageOps.exif_transpose(image)


def _peel_rim(image: Image.Image, mask: Image.Image) -> Image.Image:
    """Saca franjas claras del fondo pegadas al contorno (ver rim.py). Si algo
    falla, sigue con la máscara del modelo tal cual: es una mejora, no un paso
    del que dependa el recorte."""
    try:
        import numpy as np

        from .rim import peel_background_rim

        alpha, _ = peel_background_rim(np.asarray(image), np.asarray(mask))
        return Image.fromarray(alpha)
    except Exception as err:  # noqa: BLE001
        print(f"  (no se pudo limpiar el borde: {err})")
        return mask


def _clean_mask(mask: Image.Image) -> Image.Image:
    """Achica 1 px el borde: saca el halo blanco del fondo que queda pegado
    al contorno (se ve mucho sobre el fondo oscuro de la plantilla)."""
    mask = mask.convert("L")
    return mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.6))


def _quality_note(box: tuple[int, int, int, int], size: tuple[int, int], mask: Image.Image) -> str | None:
    w, h = size
    left, top, right, bottom = box
    notes = []
    margin = 3
    touches = [
        name
        for name, hit in (
            ("izquierdo", left <= margin),
            ("derecho", right >= w - margin),
            ("de arriba", top <= margin),
            ("de abajo", bottom >= h - margin),
        )
        if hit
    ]
    if touches:
        notes.append("la laptop sale cortada en el borde " + ", ".join(touches))
    area = (right - left) * (bottom - top)
    if area < 0.12 * w * h:
        notes.append("la laptop ocupa muy poco de la foto")
    histogram = mask.histogram()
    solid = sum(histogram[200:]) / max(sum(histogram[25:]), 1)
    if solid < 0.6:
        notes.append("el recorte quedó transparente en partes")
    return "; ".join(notes) or None
