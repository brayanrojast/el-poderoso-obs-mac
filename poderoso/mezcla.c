/* Mezcla de capas sobre NV12. Una sola llamada por plano: Python suelta su candado mientras dura.
   Compilar: tools/compilar_mezcla.sh. Si falta, graficas.py usa numpy (igual resultado, más lento). */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define B 32

#define DENTRO static inline __attribute__((always_inline))

/* d = d * (255 - a) / 255 + p / 255.  ia = 255 - a; p = color * a; q = opacidad general 0..256. Pasos en elementos.
   s = p / 255 en 8 bits: donde la capa tapa todo basta copiarlo.
   mapa: un byte por cada B puntos de la capa (0 vacío, 1 mezcla, 2 tapa todo), mp por fila; x0 = columna de la capa donde
   empieza lo visible. Con él, lo vacío no se lee siquiera. */
DENTRO void m16(uint8_t *restrict d, ptrdiff_t dp, const uint16_t *restrict ia, const uint16_t *restrict p, const uint8_t *restrict s, ptrdiff_t sp,
                const uint8_t *restrict mapa, ptrdiff_t mp, int x0, int w, int h, int q) {
  for (int y = 0; y < h; y++, d += dp, ia += sp, p += sp, s += sp, mapa += mp) {
    for (int x = x0, fin = x0 + w; x < fin;) {
      int b = x / B, e = b + 1, m = mapa[b];
      while (m != 1 && e * B < fin && mapa[e] == m) e++; /* lo vacío y lo que tapa todo, de un solo tramo */
      int n = (e * B < fin ? e * B : fin) - x;
      const uint16_t *i = ia + x, *c = p + x;
      uint8_t *o = d + (x - x0);
      x += n;
      if (!m) continue;
      if (q >= 256) {
        if (m == 2) {
          memcpy(o, s + (x - n), n);
        } else {
          for (int k = 0; k < n; k++) {
            uint16_t v = (uint16_t)(o[k] * i[k] + c[k] + 128);
            o[k] = (uint8_t)((uint16_t)(v + (v >> 8)) >> 8);
          }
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
DENTRO void m8(uint8_t *restrict d, ptrdiff_t dp, const uint8_t *restrict a, const uint8_t *restrict p, int w, int h, int c) {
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

/* El mismo código, compilado dos veces: con AVX2 si el procesador lo tiene (todos los Mac Intel que usan Sequoia) y sin él. */
#define A16 uint8_t *d, ptrdiff_t dp, const uint16_t *ia, const uint16_t *p, const uint8_t *s, ptrdiff_t sp, const uint8_t *mapa, ptrdiff_t mp, int x0, int w, int h, int q
#define A8 uint8_t *d, ptrdiff_t dp, const uint8_t *a, const uint8_t *p, int w, int h, int c
#ifdef __x86_64__
__attribute__((target("avx2"))) static void m16_avx2(A16) { m16(d, dp, ia, p, s, sp, mapa, mp, x0, w, h, q); }
__attribute__((target("avx2"))) static void m8_avx2(A8) { m8(d, dp, a, p, w, h, c); }
#endif
int con_avx2(void) {
#ifdef __x86_64__
  return !!__builtin_cpu_supports("avx2");
#else
  return 0;
#endif
}
void mezcla16(A16, int avx2) {
#ifdef __x86_64__
  if (avx2) { m16_avx2(d, dp, ia, p, s, sp, mapa, mp, x0, w, h, q); return; }
#endif
  m16(d, dp, ia, p, s, sp, mapa, mp, x0, w, h, q);
}
void mezcla8(A8, int avx2) {
#ifdef __x86_64__
  if (avx2) { m8_avx2(d, dp, a, p, w, h, c); return; }
#endif
  m8(d, dp, a, p, w, h, c);
}
