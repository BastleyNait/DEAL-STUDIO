"""El fondo de REVOLT como si fuera el escritorio de Windows 11 prendido.

En la pantalla de la laptop no va solo la imagen: van también la barra de
tareas (inicio, búsqueda, apps, la hora con la fecha del día) y dos íconos en
el escritorio, para que se vea como una laptop prendida de verdad y no como
una imagen pegada. Encima, un reflejo suave de vidrio.

Los íconos de apps salen de assets/iconos (PNG con transparencia); la barra,
los íconos de la bandeja y el texto se dibujan, a escala del alto de la
pantalla. Si falta un PNG, se dibuja una versión simple.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path("C:/Windows/Fonts")
ICONS = Path(__file__).parent / "assets" / "iconos"
_icon_cache: dict[str, Image.Image] = {}


def _icon(name: str) -> Image.Image | None:
    """Un ícono de assets/iconos (PNG con transparencia), o None si no está."""
    if name not in _icon_cache:
        try:
            _icon_cache[name] = Image.open(ICONS / f"{name}.png").convert("RGBA")
        except OSError:
            return None
    return _icon_cache[name]


def _paste_icon(layer: Image.Image, name: str, x: float, cy: float, s: float) -> bool:
    """Pega el ícono centrado en (x, cy), que entre en un cuadrado de lado s."""
    img = _icon(name)
    if img is None:
        return False
    k = s / max(img.size)
    w, h = max(1, round(img.width * k)), max(1, round(img.height * k))
    layer.alpha_composite(img.resize((w, h), Image.LANCZOS), (round(x - w / 2), round(cy - h / 2)))
    return True


def _font(size: float, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in (("segoeuib.ttf" if bold else "segoeui.ttf"), "arial.ttf"):
        try:
            return ImageFont.truetype(str(FONTS / name), max(int(size), 6))
        except OSError:
            continue
    return ImageFont.load_default(max(int(size), 6))


def windows_desktop(wall: np.ndarray, now: datetime | None = None) -> np.ndarray:
    """La imagen (RGB, alto x ancho) con la barra de tareas, los íconos y el reflejo."""
    now = now or datetime.now()
    img = Image.fromarray(wall).convert("RGB")
    W, H = img.size
    u = H / 1080  # todo se mide como en una pantalla de 1080 px de alto
    # El fondo termina justo arriba de la barra (como en Windows): así no
    # tapa la web y el WhatsApp que el fondo trae abajo. Detrás de la barra
    # se estira la última línea del fondo.
    bar_h = round(48 * u)
    above = img.resize((W, H - bar_h), Image.LANCZOS)
    base = Image.new("RGB", (W, H))
    base.paste(above, (0, 0))
    base.paste(above.crop((0, H - bar_h - 1, W, H - bar_h)).resize((W, bar_h)), (0, H - bar_h))
    base = base.convert("RGBA")

    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    _taskbar(layer, d, W, H, u, now)
    _desktop_icons(layer, d, u)

    out = Image.alpha_composite(base, layer)
    out = _glass(np.asarray(out.convert("RGB")).astype(np.float32))
    return out


# ---- Barra de tareas ----------------------------------------------------------


def _taskbar(layer: Image.Image, d: ImageDraw.ImageDraw, W: int, H: int, u: float, now: datetime) -> None:
    bar_h = round(48 * u)
    top = H - bar_h
    # Vidrio oscuro (como Windows 11 en modo oscuro) y una línea fina arriba.
    d.rectangle([0, top, W, H], fill=(28, 30, 32, 225))
    d.line([0, top, W, top], fill=(255, 255, 255, 28), width=max(1, round(u)))
    cy = top + bar_h / 2
    s = 24 * u  # tamaño de ícono

    # Centro: inicio, búsqueda y apps ancladas.
    search_w = 190 * u
    # Como la barra de Windows 11: inicio, búsqueda, vista de tareas y apps.
    apps = [_start, None, _task_view, "copilot", "explorador", "edge", "tienda", "outlook"]
    gap = 44 * u
    total = gap * (len(apps) - 1) + search_w + 14 * u
    x = W / 2 - total / 2
    for draw_icon in apps:
        if draw_icon is None:
            _search(d, x - s / 2 + 4 * u, cy, search_w, u)
            x += search_w + 14 * u
            continue
        if isinstance(draw_icon, str):
            if not _paste_icon(layer, draw_icon, x, cy, s * 1.05):
                _FALLBACK[draw_icon](d, x, cy, s)
        else:
            draw_icon(d, x, cy, s)
        x += gap

    # Izquierda: el clima.
    _sun(d, 24 * u, cy, 20 * u)
    small = _font(13 * u)
    d.text((40 * u, cy - 15 * u), "22°C", font=_font(13 * u, bold=True), fill=(255, 255, 255, 240))
    d.text((40 * u, cy + 1 * u), "Soleado", font=small, fill=(220, 220, 220, 230))

    # Derecha: bandeja, idioma y la hora.
    right = W - 14 * u
    hour = now.strftime("%H:%M")
    date = now.strftime("%d/%m/%Y")
    f = _font(13 * u)
    hw = max(d.textlength(hour, font=f), d.textlength(date, font=f))
    d.text((right - hw, cy - 17 * u), hour, font=f, fill=(255, 255, 255, 245))
    d.text((right - hw, cy + 1 * u), date, font=f, fill=(255, 255, 255, 245))
    x = right - hw - 26 * u
    lang = _font(11 * u)
    d.text((x - 14 * u, cy - 15 * u), "ESP", font=lang, fill=(255, 255, 255, 235))
    d.text((x - 12 * u, cy + 1 * u), "LAA", font=lang, fill=(255, 255, 255, 235))
    x -= 40 * u
    _battery(d, x, cy, 18 * u)
    x -= 28 * u
    _speaker(d, x, cy, 16 * u)
    x -= 28 * u
    _wifi(d, x, cy, 18 * u)
    x -= 30 * u
    _chevron(d, x, cy, 10 * u)


def _search(d: ImageDraw.ImageDraw, x: float, cy: float, w: float, u: float) -> None:
    h = 32 * u
    d.rounded_rectangle([x, cy - h / 2, x + w, cy + h / 2], radius=h / 2, fill=(255, 255, 255, 34),
                        outline=(255, 255, 255, 30), width=max(1, round(u)))
    r = 6 * u
    mx, my = x + 18 * u, cy - 1 * u
    d.ellipse([mx - r, my - r, mx + r, my + r], outline=(255, 255, 255, 230), width=max(1, round(2 * u)))
    d.line([mx + r * 0.7, my + r * 0.7, mx + r * 1.5, my + r * 1.5], fill=(255, 255, 255, 230), width=max(1, round(2 * u)))
    d.text((x + 34 * u, cy - 10 * u), "Buscar", font=_font(14 * u), fill=(230, 230, 230, 235))


def _start(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    g = s * 0.08
    q = (s - g) / 2
    for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)):
        x0, y0 = x - s / 2 + i * (q + g), cy - s / 2 + j * (q + g)
        color = (60, 170, 245, 255) if j == 0 else (20, 120, 215, 255)
        d.rectangle([x0, y0, x0 + q, y0 + q], fill=color)


def _task_view(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    w = max(1, round(s * 0.08))
    d.rounded_rectangle([x - s * 0.45, cy - s * 0.3, x + s * 0.15, cy + s * 0.3], radius=s * 0.06,
                        fill=(250, 250, 250, 255))
    d.rounded_rectangle([x - s * 0.15, cy - s * 0.42, x + s * 0.45, cy + s * 0.18], radius=s * 0.06,
                        fill=(90, 90, 95, 255), outline=(240, 240, 240, 255), width=w)


def _folder(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    d.rounded_rectangle([x - s * 0.5, cy - s * 0.36, x - s * 0.05, cy - s * 0.1], radius=s * 0.06,
                        fill=(230, 170, 40, 255))
    d.rounded_rectangle([x - s * 0.5, cy - s * 0.22, x + s * 0.5, cy + s * 0.4], radius=s * 0.08,
                        fill=(255, 200, 60, 255))
    d.rectangle([x - s * 0.5, cy - s * 0.02, x + s * 0.5, cy + s * 0.06], fill=(240, 180, 45, 255))


def _browser(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    # Navegador: círculo azul-verde con una ola blanca.
    r = s * 0.5
    d.ellipse([x - r, cy - r, x + r, cy + r], fill=(16, 140, 220, 255))
    d.pieslice([x - r, cy - r, x + r, cy + r], 200, 340, fill=(40, 200, 140, 255))
    d.arc([x - r * 0.55, cy - r * 0.35, x + r * 0.75, cy + r * 0.75], 180, 360, fill=(255, 255, 255, 235),
          width=max(1, round(s * 0.12)))


def _store(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    d.rounded_rectangle([x - s * 0.45, cy - s * 0.25, x + s * 0.45, cy + s * 0.45], radius=s * 0.08,
                        fill=(230, 230, 235, 255))
    d.arc([x - s * 0.2, cy - s * 0.5, x + s * 0.2, cy - s * 0.05], 180, 360, fill=(230, 230, 235, 255),
          width=max(1, round(s * 0.08)))
    q = s * 0.14
    for i, j, c in ((0, 0, (240, 80, 40)), (1, 0, (120, 190, 40)), (0, 1, (0, 160, 240)), (1, 1, (255, 185, 0))):
        x0, y0 = x - q - s * 0.02 + i * (q + s * 0.04), cy - s * 0.04 + j * (q + s * 0.04)
        d.rectangle([x0, y0, x0 + q, y0 + q], fill=c + (255,))


def _mail(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    d.rounded_rectangle([x - s * 0.5, cy - s * 0.32, x + s * 0.5, cy + s * 0.36], radius=s * 0.08,
                        fill=(20, 110, 210, 255))
    w = max(1, round(s * 0.08))
    d.line([x - s * 0.45, cy - s * 0.26, x, cy + s * 0.06, x + s * 0.45, cy - s * 0.26], fill=(200, 230, 255, 255),
           width=w)


def _sun(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    r = s * 0.28
    d.ellipse([x - r, cy - r, x + r, cy + r], fill=(255, 200, 40, 255))
    for k in range(8):
        a = k * np.pi / 4
        d.line([x + np.cos(a) * r * 1.4, cy + np.sin(a) * r * 1.4, x + np.cos(a) * r * 1.9, cy + np.sin(a) * r * 1.9],
               fill=(255, 200, 40, 255), width=max(1, round(s * 0.08)))


def _battery(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    w = max(1, round(s * 0.09))
    d.rounded_rectangle([x - s * 0.55, cy - s * 0.28, x + s * 0.45, cy + s * 0.28], radius=s * 0.08,
                        outline=(255, 255, 255, 235), width=w)
    d.rectangle([x + s * 0.47, cy - s * 0.1, x + s * 0.57, cy + s * 0.1], fill=(255, 255, 255, 235))
    d.rectangle([x - s * 0.45, cy - s * 0.18, x + s * 0.2, cy + s * 0.18], fill=(255, 255, 255, 235))


def _speaker(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    w = max(1, round(s * 0.09))
    d.polygon([(x - s * 0.5, cy - s * 0.15), (x - s * 0.3, cy - s * 0.15), (x - s * 0.05, cy - s * 0.4),
               (x - s * 0.05, cy + s * 0.4), (x - s * 0.3, cy + s * 0.15), (x - s * 0.5, cy + s * 0.15)],
              fill=(255, 255, 255, 235))
    for k in (0.25, 0.45):
        d.arc([x - s * k, cy - s * k * 1.2, x + s * k * 1.4, cy + s * k * 1.2], 300, 60, fill=(255, 255, 255, 235), width=w)


def _wifi(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    w = max(1, round(s * 0.1))
    base = cy + s * 0.35
    for k in (0.25, 0.5, 0.75):
        r = s * k
        d.arc([x - r, base - r, x + r, base + r], 225, 315, fill=(255, 255, 255, 235), width=w)
    d.ellipse([x - s * 0.07, base - s * 0.07, x + s * 0.07, base + s * 0.07], fill=(255, 255, 255, 235))


def _chevron(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    w = max(1, round(s * 0.18))
    d.line([x - s * 0.5, cy + s * 0.25, x, cy - s * 0.25, x + s * 0.5, cy + s * 0.25], fill=(255, 255, 255, 230), width=w)


# ---- Íconos del escritorio ----------------------------------------------------------


def _desktop_icons(layer: Image.Image, d: ImageDraw.ImageDraw, u: float) -> None:
    s = 44 * u
    x = 52 * u
    f = _font(12.5 * u)
    labels = [("Papelera de\nreciclaje", "papelera"), ("Microsoft Edge", "edge")]
    y = 46 * u
    for label, name in labels:
        if not _paste_icon(layer, name, x, y, s):
            _FALLBACK[name](d, x, y, s)
        # Texto blanco con sombra, centrado bajo el ícono, como en Windows.
        ty = y + s * 0.62
        for line in label.split("\n"):
            tw = d.textlength(line, font=f)
            d.text((x - tw / 2 + max(1, u), ty + max(1, u)), line, font=f, fill=(0, 0, 0, 160))
            d.text((x - tw / 2, ty), line, font=f, fill=(255, 255, 255, 245))
            ty += 15 * u
        y += 100 * u


def _recycle_bin(d: ImageDraw.ImageDraw, x: float, cy: float, s: float) -> None:
    # Papelera de vidrio celeste con papeles adentro.
    d.polygon([(x - s * 0.34, cy - s * 0.32), (x + s * 0.34, cy - s * 0.32), (x + s * 0.27, cy + s * 0.45),
               (x - s * 0.27, cy + s * 0.45)], fill=(190, 225, 245, 200), outline=(235, 248, 255, 255))
    d.rectangle([x - s * 0.38, cy - s * 0.4, x + s * 0.38, cy - s * 0.32], fill=(220, 240, 250, 230))
    d.ellipse([x - s * 0.14, cy - s * 0.06, x + s * 0.14, cy + s * 0.22], outline=(60, 150, 220, 255),
              width=max(1, round(s * 0.06)))


# Si falta un PNG de assets/iconos, se dibuja una versión simple.
_FALLBACK = {
    "copilot": _browser,
    "explorador": _folder,
    "edge": _browser,
    "tienda": _store,
    "outlook": _mail,
    "papelera": _recycle_bin,
}


# ---- Reflejo de vidrio ---------------------------------------------------------------


def _glass(img: np.ndarray) -> np.ndarray:
    """Un brillo suave en diagonal (arriba a la izquierda) y la parte de abajo
    apenas más oscura: así la pantalla se lee como vidrio y no como un pegote."""
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    # Distancia a una diagonal que corta la esquina de arriba a la izquierda.
    t = (xx / w * 0.9 + yy / h * 1.1)
    band = np.exp(-((t - 0.55) / 0.2) ** 2) * 0.16  # franja de luz ancha
    edge = np.clip(1 - t / 0.55, 0, 1) * 0.08  # la esquina un poco más clara
    shine = (band + edge)[..., None]
    shade = (1 - 0.08 * (yy / h) ** 2)[..., None]
    out = img * shade
    out = out + (255 - out) * shine
    return out.clip(0, 255).astype(np.uint8)
