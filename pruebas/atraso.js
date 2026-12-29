// Con la ventana trabada, ¿los monitores acumulan imágenes viejas y luego las pasan corriendo? Uso: node atraso.js URL
const { chromium } = require(process.env.PLAYWRIGHT)
;(async () => {
  const nav = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ['--no-sandbox'] })
  const p = await nav.newPage({ viewport: { width: 1280, height: 720 } })
  await p.addInitScript(() => {
    window.pintadas = []
    const o = CanvasRenderingContext2D.prototype.drawImage
    CanvasRenderingContext2D.prototype.drawImage = function (...a) { if (this.canvas.id === 'programa') pintadas.push(performance.now()); return o.apply(this, a) }
  })
  await p.goto(process.argv[2])
  await p.waitForTimeout(6000)
  const r = await p.evaluate(async () => {
    const dormir = ms => new Promise(s => setTimeout(s, ms)), cuenta = (a, b) => pintadas.filter(t => t >= a && t < b).length
    let t = performance.now(), nivel = E.sistema.vista; await dormir(4000); nivel = Math.max(nivel, E.sistema.vista)
    const normal = cuenta(t, t + 4000) / 4, golpes = []
    for (let i = 0; i < 3; i++) {
      const f = performance.now() + 3000; while (performance.now() < f);   // ventana trabada 3 s
      t = performance.now(); await dormir(2500)
      golpes.push(cuenta(t, t + 500))
    }
    return { normal, golpes, nivel }
  })
  await nav.close()
  const mal = r.normal < [11, 6, 3][r.nivel] || Math.max(...r.golpes) > 12
  console.log(`Monitor: ${r.normal.toFixed(1)} imágenes/s; en el medio segundo tras trabarse: ${r.golpes.join(', ')} (máximo 12), nivel de desahogo ${r.nivel} ${mal ? 'MAL' : 'bien'}`)
  process.exit(mal ? 1 : 0)
})().catch(e => { console.error(e); process.exit(1) })
