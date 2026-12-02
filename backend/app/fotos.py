"""Fotos de artículos normalizadas.

Todas las fotos quedan iguales en formato: cuadradas, 800 × 800 px, en WebP, con una
miniatura de 160 px para los listados. El recorte lo elige la persona en la pantalla;
acá se vuelve a normalizar todo para no depender de lo que mande el navegador.
"""
from __future__ import annotations

import base64
import binascii
import io

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

LADO = 800
LADO_MINIATURA = 160
LADO_MINIMO = 400          # con menos, la foto se vería borrosa al agrandarla
MAX_BYTES = 8 * 1024 * 1024
FORMATOS = {"JPEG", "PNG", "WEBP", "GIF"}
CALIDAD = 82


def decodificar(data: str) -> bytes:
    try:
        crudo = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="La foto llegó dañada. Probá cargarla de nuevo.") from exc
    if len(crudo) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="La foto es demasiado grande (máximo 8 MB).")
    return crudo


def _webp(imagen: Image.Image, lado: int) -> bytes:
    salida = io.BytesIO()
    imagen.resize((lado, lado), Image.Resampling.LANCZOS).save(salida, "WEBP", quality=CALIDAD, method=6)
    return salida.getvalue()


def normalizar(crudo: bytes) -> tuple[bytes, bytes]:
    """Devuelve (foto 800 px, miniatura 160 px) en WebP, recortadas al cuadrado desde el centro."""
    try:
        with Image.open(io.BytesIO(crudo)) as abierta:
            if abierta.format not in FORMATOS:
                raise HTTPException(status_code=400, detail="Formato no admitido. Usá una foto JPG, PNG o WebP.")
            abierta.seek(0)  # en un GIF animado se usa el primer cuadro
            imagen = ImageOps.exif_transpose(abierta)
            imagen.load()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="El archivo no es una foto válida.") from exc

    # Transparencias sobre fondo blanco, para que todas compartan el mismo fondo de base.
    if imagen.mode in ("RGBA", "LA", "P"):
        imagen = imagen.convert("RGBA")
        fondo = Image.new("RGB", imagen.size, (255, 255, 255))
        fondo.paste(imagen, mask=imagen.getchannel("A"))
        imagen = fondo
    else:
        imagen = imagen.convert("RGB")

    lado = min(imagen.size)
    if lado < LADO_MINIMO:
        raise HTTPException(
            status_code=400,
            detail=f"La foto tiene poca resolución ({lado} px). Usá una de al menos {LADO_MINIMO} × {LADO_MINIMO} px.",
        )
    ancho, alto = imagen.size
    izquierda, arriba = (ancho - lado) // 2, (alto - lado) // 2
    cuadrada = imagen.crop((izquierda, arriba, izquierda + lado, arriba + lado))
    return _webp(cuadrada, LADO), _webp(cuadrada, LADO_MINIATURA)
