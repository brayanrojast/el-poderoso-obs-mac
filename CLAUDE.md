# El poderoso OBS

App de producción en vivo: recibe iPhones por SRT, mezcla, graba y transmite. Python + GStreamer + interfaz web local. Todo en español.

## REGLA PERMANENTE: revisar la RAM antes de cualquier prueba
Hay otro Claude trabajando en este VPS, además de servicios en producción.
- Antes de cada prueba de video, Chromium, instalación grande o compilación: `free -m; uptime; df -h /`
- Continuar solo si hay **2500 MB o más en "available"**, la **carga de 1 minuto es menor de 3** y quedan **8 GB libres en disco**.
- Si no se cumple, no correrla: seguir escribiendo código y volver a revisar en 5 minutos.
- Lo pesado va siempre con: `flock /tmp/pruebas-pesadas.lock nice -n 15 COMANDO`
- Si durante la prueba "available" baja de 1000 MB, detener la prueba propia. Nunca cerrar procesos ajenos.
- La prueba de 1 hora va al final, cuando todo lo demás esté listo.
- `tools/pesado.sh COMANDO` aplica todo lo anterior (sale con 75 si no hay recursos).

## Otras reglas del VPS
- Trabajar solo en esta carpeta. No tocar contenedores, puertos, bases de datos ni carpetas ajenas. Nada de `docker prune`.
- Puertos ajenos ocupados: 1935, 8090, 8080, 5432, 80, 443, UDP 6000. El RTMP de prueba usa 19350.
- Pruebas a 540p con 2 cámaras, máximo 2.5 GB de RAM, solo en 127.0.0.1. Borrar videos y temporales al terminar. Proyecto < 5 GB.
- No transmitir a destinos reales, salvo el stream privado de YouTube que el usuario autorizó para pruebas (clave en `.dev/secretos/`, fuera de Git; nunca imprimirla).

## Dónde está cada cosa
- `poderoso/motor.py`: une todo y atiende las acciones de la interfaz (métodos `a_*`). `web.py`: HTTP + WebSocket en 127.0.0.1.
- `camara.py`, `mezclador.py`, `codificador.py`, `salidas.py`: pipelines. `graficas.py`, `escenas.py`, `sincronia.py`, `latencia.py`, `claude.py`.
- `plataforma/`: lo único que cambia entre macOS y Linux. No usar `sys.platform` en otro sitio. El motor también se usará en "OS", una distro Debian de otro repositorio (ver LINUX.md; aquí no se construye la ISO).
- `mac/`: lanzador Objective-C, empaquetado, poda y verificación. `pruebas/`: unitarias (pytest) e `integracion.py`.
- `tools/entorno_linux.sh` crea `.dev/env`. Todo comando de Python va con `.dev/env/bin/python`.

## Decisiones y trampas aprendidas
- Mismo reloj y `base_time` en todos los pipelines (`gst.crear`). Se unen con appsink/appsrc; el desfase va en `pad.set_offset` del appsrc, porque PyGObject no deja cambiar el pts de un buffer compartido.
- Todos los appsink con `async=false`: una rama cerrada con `valve` nunca hace preroll y congela el pipeline entero.
- Un emisor TS puede anunciar solo video y luego video+audio: decodebin crea pistas nuevas y hay que reemplazar la rama, no ignorarla.
- `srtsrc` no avisa cuando se va el iPhone: lo detecta un vigilante por tiempo sin cuadros (1 s = sin señal, 4 s = reconstruir).
- `stats` de srtsrc: conservar la estructura padre mientras se leen los hijos, o salen ceros.
- Cambios de escena entre cuadro y cuadro, en el hilo del compositor (`Imagen.tic`). La vertical espera 4 cuadros para que llegue el recorte.
- Gráficas con numpy sobre NV12, solo en los rectángulos ocupados; sin gráficas el cuadro pasa sin copiarse.
- Una codificación por formato, compartida por todas las transmisiones y la grabación.
- El MKV se borra solo si el MP4 dura lo esperado (se lee `moov/mvhd`).
- En SRT manda la latencia más alta de los dos extremos: el usuario usa Mavis Camera, que venía en 1000 ms.
- VideoToolbox elige el chip: no afirmar que trabaja la Radeon.
- Claude (`claude.py`): opcional, clave del usuario, solo tres ajustes con límites.
- En Mac no fijar `GST_REGISTRY_1_0` desde el lanzador: gstreamer-bundle lo concatena. Lo pone `plataforma/macos.py`.
- Mac: runner `macos-15-intel`, solo con etiqueta `v*` o a mano. La etiqueta debe coincidir con `VERSION` en `poderoso/__init__.py`.
