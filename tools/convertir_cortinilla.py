"""Pasa una cortinilla WebM con transparencia al formato del motor (NV12 premultiplicado + alfa, comprimido por cuadro).

Uso: python tools/convertir_cortinilla.py entrada.webm salida.cortinilla
Se hace una sola vez, al preparar una edición: así la app no depende de que haya un decodificador VP9 con alfa.
"""
import os
import struct
import subprocess
import sys
import lz4.block

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from poderoso.graficas import a_yuv  # noqa: E402

W, H = 1920, 1080
p = subprocess.Popen(["ffmpeg", "-v", "error", "-c:v", "libvpx-vp9", "-i", sys.argv[1], "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                     stdout=subprocess.PIPE)
partes = []
while len(b := p.stdout.read(W * H * 4)) == W * H * 4:
    im = np.frombuffer(b, np.uint8).reshape(H, W, 4)
    a = im[..., 3].astype(np.float32) / 255
    a[a < .012] = 0
    filas = np.where(a.any(1))[0]
    if not len(filas):
        partes.append(struct.pack("<HHI", 0, 0, 0))
        continue
    y0, y1 = filas[0] // 2 * 2, min(H, (filas[-1] + 2) // 2 * 2)
    y, uv = a_yuv(im[..., :3])
    a2 = a.reshape(H // 2, 2, W // 2, 2).mean((1, 3))
    f = lambda v: np.round(v).astype(np.uint8)
    planos = [f(255 * a)[y0:y1], f(y * a)[y0:y1], f(255 * a2)[y0 // 2:y1 // 2], f(uv * a2[..., None])[y0 // 2:y1 // 2]]
    z = lz4.block.compress(b"".join(x.tobytes() for x in planos), mode="high_compression", compression=12)
    partes.append(struct.pack("<HHI", y0, y1, len(z)) + z)
with open(sys.argv[2], "wb") as s:
    s.write(struct.pack("<4sHHH", b"COR4", W, H, len(partes)) + b"".join(partes))
print(sys.argv[2], len(partes), "cuadros", os.path.getsize(sys.argv[2]) // 1024, "KB")
