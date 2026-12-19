"""Recortador local de REVOLT.

    python -m studio                 # escucha la cola de flyers del dashboard
    python -m studio foto.jpg out.png  # recorta una foto suelta (prueba)
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

from .cutout import Cutter, from_plain
from .supabase_api import Supabase

ROOT = Path(__file__).resolve().parent.parent
HEARTBEAT_SECONDS = 20


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def cut_file(src: str, dst: str) -> None:
    cutter = Cutter(os.getenv("STUDIO_MODEL", "birefnet-general"), os.getenv("STUDIO_DEVICE", "auto"))
    t = time.time()
    result = cutter.cut(Path(src).read_bytes())
    Path(dst).write_bytes(result.png)
    log(f"{dst}: {result.width}x{result.height} en {time.time() - t:.1f}s" + (f" — ojo: {result.note}" if result.note else ""))


def serve() -> None:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        sys.exit("Faltan SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY en el .env (ver .env.example).")
    poll = float(os.getenv("STUDIO_POLL_SECONDS", "4"))
    db = Supabase(url, key)

    log("Cargando el modelo de recorte (la primera vez lo descarga, ~1GB)...")
    cutter = Cutter(os.getenv("STUDIO_MODEL", "birefnet-general"), os.getenv("STUDIO_DEVICE", "auto"))
    db.requeue_stuck()

    state = {"value": "idle"}
    stop = threading.Event()

    def beat() -> None:
        while not stop.is_set():
            try:
                db.heartbeat(state["value"])
            except Exception as err:  # noqa: BLE001 — un latido perdido no corta nada
                log(f"Latido falló: {err}")
            stop.wait(HEARTBEAT_SECONDS)

    def set_state(value: str) -> None:
        """Cambia el estado y lo avisa al toque (sin esperar el próximo latido)."""
        state["value"] = value
        try:
            db.heartbeat(value)
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=beat, daemon=True).start()
    log(f"Recortador listo en {'GPU' if cutter.device == 'gpu' else 'CPU'}: esperando flyers del dashboard (Ctrl+C para salir).")

    try:
        while True:
            try:
                flyer = db.next_queued()
            except Exception as err:  # noqa: BLE001
                log(f"No se pudo leer la cola: {err}")
                time.sleep(poll * 3)
                continue
            if not flyer or not db.claim(flyer):
                time.sleep(poll)
                continue

            set_state("working")
            t = time.time()
            try:
                photo = requests.get(flyer["source_url"], timeout=60)
                if photo.status_code == 404 and flyer.get("cutout_plain_url"):
                    # La foto original ya no está (se cambió en la tienda): se
                    # rearma la pantalla sobre el recorte que ya había.
                    plain = requests.get(flyer["cutout_plain_url"], timeout=60)
                    plain.raise_for_status()
                    result = from_plain(plain.content)
                    log(f"Flyer {flyer['id'][:8]}: la foto original ya no existe, uso el recorte anterior")
                else:
                    photo.raise_for_status()
                    result = cutter.cut(photo.content)
                cutout_url = db.upload_cutout(flyer["id"], result.png)
                plain_url = db.upload_cutout(flyer["id"], result.plain_png, "-sin-fondo") if result.plain_png else None
                db.finish(flyer["id"], cutout_url, result.note, plain_url)
                screen = "con fondo REVOLT" if plain_url else "pantalla no encontrada"
                log(f"Flyer {flyer['id'][:8]} recortado en {time.time() - t:.1f}s ({screen})" + (f" — ojo: {result.note}" if result.note else ""))
                # Si ya estaba en la tienda, se reemplaza ahí solo, sin pasar por el dashboard.
                if flyer.get("cover_product_id"):
                    try:
                        slug = db.refresh_store_cover(flyer["id"])
                        log(f"Flyer {flyer['id'][:8]} actualizado en la tienda ({slug})")
                    except Exception as err:  # noqa: BLE001
                        log(f"Flyer {flyer['id'][:8]}: no se pudo actualizar en la tienda: {err}")
            except Exception as err:  # noqa: BLE001
                log(f"Flyer {flyer['id'][:8]} falló: {err}")
                try:
                    db.fail(flyer["id"], str(err))
                except Exception as err2:  # noqa: BLE001
                    log(f"Y no se pudo marcar como fallido: {err2}")
            finally:
                set_state("idle")
    except KeyboardInterrupt:
        log("Saliendo.")
    finally:
        stop.set()
        try:
            db.heartbeat("off")
        except Exception:  # noqa: BLE001
            pass


def main() -> None:
    # La consola de Windows no es UTF-8 por defecto: sin esto, "—" y tildes salen como �.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    load_dotenv(ROOT / ".env")
    args = sys.argv[1:]
    if len(args) == 2:
        cut_file(*args)
    elif not args:
        serve()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
