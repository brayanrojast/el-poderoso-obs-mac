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
