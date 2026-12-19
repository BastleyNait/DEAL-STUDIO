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
    # El recorte tal cual (sin el fondo de REVOLT en la pantalla), si se le puso
    # el fondo; None si no se encontró la pantalla (entonces `png` es el único).
    plain_png: bytes | None = None


class Cutter:
    """Recorta con la GPU si hay una (DirectML en Windows: AMD, NVIDIA o Intel;
    o CUDA) y si no, o si la GPU falla, con el CPU. El resultado es el mismo:
    en una RX 7900 XT la máscara sale idéntica, en ~0.6 s en vez de 10-45 s.

    STUDIO_DEVICE=auto (por defecto) | gpu | cpu
    """

    def __init__(self, model: str = "birefnet-general", device: str = "auto") -> None:
        self._model = model
        self._session = None
        self.device = "cpu"
        if device != "cpu":
            gpu = _gpu_provider()
            if gpu:
                try:
                    self._session = _new_session(model, [gpu, "CPUExecutionProvider"])
                    self.device = "gpu"
                except Exception as err:  # noqa: BLE001
                    print(f"  La GPU no arrancó ({_err_text(err)}); sigo con el CPU.")
            elif device == "gpu":
                print("  No encontré GPU compatible; sigo con el CPU.")
        if self._session is None:
            self._session = _new_session(model, ["CPUExecutionProvider"])

    def _mask(self, image: Image.Image) -> Image.Image:
        from rembg import remove

        try:
            return remove(image, session=self._session, only_mask=True).convert("L")
        except Exception as err:  # noqa: BLE001
            if self.device != "gpu":
                raise
            # La GPU falló a mitad de camino: el resto del día, CPU.
            print(f"  La GPU falló ({_err_text(err)}); paso al CPU.")
            self._session = _new_session(self._model, ["CPUExecutionProvider"])
            self.device = "cpu"
            return remove(image, session=self._session, only_mask=True).convert("L")

    def cut(self, photo: bytes) -> Cutout:
        image = Image.open(io.BytesIO(photo))
        image = _upright(image).convert("RGB")
        image.thumbnail((MAX_INPUT, MAX_INPUT))

        mask = self._mask(image)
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

        plain = _png(rgba)
        with_wallpaper = _wallpaper(rgba)
        if with_wallpaper is None:
            return Cutout(plain, rgba.width, rgba.height, note)
        return Cutout(_png(with_wallpaper), rgba.width, rgba.height, note, plain_png=plain)


def from_plain(plain_png: bytes) -> Cutout:
    """Rearma un flyer desde un recorte ya hecho (sin fondo en la pantalla),
    para cuando la foto original ya no existe: solo se vuelve a poner la
    pantalla, sin pasar por el modelo."""
    rgba = Image.open(io.BytesIO(plain_png)).convert("RGBA")
    with_wallpaper = _wallpaper(rgba)
    if with_wallpaper is None:
        return Cutout(plain_png, rgba.width, rgba.height, None)
    return Cutout(_png(with_wallpaper), rgba.width, rgba.height, None, plain_png=plain_png)


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def _wallpaper(rgba: Image.Image) -> Image.Image | None:
    """El fondo de REVOLT en la pantalla; si algo falla, el recorte sigue sin él."""
    try:
        from .screen import put_revolt_wallpaper

        return put_revolt_wallpaper(rgba)
    except Exception as err:  # noqa: BLE001
        print(f"No se pudo poner el fondo de pantalla: {err}", flush=True)
        return None


def _gpu_provider():
    """El proveedor de GPU disponible, con las opciones que la hacen andar bien."""
    import onnxruntime as ort

    available = ort.get_available_providers()
    if "CUDAExecutionProvider" in available:
        return "CUDAExecutionProvider"
    if "DmlExecutionProvider" in available:
        # Sin "metacommands", el driver de AMD no compila los kernels propios
        # de cada operación: con ellos la primera pasada pedía +5 GB de RAM y
        # trababa la PC. Sin ellos usa ~1 GB y tarda lo mismo.
        return ("DmlExecutionProvider", {"device_id": "0", "disable_metacommands": "true"})
    return None


def _new_session(model: str, providers: list):
    # rembg tarda en importarse (onnxruntime); solo cuando se usa.
    import onnxruntime as ort
    from rembg import new_session

    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    if providers[0] != "CPUExecutionProvider":
        # Lo que pide DirectML; y sin optimizar el grafo, que también inflaba la RAM.
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    return new_session(model, sess_opts=opts, providers=providers)


def _err_text(err: Exception) -> str:
    # Los errores de DirectML vienen del sistema en español (cp1252) y Python
    # no los puede leer como UTF-8.
    if isinstance(err, UnicodeDecodeError):
        return err.object.decode("cp1252", "replace").strip()[:200]
    return str(err)[:200]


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
