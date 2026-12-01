# DEAL-STUDIO — recortador de laptops de REVOLT

Le saca el fondo a las fotos de las laptops **en tu PC** y sube el recorte
para que la plantilla del flyer (en la nube, `DEAL-WEB /api/flyer`) lo combine
con las specs.

```
Dashboard (Flyers)  ──pide──▶  tabla flyers (status=queued)
                                     │
            este repo, en tu PC ◀────┘  BiRefNet quita el fondo
                                     │  sube flyers/cutouts/<id>.png
                                     ▼
DEAL-WEB /api/flyer  ◀── recorte + specs ──  imagen 1080×1080 final
```

## Por qué local

El modelo de recorte (BiRefNet, ~1GB) no entra en una función de la nube. Se
probó contra IS-Net (`@imgly/background-removal-node`) con 16 fotos reales de la
tienda: IS-Net dejaba el teclado semitransparente y borraba pantallas claras.
BiRefNet las recortó bien todas. Con GPU (DirectML: AMD, NVIDIA o Intel) tarda ~3 s por foto; sin GPU, 10–45 s en CPU. `STUDIO_DEVICE=auto|gpu|cpu` en el .env (por defecto auto: si la GPU falla, sigue en CPU).

## Uso

1. Copia `.env.example` a `.env` y pon la `SUPABASE_SERVICE_ROLE_KEY` (la misma de `DEAL-PUBLISHER/.env`).
2. Arranca:

   ```powershell
   .\iniciar.ps1
   ```

   La primera vez crea el entorno de Python en `%LOCALAPPDATA%\revolt-studio`
   (fuera de OneDrive) y descarga el modelo. Después tarda unos segundos.

3. En el dashboard, sección **Flyers**: elige la laptop y la foto. El panel
   muestra si el recortador está prendido.

Recortar una foto suelta, sin el dashboard:

```powershell
.\iniciar.ps1 foto.jpg recorte.png
```

## Fotos que salen mejor

- La laptop entera en la foto, sin que la corte el borde.
- Fondo liso y sin manos u otros objetos al lado (una regla al costado
  también la recorta como parte de la laptop).
- Si el recorte se ve dudoso, el dashboard muestra el aviso y puedes elegir
  otra foto.
