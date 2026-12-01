"""Saca franjas del fondo que el modelo deja pegadas al contorno de la laptop.

Caso real: la P15s sobre mesa blanca. BiRefNet marcó como laptop (con 99 % de
seguridad) una franja de ~15 px del borde de la mesa a los lados de la base, y
sobre el fondo oscuro del flyer se ve como un filo blanco.

Para no sobreajustar a esa foto, la regla es genérica y se validó contra 23
fotos reales de la tienda (laptops negras y plateadas, fondos blancos, madera,
pantallas): solo cambió las dos fotos con ese defecto.
"""
import numpy as np
from scipy import ndimage


def peel_background_rim(
    rgb: np.ndarray,
    alpha: np.ndarray,
    tol: int = 30,
    max_depth_frac: float = 0.015,
    min_contrast: float = 60,
) -> tuple[np.ndarray, dict]:
    """Devuelve (alpha corregido, info).

    El modelo a veces se lleva una franja del fondo (el borde de la mesa, un
    reflejo) pegada al contorno de la laptop. Se saca solo lo que cumple las
    cinco cosas a la vez:
      1. tiene el color del fondo que la rodea (medido en la foto, afuera),
      2. toca el contorno exterior del recorte (no huecos de adentro),
      3. es delgado: no se mete más de ~1.5 % del lado mayor hacia adentro,
      4. es más clara que la laptop pegada a ella,
      5. sacarla no parte la silueta en pedazos.
    Una laptop plateada o blanca sobre fondo blanco no se toca: su cuerpo
    también "parece fondo" pero es grueso, así que la regla 3 la protege.
    """
    h, w = alpha.shape
    solid = alpha > 127
    info = {"skipped": None, "peeled": 0}
    # Fondo LOCAL: el color del fondo justo afuera de cada parte del contorno
    # (anillo de 12 a 40 px afuera). Así sirve con fondos con degradé o viñeta.
    near = ndimage.binary_dilation(solid, iterations=12)
    ring = ndimage.binary_dilation(solid, iterations=40) & ~near
    if ring.sum() < 0.01 * h * w:
        info["skipped"] = "sin fondo visible"
        return alpha, info
    _, (iy, ix) = ndimage.distance_transform_edt(~ring, return_indices=True)
    local_bg = rgb[iy, ix].astype(np.int16)
    dist = np.abs(rgb.astype(np.int16) - local_bg).max(axis=2)
    bglike = solid & (dist < tol)
    # Profundidad desde el contorno EXTERIOR: los huecos de adentro (letras,
    # pantalla clara) no cuentan como borde.
    depth = ndimage.distance_transform_edt(ndimage.binary_fill_holes(solid))
    max_depth = max(12.0, max_depth_frac * max(h, w))
    labels, n = ndimage.label(bglike, structure=np.ones((3, 3)))
    if n == 0:
        return alpha, info
    # Profundidad máxima y si toca el contorno (profundidad <= 2) por componente.
    idx = np.arange(1, n + 1)
    deepest = ndimage.maximum(depth, labels, idx)
    shallowest = ndimage.minimum(depth, labels, idx)
    peel_ids = idx[(np.asarray(deepest) <= max_depth) & (np.asarray(shallowest) <= 2)]
    if len(peel_ids) == 0:
        return alpha, info
    keep = []
    min_size = max(50, int(0.0005 * solid.sum()))
    base_pieces = None
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    boxes = ndimage.find_objects(labels)
    pad = 6
    for i in peel_ids:
        # Pedacitos de unos px no se notan: no vale la pena revisarlos.
        if sizes[i] < 50:
            continue
        # Todo se mira dentro del recuadro de la franja (no en la foto entera).
        sy, sx = boxes[i - 1]
        y0, y1 = max(sy.start - pad, 0), min(sy.stop + pad, h)
        x0, x1 = max(sx.start - pad, 0), min(sx.stop + pad, w)
        comp = labels[y0:y1, x0:x1] == i
        inner = ndimage.binary_dilation(comp, iterations=4) & solid[y0:y1, x0:x1] & ~bglike[y0:y1, x0:x1]
        if inner.sum() < 20:
            continue
        # 4. Solo franjas MÁS CLARAS que la laptop pegada a ellas: sobre el fondo
        # oscuro de la plantilla una franja oscura no se nota, una clara sí. Y
        # una franja oscura junto a una sombra oscura es ambigua (borde o sombra).
        box_lum = lum[y0:y1, x0:x1]
        if float(box_lum[comp].mean()) - float(box_lum[inner].mean()) < min_contrast:
            continue
        # 5. Sacarla no puede partir la silueta: si debajo de la "franja" queda
        # otra parte del recorte (p. ej. el borde inferior de la base), la
        # franja era de la laptop. (Pocas franjas llegan hasta acá.)
        if base_pieces is None:
            base_pieces = _pieces(solid, min_size)
        without = solid.copy()
        without[y0:y1, x0:x1] &= ~comp
        if _pieces(without, min_size) > base_pieces:
            continue
        keep.append(i)
    peel_ids = np.array(keep, dtype=idx.dtype)
    if len(peel_ids) == 0:
        return alpha, info
    peel = np.isin(labels, peel_ids)
    out = alpha.copy()
    out[peel] = 0
    info["peeled"] = int(peel.sum())
    return out, info


def _pieces(mask: np.ndarray, min_size: int) -> int:
    """Cuántas partes separadas (de al menos min_size px) tiene la silueta."""
    labels, n = ndimage.label(mask, structure=np.ones((3, 3)))
    if n == 0:
        return 0
    sizes = np.bincount(labels.ravel())[1:]
    return int((sizes >= min_size).sum())
