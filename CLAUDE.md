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

- `poderoso/ediciones/colombia/` y `colombia.py`, `chat.py`, `cortinilla.py`, `reproductor.py`, `web/colombia.js`: edición "La poderosa Colombia". `mezcla.c` + `mezcla.py`: mezcla de capas en C (la compila `tools/compilar_mezcla.sh`; sin ella se usa numpy, mucho más lento).
- `pruebas/dibujo.py` dibuja la edición sin cámaras ni tiempo real. `pruebas/integracion_colombia.py` la recorre completa.

## Dos ediciones, un motor
- Se elige con `--edicion clasica|colombia` o `PODEROSO_EDICION`. En Mac son dos apps (`mac/empaquetar.sh VERSION EDICION`), con datos y grabaciones aparte. La Colombia escucha SRT desde el 9100 porque los iPhones del usuario ya tienen 9100 y 9101 en Mavis.
- La edición Colombia copia el paquete de OBS "OBS-Orquidea-29" del usuario: medidas, colores y animaciones salen de su página original (1920x1080). La vertical es adaptación propia. Cualquier cambio visual se compara con ese original.
- No se incluyó el control desde el celular de ese paquete: la consola solo escucha en 127.0.0.1.
- El fondo en movimiento de las escenas con cámaras viene apagado (en el VPS satura; en el Mac falta medirlo).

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
- El programa arranca siempre en 1080p30 (decisión del usuario, 2026-12-29), también en "OS" aunque su medición proponga menos. Solo `--baja`, para pruebas, lo reduce.
- Incrustar la consola: solo la página, solo desde `http://127.0.0.1:8801` y solo con `OS_PANEL=1` en Linux (`web.py:_en_panel`). En Mac, nunca.
- `avenc_aac` retrasa el sonido 1024 muestras (21 ms) sin declararlo: se descuenta en `salidas.py` (`PRIMA_AAC`).
- `mac/verificar.sh`: cada paso con límite de tiempo; una tarea de Mac cancelada a la fuerza no deja registro.
- En macOS, un `fork` con video en marcha congela la copia y cuelga a quien la lanzó. Todo programa auxiliar se abre con `**SIN_COPIA` (posix_spawn), ruta completa y sin `cwd`; hay una prueba que lo vigila. La IP se refresca cada 6 s, nunca en `estado()`.
- `vtdec` sin restricciones entrega imágenes de Vulkan, y abrir Vulkan (MoltenVK) aborta la app dentro de Metal ("Command Queue Creation Validation"). Por eso nunca se deja a decodebin elegirlo: H.264 y H.265 se decodifican con `gst.desc_decodificador`, que le pide memoria normal en la misma unión. `mac/verificar.sh` falla si aparece Vulkan.
- `vtdec` cerró la app en la máquina virtual de GitHub (Metal aborta). El hardware se prueba en otro proceso (`gst.funciona`, `sondeo.py`) y, si falla, se usa software. Tras dos cierres de golpe el lanzador arranca con `PODEROSO_SEGURO=1`.
- VideoToolbox elige el chip: no afirmar que trabaja la Radeon.
- Claude (`claude.py`): opcional, clave del usuario, solo tres ajustes con límites.
- En Mac no fijar `GST_REGISTRY_1_0` desde el lanzador: gstreamer-bundle lo concatena. Lo pone `plataforma/macos.py`.
- Mac: runners `macos-15-intel` y `macos-15` (Apple Silicon), solo con etiqueta `v*` o a mano; se publica solo si pasan los dos. Cada uno compila nativo para su procesador (`uname -m`). La etiqueta debe coincidir con `VERSION` en `poderoso/__init__.py`.
- Muchas operaciones pequeñas de numpy en el hilo de video se atascan esperando el candado de Python aunque sobre CPU. Dibujar con una sola llamada nativa por capa.
- `videoconvertscale` escalando y convirtiendo a la vez cuesta varias veces más que `videoscale ! videoconvert`. En las cámaras se deja el escalado fino por calidad.
- Si el compositor se atrasa más de 400 ms se le manda un evento QoS para que salte cuadros; sin eso acumulaba segundos de atraso y el video quedaba más corto que el audio.
- Los videos de escena se cargan al pasar a previo (`Mezclador.calentar`) y con 2 hilos de decodificación: abrirlos en el corte congelaba el vivo.
- Cortinillas en LZ4, con la descompresión compartida entre horizontal y vertical (zlib por separado no alcanzaba).
- El colchón de cada cámara (`camara.Ajustador`) se abre al instante y se cierra con 4 s limpios: antes, un tirón dejaba la imagen atrasada hasta 20 s.
- Cada salida se suscribe con un nombre único y con candado: reiniciar rápido una transmisión dejaba muda a la nueva.
- Si el codificador falla dos veces seguidas en marcha, o recibe imagen 5 s sin entregar nada, se sigue con x264enc.
- `mezcla.c`: cada capa lleva un mapa de zonas vacías, mixtas y opacas; se compila con y sin AVX2 en el mismo archivo. Cualquier cambio debe dar la misma imagen byte por byte.
- `pruebas/interfaz.py [edicion] [carpeta]` abre la consola en Chromium y busca controles montados, cortados o fuera de la ventana en varios tamaños (el MacBook de 16" incluido). Pasarla tras tocar `web/`. No corre en GitHub.
- La consola contesta "ya" cuando termina de dibujar y solo entonces recibe lo siguiente, siempre lo más nuevo (`web.py:Cliente`). Sin eso, una ventana lenta acumulaba imágenes y las pasaba en cámara rápida. Lo vigila `pruebas/atraso.js`.
- Si el equipo va apretado o macOS baja la velocidad del procesador por calor, ceden los monitores (15, 8 o 4 por segundo, `motor.Desahogo`), nunca la salida. El ritmo de los monitores va por reloj y no por el tiempo del video (`gst.Ritmo`).
- La salida vertical tiene su propio pipeline (`Mezclador.pipe_v`), que no existe cuando está apagada. Con dos cámaras a 540p, apagarla y activar el Modo fresco bajó el motor de 113 % a 85 % de un núcleo.
- `salud.py` da los consejos del panel Salud y `latencia.resumen` lo que se ve en cada cámara. Hasta 260 ms no se avisa: el usuario trabaja con 200.
- `mezcla.comprobar()` compara la mezcla compilada con numpy en el equipo real; `mac/verificar.sh` lo exige.
- Rediseño aprobado por el usuario el 2026-12-29 para la 0.2.0: oscuro por defecto, claro en Ajustes, toque amarillo en Colombia y lima en la clásica, coral = al aire, verde = previo. Orden: 0.1.4 calor, latencia y salud; 0.1.5 medidores en dB, audífonos y prueba automática; 0.2.0 diseño. Su guía y la maqueta están en `tmp/maqueta/`, fuera de Git: la guía es del usuario y no se publica.
- Una cámara cuenta como "vista" para el rescate solo tras 3 s estable: al conectarse titubea y disparaba la pausa.
- El repositorio es `brayanrojast/el-poderoso-obs-mac` (público desde el 2026-12-29 por decisión del usuario: no subir nada privado). `brayanrojast/el-poderoso-obs` es otro proyecto del usuario, en Rust y público: no tocarlo.

## Complemento para OBS Studio: "Sincronizar micrófonos" (`complemento-obs/`)
- Pedido por el usuario el 2026-12-30 tras un vivo con OBS (unos micrófonos llegaban tarde y sonaba eco). Para Windows y Mac, OBS 32 o más nuevo. C++ y Qt, con la plantilla oficial de OBS. Va aparte de las apps: etiqueta `complemento-vX` (igual a `version` en `buildspec.json`), flujo `complemento.yml`, Release sin marcar como el más nuevo.
- `medir.cpp` (sin OBS) encuentra las palmadas y mide; `escucha.cpp` lee la mezcla de cada fuente en el hilo de audio, ya con su desfase; `ventana.cpp` es la interfaz; `prueba.cpp` es la prueba dentro de OBS, solo si existe `SINCRO_PRUEBA`.
- No se usa `obs_source_add_audio_capture_callback`: entrega los tiempos originales, sin el desfase ni las correcciones de OBS.
- OBS no aplica al sonido en marcha un desfase que pasa de 0 a otro valor, solo el cambio siguiente: se pasa primero por 1 ms.
- Una fuente que llega muy justa queda corrida un bloque (1024 muestras, 21 ms). Por eso se vuelve a medir después de aplicar y se afina.
- Windows también se puede compilar y probar en el VPS, sin GitHub (2026-12-30, cuando GitHub no asignaba máquinas: fue una falla y falta de cupo de GitHub, visible en las anotaciones del trabajo y en githubstatus.com, no el presupuesto de la cuenta): clang-cl 19 + xwin (por IPv4) en un entorno aislado, y OBS 32 y 33 de Windows en Wine 12 con `Renderer=OpenGL`. Con Wine 8 OBS se cierra solo, y con Direct3D se queda pegado. Guiones en `.dev/windows-desde-linux/`, fuera de Git.
- Se define `_DISABLE_CONSTEXPR_MUTEX_CONSTRUCTOR`: sin eso, un PC con librerías viejas de Visual C++ puede cerrar OBS al usar un candado.
- En la Mac Intel de GitHub, Homebrew ya no trae programas listos y compila CMake desde cero (más de 40 min): el `.Brewfile` solo pide lo que ya viene instalado y no actualiza.
