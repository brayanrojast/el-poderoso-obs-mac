# Motor en Linux (y en la distro "OS")

El motor es el mismo que en macOS. Lo propio de cada sistema está en `poderoso/plataforma/linux.py` y `macos.py`; el resto del código no pregunta por el sistema operativo.

## Arrancar

```sh
./iniciar-linux.sh            # consola en http://127.0.0.1:8800, sin abrir navegador
./iniciar-linux.sh --demo     # con cámaras simuladas
./iniciar-linux.sh --baja     # 960x540, para equipos modestos
./iniciar-linux.sh --edicion colombia   # edición "La poderosa Colombia" (SRT desde UDP 9100, datos aparte)
```

| Variable | Para qué | Valor inicial |
|---|---|---|
| `OBS_DATOS` | configuración, claves (permisos 600) y registro | `~/.local/share/el-poderoso-obs` |
| `OBS_VIDEOS` | grabaciones | carpeta de videos de XDG `/El poderoso OBS` |
| `OBS_PYTHON` | intérprete a usar | `.dev/env/bin/python` si existe; si no, `python3` |

- `GET http://127.0.0.1:8800/salud` responde 200 cuando el mezclador produce imagen y 503 si se detuvo.
- Se detiene con SIGTERM: cierra la grabación y la pasa a MP4 antes de salir. En systemd usa `TimeoutStopSec=180`.
- Imprime `LISTO http://127.0.0.1:8800/` en la salida estándar al estar listo.
- Escucha SRT en UDP 9001 a 9004 en todas las interfaces (`--host-srt 127.0.0.1` lo limita). La consola solo escucha en 127.0.0.1.
- La edición Colombia escucha en UDP 9100 a 9103 y guarda en `~/.local/share/la-poderosa-colombia`.
- `poderoso/_mezcla.so` (mezcla de gráficas en C) se compila con `tools/compilar_mezcla.sh`; `iniciar-linux.sh` lo intenta si falta. Sin él funciona, pero con mucha más CPU: al empaquetar para otra distro conviene compilarlo antes (`apt install gcc libc6-dev` solo para construir).
- No necesita ser root. Para el micrófono, el usuario debe tener sesión de PipeWire o PulseAudio.

## Dependencias de Debian

Se necesita **GStreamer 1.28** (`start-time-selection`, `appsrc` con descarte y correcciones de SRT). Al 29-12-2026 está en sid (1.28.10); trixie trae 1.26, versión con la que **no se ha probado**.

```sh
apt install python3 python3-gi python3-gst-1.0 python3-numpy python3-pil python3-lz4 \
  gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
  gstreamer1.0-plugins-ugly gstreamer1.0-libav \
  gstreamer1.0-pipewire glib-networking ca-certificates iproute2 xdg-user-dirs python3-segno
```

| Paquete | Qué aporta |
|---|---|
| plugins-base | compositor, audiomixer, appsink/appsrc, conversión |
| plugins-good | matroskamux, mp4mux, flvmux, jpegenc, rglimiter, videocrop |
| plugins-bad | srtsrc/srtsink, rtmp2sink, tsdemux, h264parse y VA-API (`vah264dec`, `vah264enc`) |
| plugins-ugly | x264enc |
| libav | avdec_h264, avenc_aac |
| glib-networking, ca-certificates | RTMPS |

- Opcional: `anthropic` (con pip, en un entorno propio) para la ayuda de Claude en el panel de latencia. Sin él, todo lo demás funciona.
- Opcional para VA-API: `intel-media-va-driver` o `mesa-va-drivers`. Se prueba al arrancar y, si falla, se usa x264enc.
- Los nombres de paquetes se tomaron del índice de Debian; la instalación con `apt` no se probó en este repositorio.

## Desarrollo sin tocar el sistema

`tools/entorno_linux.sh` instala todo dentro de `.dev/` (conda-forge, más el complemento SRT compilado). Es lo que se usó en las pruebas y en GitHub Actions.
