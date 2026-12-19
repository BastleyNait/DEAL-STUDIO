"""Lo mínimo de Supabase que usa el recortador: la tabla flyers, el latido y
el bucket flyers. REST directo para no cargar el SDK."""

from __future__ import annotations

import socket
from datetime import datetime, timezone
from typing import Any

import requests


class Supabase:
    def __init__(self, url: str, service_key: str) -> None:
        self.url = url.rstrip("/")
        self._http = requests.Session()
        self._http.headers.update({"apikey": service_key, "Authorization": f"Bearer {service_key}"})

    def _rest(self, method: str, path: str, **kw: Any) -> Any:
        res = self._http.request(method, f"{self.url}/rest/v1/{path}", timeout=30, **kw)
        if not res.ok:
            raise RuntimeError(f"Supabase {method} {path}: {res.status_code} {res.text[:300]}")
        return res.json() if res.content else None

    def next_queued(self) -> dict | None:
        rows = self._rest("GET", "flyers?status=eq.queued&order=created_at.asc&limit=1&select=id,source_url,attempts,cutout_plain_url,cover_product_id")
        return rows[0] if rows else None

    def claim(self, flyer: dict) -> bool:
        """Lo pasa a 'cutting' solo si sigue en cola (no lo toma otro)."""
        rows = self._rest(
            "PATCH",
            f"flyers?id=eq.{flyer['id']}&status=eq.queued",
            json={"status": "cutting", "attempts": flyer["attempts"] + 1, "error": None},
            headers={"Prefer": "return=representation"},
        )
        return bool(rows)

    def finish(self, flyer_id: str, cutout_url: str, note: str | None, plain_url: str | None = None) -> None:
        self._rest(
            "PATCH",
            f"flyers?id=eq.{flyer_id}",
            json={
                "status": "ready",
                "cutout_url": cutout_url,
                "cutout_plain_url": plain_url,
                "cutout_note": note,
                "error": None,
            },
        )

    def fail(self, flyer_id: str, error: str) -> None:
        self._rest("PATCH", f"flyers?id=eq.{flyer_id}", json={"status": "failed", "error": error[:500]})

    def requeue_stuck(self) -> None:
        """Al arrancar: lo que quedó en 'cutting' (se cerró a mitad) vuelve a la cola."""
        self._rest("PATCH", "flyers?status=eq.cutting", json={"status": "queued"})

    def upload_cutout(self, flyer_id: str, png: bytes, suffix: str = "") -> str:
        # Nombre con la hora: si se rehace el recorte, la URL cambia y nadie ve el viejo en caché.
        path = f"cutouts/{flyer_id}-{int(datetime.now().timestamp())}{suffix}.png"
        res = self._http.post(
            f"{self.url}/storage/v1/object/flyers/{path}",
            data=png,
            headers={"Content-Type": "image/png", "x-upsert": "true", "Cache-Control": "max-age=31536000"},
            timeout=60,
        )
        if not res.ok:
            raise RuntimeError(f"No se pudo subir el recorte: {res.status_code} {res.text[:300]}")
        return f"{self.url}/storage/v1/object/public/flyers/{path}"

    def heartbeat(self, state: str) -> None:
        self._rest(
            "POST",
            "studio_status",
            json={
                "id": 1,
                "last_seen_at": datetime.now(timezone.utc).isoformat(),
                "state": state,
                "device": socket.gethostname(),
            },
            headers={"Prefer": "resolution=merge-duplicates"},
        )

    def refresh_store_cover(self, flyer_id: str) -> str:
        """Vuelve a armar el flyer y reemplaza su foto en la tienda (lo mismo
        que "Actualizar en la tienda" del dashboard). Devuelve el slug."""
        res = self._http.post(
            f"{self.url}/functions/v1/publish-deal",
            json={"action": "flyer-set-cover", "id": flyer_id},
            timeout=120,
        )
        data = res.json() if res.content else {}
        if not res.ok:
            raise RuntimeError(data.get("error") or f"{res.status_code} {res.text[:200]}")
        return (data.get("data") or {}).get("slug", "")
