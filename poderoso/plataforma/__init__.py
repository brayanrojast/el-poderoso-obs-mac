"""Todo lo que cambia entre macOS y Linux vive en este paquete.

El resto del motor importa `plataforma.actual` y no pregunta por el sistema operativo.
Cada módulo ofrece: NOMBRE, DECODIFICADORES, CODIFICADORES, FUENTE_AUDIO,
preparar_entorno(), entorno_hijo(),
carpeta_datos(), carpeta_videos(), direcciones_ip(), dispositivos_audio(),
fuente_audio(id), abrir_carpeta(ruta) e info_equipo().
"""
import sys

if sys.platform == "darwin":
    from . import macos as actual
else:
    from . import linux as actual

__all__ = ["actual"]
