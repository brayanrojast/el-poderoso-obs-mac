/* Mezcla de capas sobre NV12. Una sola llamada por plano: Python suelta su candado mientras dura.
   Compilar: tools/compilar_mezcla.sh. Si falta, graficas.py usa numpy (igual resultado, más lento). */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define B 32

/* d = d * (255 - a) / 255 + p / 255.  ia = 255 - a; p = color * a; q = opacidad general 0..256. Pasos en elementos. */
void mezcla16(uint8_t *restrict d, ptrdiff_t dp, const uint16_t *restrict ia, const uint16_t *restrict p, ptrdiff_t sp, int w, int h, int q) {
  for (int y = 0; y < h; y++, d += dp, ia += sp, p += sp) {
    for (int x = 0; x < w; x += B) {
      int n = w - x < B ? w - x : B;
      const uint16_t *i = ia + x, *c = p + x;
      uint8_t *o = d + x;
      uint16_t todos = 255;
      for (int k = 0; k < n; k++) todos &= i[k];
      if (todos == 255) continue; /* bloque transparente */
      if (q >= 256) {
        for (int k = 0; k < n; k++) {
          uint16_t v = (uint16_t)(o[k] * i[k] + c[k] + 128);
          o[k] = (uint8_t)((uint16_t)(v + (v >> 8)) >> 8);
        }
      } else {
        for (int k = 0; k < n; k++) {
          uint16_t a = (uint16_t)((uint16_t)((255 - i[k]) * q) >> 8);
          uint16_t v = (uint16_t)(o[k] * (255 - a) + (((uint32_t)c[k] * (uint32_t)q) >> 8) + 128);
          o[k] = (uint8_t)((uint16_t)(v + (v >> 8)) >> 8);
        }
      }
    }
  }
}

/* Cortinillas: opacidad y color ya multiplicado, de 8 bits. c = canales por punto (1 = Y, 2 = UV) */
void mezcla8(uint8_t *restrict d, ptrdiff_t dp, const uint8_t *restrict a, const uint8_t *restrict p, int w, int h, int c) {
  for (int y = 0; y < h; y++, d += dp, a += w, p += (ptrdiff_t)w * c) {
    for (int x = 0; x < w; x += B) {
      int n = w - x < B ? w - x : B, m = n * c;
      const uint8_t *i = a + x, *s = p + (ptrdiff_t)x * c;
      uint8_t *o = d + (ptrdiff_t)x * c, alguno = 0, todos = 255, e[2 * B];
      for (int k = 0; k < n; k++) alguno |= i[k], todos &= i[k];
      if (!alguno) continue;
      if (todos == 255) { memcpy(o, s, m); continue; }
      if (c == 1) for (int k = 0; k < n; k++) e[k] = 255 - i[k];
      else for (int k = 0; k < n; k++) e[2 * k] = e[2 * k + 1] = 255 - i[k];
      for (int k = 0; k < m; k++) {
        uint16_t v = (uint16_t)(o[k] * e[k] + 128);
        v = (uint16_t)(((uint16_t)(v + (v >> 8)) >> 8) + s[k]);
        o[k] = v > 255 ? 255 : (uint8_t)v;
      }
    }
  }
}
