"""Pone el fondo de pantalla de REVOLT en la laptop recortada, como el
escritorio de Windows prendido (ver desktop.py).

Se busca el borde de la pantalla y se le pega el fondo de REVOLT con la
perspectiva de la foto, tenga lo que tenga (Windows, la BIOS, o el mismo fondo
de REVOLT: así queda siempre limpio y parejo). Si no se encuentra la pantalla
con seguridad, el recorte queda como está. El recorte sin el fondo también se
guarda: en el panel se puede quitar con una casilla.

Cómo se encuentra la pantalla: el marco (bisel) es negro y la rodea por
completo, así que la pantalla es el "hueco" que deja ese anillo oscuro. Se
prueba con varios niveles de oscuridad (la luz de cada foto es distinta) y se
queda con un hueco grande y con forma de cuadrilátero. Se validó con 20 fotos
reales de la tienda: encuentra la pantalla en las que tienen el marco completo
y no marca nada en las que no (pantalla apagada, foto cortada).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial import ConvexHull

WALLPAPER = Path(__file__).parent / "assets" / "fondo-revolt.png"

# Niveles de oscuridad del marco que se prueban (luminancia 0..1).
BEZEL_LEVELS = (0.07, 0.09, 0.11, 0.13, 0.16, 0.2)
# Tamaño de trabajo para buscar la pantalla (más chico = más rápido).
WORK_SIZE = 1400


def put_revolt_wallpaper(rgba: Image.Image) -> Image.Image | None:
    """La laptop con el fondo de REVOLT en la pantalla, o None si no se encontró la pantalla."""
    small = rgba.copy()
    small.thumbnail((WORK_SIZE, WORK_SIZE))
    a = np.asarray(small.convert("RGBA")).astype(np.float32) / 255
    quad = find_screen(a)
    if quad is None:
        return None
    quad = refine_edges(a, quad)
    quad = quad * (rgba.width / small.width)
    wall = np.asarray(Image.open(WALLPAPER).convert("RGB"))
    out = _paste(np.asarray(rgba.convert("RGBA")), quad, wall)
    return Image.fromarray(out, "RGBA") if out is not None else None


def _hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mx, mn = rgb.max(axis=2), rgb.min(axis=2)
    delta = mx - mn
    sat = np.where(mx > 0, delta / np.maximum(mx, 1e-6), 0)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    d = np.maximum(delta, 1e-6)
    hue = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return np.where(delta > 0, hue, 0), sat, mx


def find_screen(a: np.ndarray) -> np.ndarray | None:
    """Esquinas de la pantalla (arriba-izq, arriba-der, abajo-der, abajo-izq) o None."""
    m = a[..., 3] > 0.5
    total = m.sum()
    if total == 0:
        return None
    lum = a[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    _, sat, _ = _hsv(a[..., :3])
    # Primera fila con laptop en cada columna, y el alto de la laptop.
    rows = np.nonzero(m.any(axis=1))[0]
    span = float(rows[-1] - rows[0] + 1)
    top = np.where(m.any(axis=0), m.argmax(axis=0), m.shape[0])
    best = None
    for level in BEZEL_LEVELS:
        dark = ndimage.binary_closing(m & (lum < level) & (sat < 0.5), iterations=2)
        holes = ndimage.binary_opening(ndimage.binary_fill_holes(dark) & ~dark, iterations=2)
        labels, n = ndimage.label(holes)
        if n == 0:
            continue
        sizes = ndimage.sum(holes, labels, range(1, n + 1))
        for i in np.argsort(sizes)[::-1][:3]:
            # La pantalla es grande, pero nunca la laptop entera.
            if not 0.12 * total <= sizes[i] <= 0.7 * total:
                continue
            region = ndimage.binary_fill_holes(labels == i + 1)
            quad = _quad(region)
            fill = region.sum() / max(_area(quad), 1.0)
            # Tiene que tener forma de pantalla: llenar la mayor parte de su
            # cuadrilátero y llegar a sus lados en casi todo el largo. Una zona
            # oscura de la imagen pegada al marco (la barra de tareas, la parte
            # de arriba casi negra del fondo de REVOLT) se confunde con el marco
            # y "muerde" un lado, así que basta con 3 de los 4 lados bien
            # marcados; una mancha cualquiera no tiene lados rectos.
            if fill < 0.8:
                continue
            support = _edge_support(region, quad)
            if (support >= 0.6).sum() < 3:
                continue
            # Arriba de la pantalla solo está el marco: el borde superior queda
            # pegado al borde de arriba de la tapa. Así no se toma por pantalla
            # una zona oscura que está DENTRO de la imagen de la pantalla.
            if not _touches_lid_top(quad, top, span):
                continue
            score = region.sum() * support.mean()
            if best is None or score > best[0]:
                best = (score, quad)
    return None if best is None else best[1]


def refine_edges(a: np.ndarray, quad: np.ndarray, inward: float = 0.09, outward: float = 0.04, samples: int = 90) -> np.ndarray:
    """Ajusta cada lado del cuadrilátero al borde real entre marco y pantalla.

    El marco no siempre es negro parejo: con brillos, o con una franja más
    clara en un costado, partes de él no pasan el umbral de `find_screen` y se
    toman por pantalla; el cuadro sale torcido y el fondo se pegaba encima del
    marco (o quedaba corto y se veía la pantalla vieja).

    Para cada lado: en `samples` puntos a lo largo de él se recorre la normal
    desde `outward` (del alto/ancho de la pantalla) afuera hasta `inward`
    adentro; se busca el marco (oscuro y gris) y el borde es donde deja de
    serlo, o donde cambia de color de golpe: la barra de tareas de Windows
    también es oscura y gris, pero de otro tono, y es parte de la pantalla. Por esos puntos se traza la recta que mejor
    pasa (descartando los que se alejan: brillos, partes oscuras de la imagen).
    Si en un lado no hay suficientes puntos claros, ese lado queda como estaba.
    """
    rgb = a[..., :3]
    alpha = a[..., 3]
    center = quad.mean(axis=0)
    width = (np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2
    height = (np.linalg.norm(quad[3] - quad[0]) + np.linalg.norm(quad[2] - quad[1])) / 2
    lines = []
    for k in range(4):
        p, q = quad[k], quad[(k + 1) % 4]
        length = max(np.linalg.norm(q - p), 1e-6)
        d = (q - p) / length
        n = np.array([-d[1], d[0]])
        if np.dot(center - (p + q) / 2, n) < 0:
            n = -n  # hacia adentro
        span = height if k % 2 == 0 else width  # arriba/abajo miden contra el alto
        offsets = np.arange(-max(int(span * outward), 4), max(int(span * inward), 4) + 1)
        t = np.linspace(0.06, 0.94, samples)
        base = p[None, :] + (q - p)[None, :] * t[:, None]
        pts = base[:, None, :] + offsets[None, :, None] * n[None, None, :]  # (muestras, offsets, 2)
        coords = [pts[..., 1].ravel(), pts[..., 0].ravel()]
        col = np.stack([ndimage.map_coordinates(rgb[..., c], coords, order=1, mode="nearest") for c in range(3)], -1)
        al = ndimage.map_coordinates(alpha, coords, order=1, mode="constant")
        col = col.reshape(samples, len(offsets), 3)
        al = al.reshape(samples, len(offsets))
        lum = col @ np.array([0.299, 0.587, 0.114], np.float32)
        mx, mn = col.max(-1), col.min(-1)
        sat = np.where(mx > 0.02, (mx - mn) / np.maximum(mx, 1e-6), 0)
        bezel = (al > 0.5) & (lum < 0.3) & (sat < 0.35)

        found_t, found_o = [], []
        for i in range(samples):
            row = bezel[i]
            j = 0
            # Primero el marco: al menos 2 píxeles seguidos.
            while j < len(row) - 1 and not (row[j] and row[j + 1]):
                j += 1
            if j >= len(row) - 1:
                continue
            # Se avanza mientras sea marco y no se aclare de golpe: la
            # referencia se actualiza despacio (los brillos cambian de a poco);
            # un salto a más claro que se mantiene es otra cosa (la barra de
            # tareas, que también es oscura y gris).
            ref_lum = float(lum[i, j])
            while j < len(row) and row[j]:
                # Solo cuenta si se aclara: del filo brillante de la tapa al
                # marco mate el cambio es hacia lo oscuro, y eso sigue siendo marco.
                if j + 2 < len(row) and all(lum[i, j + m] - ref_lum > 0.05 for m in range(3)):
                    break
                ref_lum = 0.8 * ref_lum + 0.2 * float(lum[i, j])
                j += 1
            if j < len(row):
                found_t.append(t[i])
                found_o.append(offsets[j])
        if len(found_t) < 0.4 * samples:
            lines.append((p, q))
            continue
        ft, fo = np.array(found_t), np.array(found_o, float)
        keep = np.ones(len(ft), bool)
        for _ in range(4):  # recta robusta: se descartan los puntos que se alejan
            coef = np.polyfit(ft[keep], fo[keep], 1)
            res = np.abs(np.polyval(coef, ft) - fo)
            new_keep = res <= max(1.5, 2.5 * np.median(res[keep]))
            if new_keep.sum() < 0.3 * samples or (new_keep == keep).all():
                break
            keep = new_keep
        if keep.sum() < 0.3 * samples:
            lines.append((p, q))
            continue
        o0, o1 = np.polyval(coef, 0.0) + 1.0, np.polyval(coef, 1.0) + 1.0  # +1 px: sin marco
        lines.append((p + n * o0, q + n * o1))
    out = []
    for k in range(4):
        # Esquina k = cruce del lado anterior (k-1) con el lado k.
        (p1, q1), (p2, q2) = lines[k - 1], lines[k]
        d1, d2 = q1 - p1, q2 - p2
        m = np.array([d1, -d2]).T
        try:
            s1, _ = np.linalg.solve(m, p2 - p1)
        except np.linalg.LinAlgError:
            return quad
        out.append(p1 + d1 * s1)
    out = np.array(out)
    # Por seguridad: si el ajuste deformó mucho el cuadro, mejor el original.
    if not 0.8 * _area(quad) <= _area(out) <= 1.15 * _area(quad):
        return quad
    return out


def _edge_support(region: np.ndarray, quad: np.ndarray, samples: int = 120, inset: float = 5.0) -> np.ndarray:
    """Para cada lado del cuadrilátero, qué parte de su largo tiene la región justo adentro."""
    near = ndimage.binary_dilation(region, iterations=3)
    h, w = region.shape
    center = quad.mean(axis=0)
    out = []
    for k in range(4):
        p, q = quad[k], quad[(k + 1) % 4]
        t = np.linspace(0.05, 0.95, samples)[:, None]
        pts = p + (q - p) * t
        towards = center - pts
        pts = pts + towards / np.maximum(np.linalg.norm(towards, axis=1, keepdims=True), 1e-6) * inset
        xs = np.clip(pts[:, 0].round().astype(int), 0, w - 1)
        ys = np.clip(pts[:, 1].round().astype(int), 0, h - 1)
        out.append(near[ys, xs].mean())
    return np.array(out)


def _touches_lid_top(quad: np.ndarray, top: np.ndarray, span: float, max_gap: float = 0.08) -> bool:
    """Las dos esquinas de arriba quedan a menos de `max_gap` del alto de la laptop del borde de la tapa."""
    for x, y in quad[:2]:
        col = int(np.clip(round(x), 0, len(top) - 1))
        if y - top[col] > max_gap * span:
            return False
    return True


def _quad(region: np.ndarray) -> np.ndarray:
    """El cuadrilátero que mejor envuelve la región (se simplifica su contorno convexo)."""
    ys, xs = np.nonzero(region)
    pts = np.stack([xs, ys], 1).astype(float)
    hull = list(pts[ConvexHull(pts).vertices])
    while len(hull) > 4:
        n = len(hull)
        tri = []
        for i in range(n):
            u, v = hull[i] - hull[i - 1], hull[(i + 1) % n] - hull[i - 1]
            tri.append(abs(u[0] * v[1] - u[1] * v[0]))
        hull.pop(int(np.argmin(tri)))
    q = np.array(hull)
    q = np.roll(q, -int(np.argmin(q.sum(1))), 0)
    if q[1, 1] > q[3, 1]:
        q = np.array([q[0], q[3], q[2], q[1]])
    return q


def _area(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))))


def _paste(rgba: np.ndarray, quad: np.ndarray, wall: np.ndarray) -> np.ndarray | None:
    from skimage.draw import polygon
    from skimage.transform import ProjectiveTransform, warp

    H, W = rgba.shape[:2]
    tl, tr, br, bl = quad
    w = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    h = (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2
    # Pantallas 16:10 a 16:9: se recorta el fondo al centro para no estirarlo.
    ratio = float(np.clip(w / max(h, 1.0), 1.55, 1.78))
    wh, ww = wall.shape[:2]
    cw = min(ww, int(wh * ratio))
    x0 = (ww - cw) // 2
    src = wall[:, x0 : x0 + cw]
    # Como el escritorio de Windows prendido (barra de tareas, íconos, reflejo).
    # Si algo falla, va el fondo solo.
    try:
        from .desktop import windows_desktop

        src = windows_desktop(np.ascontiguousarray(src))
    except Exception as err:  # noqa: BLE001
        print(f"  (no se pudo armar el escritorio: {err})")
    sh, sw = src.shape[:2]
    corners = np.array([[0, 0], [sw - 1, 0], [sw - 1, sh - 1], [0, sh - 1]], float)
    t = ProjectiveTransform()
    if not t.estimate(corners, quad):
        return None
    warped = warp(src.astype(np.float32) / 255, t.inverse, output_shape=(H, W), order=1)
    inside = np.zeros((H, W), np.float32)
    rr, cc = polygon(quad[:, 1], quad[:, 0], (H, W))
    inside[rr, cc] = 1
    soft = ndimage.gaussian_filter(inside, 0.8)[..., None]
    out = rgba.astype(np.float32)
    out[..., :3] = out[..., :3] * (1 - soft) + warped * 255 * soft
    return out.clip(0, 255).astype(np.uint8)
