// Dibuja la consola en Chromium sin pantalla y busca cosas montadas, cortadas o fuera de la ventana. La lanza interfaz.py.
const { chromium } = require(process.env.PLAYWRIGHT), S = ms => new Promise(r => setTimeout(r, ms))
const [edicion, base, carpeta] = process.argv.slice(2)
const ESCENAS = { clasica: 5, colombia: 12 }[edicion], HOJAS = edicion === 'colombia' ? ['rotulos', 'tarjetas', 'estilo'] : [null]
let fallas = 0
const probar = (n, ok, d = '') => { console.log((ok ? 'BIEN  ' : 'FALLA ') + `[${edicion}] ` + n + (ok || !d ? '' : ': ' + d)); fallas += !ok }

// Corre dentro de la página
const revisar = () => {
  const malas = [], W = innerWidth, H = innerHeight, ver = e => e.checkVisibility() && e.getBoundingClientRect().width > 0
  const nombre = e => `${e.tagName.toLowerCase()}${e.id ? '#' + e.id : ''}.${e.className} "${(e.textContent || '').trim().slice(0, 25)}"`
  const recorta = e => { for (let p = e.parentElement; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowY)) return p; return null }
  const zona = document.querySelector('dialog[open]') || document.body
  for (const e of zona.querySelectorAll('button,input,select,textarea,canvas,img,figure,.bloque')) {
    if (!ver(e)) continue
    const r = e.getBoundingClientRect(), caja = recorta(e)
    if (r.left < -1 || r.right > W + 1) malas.push('fuera a lo ancho ' + nombre(e))
    if (!caja && r.bottom > H + 1) malas.push('fuera por abajo ' + nombre(e))
    if (e.tagName === 'BUTTON' && e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).textOverflow !== 'ellipsis') malas.push('texto cortado ' + nombre(e))
    if (e.tagName === 'IMG' && !(e.complete && e.naturalWidth)) malas.push('imagen sin cargar ' + nombre(e) + e.src)
  }
  // Los controles no se pueden tapar entre ellos
  const B = [...zona.querySelectorAll('button,select,.mon,input[type=range]')].filter(e => ver(e) && !recorta(e)).map(e => [e, e.getBoundingClientRect()])
  for (let i = 0; i < B.length; i++) for (let j = i + 1; j < B.length; j++) {
    const [a, p] = B[i], [b, q] = B[j]
    if (a.contains(b) || b.contains(a)) continue
    const x = Math.min(p.right, q.right) - Math.max(p.left, q.left), y = Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top)
    if (x > 2 && y > 2) malas.push(`se montan ${nombre(a)} y ${nombre(b)}`)
  }
  return malas.slice(0, 6)
}

;(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROMIUM }), p = await b.newPage({ viewport: { width: 1440, height: 900 } }), errores = []
  p.on('console', m => ['error', 'warning'].includes(m.type()) && errores.push(m.text())); p.on('pageerror', e => errores.push(e.message))
  await p.goto(base); await p.waitForFunction(() => document.querySelectorAll('[data-esc]').length > 0 && E.camaras[0].senal, null, { timeout: 15000 }); await S(1200)
  const esc = await p.$$eval('[data-esc]', L => L.map(e => e.dataset.esc))
  probar('Las escenas de esta edición', esc.length === ESCENAS, esc.join())
  for (const [w, h] of [[1440, 900], [1440, 790], [1792, 1040], [1728, 1050], [1200, 790]]) {
    await p.setViewportSize({ width: w, height: h })
    for (const hoja of HOJAS) {
      if (hoja) await p.click(`[data-hoja=${hoja}]`)
      await S(350)
      const m = await p.evaluate(revisar); probar(`Consola ${w}x${h} ${hoja || ''}`, !m.length, m.join(' | '))
    }
    if (carpeta) await p.screenshot({ path: `${carpeta}/${edicion}_${w}x${h}.png` })
  }
  await p.setViewportSize({ width: 1440, height: 790 })
  for (const x of ['iphones', 'latencia', 'salud', 'ajustes', 'revisar']) {
    await p.evaluate(x => { menu(x) }, x); await S(1500)
    const m = await p.evaluate(revisar); probar('Ventana ' + x, !m.length && await p.evaluate(() => document.querySelector('#dialogo').open), m.join(' | '))
    if (carpeta) await p.screenshot({ path: `${carpeta}/${edicion}_${x}.png` })
    await p.keyboard.press('Escape'); await S(200)
    if (await p.evaluate(() => document.querySelector('#dialogo').open)) await p.evaluate(() => document.querySelector('#dialogo').close())
  }
  for (const e of esc) {   // cada botón de escena, tocado de verdad y llevado al aire
    await p.click(`[data-esc=${e}]`); await S(250); await p.keyboard.press('Space'); await p.waitForFunction(e => E.programa.tipo === e, e, { timeout: 3000 }).catch(() => 0)
    const t = await p.evaluate(() => E.programa.tipo); probar('Al aire ' + e, t === e, 'salió ' + t)
  }
  probar('Sin errores en la página', !errores.length, errores.slice(0, 3).join(' | '))
  await b.close(); process.exit(fallas ? 1 : 0)
})().catch(e => { console.log('FALLA', e.message.slice(0, 400)); process.exit(1) })
