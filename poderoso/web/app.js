'use strict'
const $ = (s, r = document) => r.querySelector(s)
const $$ = (s, r = document) => [...r.querySelectorAll(s)]
const h = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
let E = null, fmt = 'h', avisoVisto = 0, medidas = { c: [[0, 0], [0, 0], [0, 0], [0, 0]], mic: [0, 0], m: [0, 0] }
const imagenes = {}

async function api(accion, datos = {}, callar) {
  let r
  try {
    r = await fetch('/api/accion', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Poderoso': '1' }, body: JSON.stringify({ accion, datos }) })
  } catch { if (!callar) avisar('El motor no responde', 'alerta'); throw new Error('red') }
  const j = await r.json()
  if (!r.ok) { if (!callar) avisar(j.error, 'alerta'); throw new Error(j.error) }
  return j.resultado
}
// Lo que cambia la escena va en fila: con dos teclas seguidas, el corte no puede adelantarse al previo
const EN_FILA = ['previo', 'cortar', 'fundir', 'cortinilla']
let fila_ = Promise.resolve()
const hacer = (...a) => {
  const f = () => api(...a).catch(() => {})
  return EN_FILA.includes(a[0]) ? (fila_ = fila_.then(f)) : f()
}

function avisar(texto, nivel = 'info') {
  const d = document.createElement('div')
  d.textContent = texto; d.className = nivel
  $('#avisos').append(d)
  while ($('#avisos').children.length > 3) $('#avisos').firstChild.remove()
  setTimeout(() => d.remove(), nivel === 'alerta' ? 7000 : 3500)
}

/* ---------- conexión ---------- */
function conectar() {
  const ws = new WebSocket(`ws://${location.host}/ws`)
  ws.binaryType = 'arraybuffer'
  ws.onopen = () => { $('#sin-motor').hidden = true }
  ws.onclose = () => { $('#sin-motor').hidden = false; setTimeout(conectar, 1000) }
  let dibujos = []
  const dibujar = async datos => {
    const id = new Uint8Array(datos, 0, 1)[0]
    try {
      const b = await createImageBitmap(new Blob([new Uint8Array(datos, 1)], { type: 'image/jpeg' }))
      imagenes[id]?.close?.(); imagenes[id] = b
      pintar(id)
    } catch { }
  }
  ws.onmessage = (m) => {
    if (typeof m.data !== 'string') { dibujos.push(dibujar(m.data)); return }
    const d = JSON.parse(m.data)
    // El motor no manda nada más hasta saber que esto ya se dibujó: así nunca hay imágenes viejas en fila
    if (d.t === 'fin') { Promise.all(dibujos).then(() => ws.readyState === 1 && ws.send('ya')); dibujos = []; return }
    if (d.t === 'm') { medidas = d; return }
    const primero = !E
    E = d
    if (primero) { armar(); avisoVisto = Math.max(0, ...d.avisos.map(a => a.id)) }
    refrescar()
  }
}

/* ---------- monitores ---------- */
function pintar(id) {
  if (!E) return
  const b = imagenes[id]
  if (id <= 4) {
    const c = $(`#cam${id} canvas`)
    if (c) c.getContext('2d').drawImage(b, 0, 0, c.width, c.height)
    if (E.previo.cams.includes(id)) pintarPrevio()
  } else {
    const c = id === 5 ? $('#programa') : $('#vertical')
    c.getContext('2d').drawImage(b, 0, 0, c.width, c.height)
  }
}
function pintarPrevio() {
  const c = $('#previo'), x = c.getContext('2d'), k = c.width / 1600
  x.fillStyle = E.ajustes.pausa.fondo; x.fillRect(0, 0, c.width, c.height)
  if (E.co) previoCo(x, c.width, c.height)
  for (const g of E.geometria.h) {
    const b = E.camaras[g.cam - 1].senal && imagenes[g.cam]
    if (b) x.drawImage(b, g.x * k, g.y * k, g.w * k, g.h * k)
    else {
      x.fillStyle = '#0a0b0b'; x.fillRect(g.x * k, g.y * k, g.w * k, g.h * k)
      x.fillStyle = '#a5a8a6'; x.font = `600 ${Math.max(18, g.h * k * .09)}px "Barlow Condensed"`; x.textAlign = 'center'
      x.fillText(`Cámara ${g.cam} sin señal`, (g.x + g.w / 2) * k, (g.y + g.h / 2) * k)
    }
  }
  if (E.co) previoCo(x, c.width, c.height, true)
  if (E.previo.tipo === 'pausa') {
    x.fillStyle = E.ajustes.pausa.color; x.font = '700 54px "Barlow Condensed"'; x.textAlign = 'center'
    x.fillText(E.ajustes.pausa.texto.split('\n')[0] || 'Pausa', c.width / 2, c.height / 2 + 16)
  }
}

/* ---------- armado inicial ---------- */
const CLASICAS = ['completa', 'recuadro', 'dos', 'cuatro', 'pausa']   // las demás son de la edición Colombia
const ESC = {
  completa: ['Completa', '<rect x="1" y="1" width="30" height="16" rx="1"/>'],
  recuadro: ['Recuadro', '<path d="M1 1h16v8h14v8H1z"/><rect x="19" y="1" width="12" height="6"/>'],
  dos: ['Dos', '<rect x="1" y="4" width="14" height="10"/><rect x="17" y="4" width="14" height="10"/>'],
  cuatro: ['Cuatro', '<rect x="1" y="1" width="14" height="7"/><rect x="17" y="1" width="14" height="7"/><rect x="1" y="10" width="14" height="7"/><rect x="17" y="10" width="14" height="7"/>'],
  pausa: ['Pausa', '<rect x="9" y="1" width="5" height="16"/><rect x="18" y="1" width="5" height="16"/>'],
}
function armar() {
  $('#camaras').innerHTML = E.camaras.map(c => `<button class="cam" id="cam${c.n}" data-cam="${c.n}"><canvas width="480" height="243"></canvas>
    <div class="vacia" hidden></div><div class="pie"><b>${c.n}</b><span class="nom"></span><span class="dat"></span></div></button>`).join('')
  $('#escenas').innerHTML = Object.entries(ESC).filter(([k]) => CLASICAS.includes(k)).map(([k, [n, s]]) => `<button class="tecla esc" data-esc="${k}"><svg viewBox="0 0 32 18">${s}</svg>${n}</button>`).join('')
  $('#teclas').innerHTML = [1, 2, 3, 4].map(n => `<button class="tecla" data-cam="${n}">${n}</button>`).join('')
  const canal = (id, nom, cam) => `<div class="canal" data-canal="${id}"><div class="nom"><span>${nom}</span>
    <button class="mini mudo" title="Silenciar">Silencio</button></div>
    <canvas class="aguja" width="300" height="118"></canvas>
    <div class="fila"><input type="range" class="vol" min="0" max="1.5" step="0.01" aria-label="Volumen de ${nom}"></div>
    ${cam ? `<div class="fila retardo"><button class="mini sigue" title="Solo suena cuando está al aire">Sigue video</button><label class="fila" style="margin:0 0 0 auto;gap:4px"><input type="number" class="ret" min="0" max="800" step="10" aria-label="Retraso en milisegundos"> ms</label></div>`
      : id === 'mic' ? '<div class="fila retardo"><button class="mini elegir">Elegir</button><label class="fila" style="margin:0 0 0 auto;gap:4px"><input type="number" class="ret" min="0" max="800" step="10" aria-label="Retraso en milisegundos"> ms</label></div>'
        : '<div class="fila retardo" style="height:24px">Con limitador</div>'}</div>`
  $('#canales').innerHTML = [1, 2, 3, 4].map(n => canal(n, 'Cámara ' + n, true)).join('') + canal('mic', 'Micrófono') + canal('m', 'Máster')
  if (E.co) armarCo(); else armarGraficas()
  requestAnimationFrame(agujas)
}

/* ---------- medidores de aguja ---------- */
const pos = {}
let agujaAntes = 0
function agujas(t = 0) {
  requestAnimationFrame(agujas)
  const cada = E.sistema.vista ? 90 : 33                             // las medidas llegan 15 veces por segundo
  if (t - agujaAntes < cada - 4) return
  const k = 1 - Math.pow(.75, Math.min(200, t - agujaAntes) / 16.7); agujaAntes = t
  for (const el of $$('.canal')) {
    const id = el.dataset.canal
    const [pico, rms] = id === 'mic' ? medidas.mic : id === 'm' ? medidas.m : medidas.c[id - 1]
    const db = 20 * Math.log10(Math.max(1e-4, rms)) + 14            // 0 VU = -14 dBFS
    const meta = Math.max(0, Math.min(1, db <= -20 ? (db + 40) / 20 * .1 : db <= 0 ? .1 + Math.pow((db + 20) / 20, 1.6) * .62 : .72 + db / 6 * .28))
    pos[id] = (pos[id] ?? 0) + (meta - (pos[id] ?? 0)) * k
    dibujarAguja($('.aguja', el), pos[id], pico > .97)
  }
}
function dibujarAguja(c, v, tope) {
  const x = c.getContext('2d'), W = c.width, H = c.height, cx = W / 2, cy = H * 1.42, R = H * 1.13
  const ang = f => -Math.PI / 2 + (f - .5) * 1.32
  x.fillStyle = '#efe6cd'; x.fillRect(0, 0, W, H)
  const arco = (a, b, col, g) => { x.beginPath(); x.strokeStyle = col; x.lineWidth = g; x.arc(cx, cy, R, ang(a), ang(b)); x.stroke() }
  arco(0, .72, '#2a2620', 2.5); arco(.72, 1, '#c8281c', 8)
  x.font = '600 19px "Barlow Condensed"'; x.textAlign = 'center'
  for (const d of [-20, -10, -5, 0, 3, 6]) {
    const f = d <= 0 ? .1 + Math.pow((d + 20) / 20, 1.6) * .62 : .72 + d / 6 * .28
    x.fillStyle = x.strokeStyle = d > 0 ? '#c8281c' : '#2a2620'
    const a = ang(f), s = Math.cos(a), t = Math.sin(a)
    x.lineWidth = 2; x.beginPath(); x.moveTo(cx + s * R, cy + t * R); x.lineTo(cx + s * (R + 9), cy + t * (R + 9)); x.stroke()
    x.fillText(Math.abs(d), cx + s * (R + 20), cy + t * (R + 20) + 5)
  }
  x.beginPath(); x.fillStyle = tope ? '#f0392b' : '#8f2f27'; x.arc(W - 20, H - 17, 7, 0, 7); x.fill()
  const a = ang(v)
  x.strokeStyle = '#16130f'; x.lineWidth = 3; x.beginPath(); x.moveTo(cx + Math.cos(a) * R * .3, cy + Math.sin(a) * R * .3); x.lineTo(cx + Math.cos(a) * (R + 5), cy + Math.sin(a) * (R + 5)); x.stroke()
}

/* ---------- refresco ---------- */
const poner = (el, v) => { if (document.activeElement !== el && el.value !== String(v)) el.value = v }
const cls = (el, o) => { for (const k in o) el.classList.toggle(k, !!o[k]) }
const nombreEsc = e => !e.cams.length ? ESC[e.tipo][0] : e.tipo === 'completa' ? E.camaras[e.cams[0] - 1].cfg.nombre : `${ESC[e.tipo][0]} ${e.cams.join(' + ')}`
const reloj = s => [s / 3600 | 0, (s / 60 | 0) % 60, s % 60].map(v => String(v).padStart(2, '0')).join(':')

function refrescar() {
  for (const a of E.avisos) if (a.id > avisoVisto) { avisoVisto = a.id; avisar(a.texto, a.nivel) }
  const peor = E.camaras.map(c => c.lat).filter(Boolean).sort((a, b) => b.total - a.total)[0]
  const s = E.sistema, bit = E.destinos.reduce((t, d) => t + (d.tx?.kbps || 0), 0)
  $('#estado').innerHTML = `<span class="${s.fps.h < 28 ? 'mal' : ''}">Cuadros <b>${s.fps.h}/s</b></span>
    ${s.perdidos ? `<span class="mal">Perdidos <b>${s.perdidos}</b></span>` : ''}${peor ? `<span class="${peor.nivel === 'bien' ? '' : 'mal'}" title="Estimada. Para el dato exacto usa Latencia > Medir ahora">Latencia <b>${peor.total} ms</b></span>` : ''}
    <span class="${s.cpu > 80 ? 'mal' : ''}">CPU <b>${s.cpu ?? 0} %</b></span><span>Subida <b>${(bit / 1000).toFixed(1)} Mb/s</b></span>${s.vista ? `<span title="El equipo va apretado: los monitores de esta ventana van más despacio para cuidar la transmisión. Lo que sale no cambia">Monitor <b>ligero</b></span>` : ''}
    <span class="${s.disco_gb < 10 ? 'mal' : ''}">Disco <b>${s.disco_gb ?? 0} GB</b>${s.horas ? `, ${s.horas > 99 ? '99+' : s.horas} h` : ''}</span>
    ${s.codificador ? `<span>Codifica <b>${h(s.codificador)}</b></span>` : ''}`
  $('#t-previo').textContent = nombreEsc(E.previo); $('#t-programa').textContent = nombreEsc(E.programa)
  $('.mon.vertical').classList.toggle('no', !E.ajustes.vertical_activa)
  for (const c of E.camaras) {
    const el = $('#cam' + c.n), v = $('.vacia', el)
    cls(el, { previo: E.previo.cams.includes(c.n) && !E.programa.cams.includes(c.n), programa: E.programa.cams.includes(c.n) })
    v.hidden = c.senal
    if (!c.senal) {
      v.textContent = c.reconexiones ? 'Sin señal. Esperando que vuelva' : 'Esperando el iPhone'
      $('canvas', el).getContext('2d').clearRect(0, 0, 480, 243)
    }
    $('.nom', el).textContent = c.cfg.nombre
    $('.dat', el).textContent = c.lat ? `${c.lat.total} ms  ${Math.round(c.fps)}/s  ${(c.kbps / 1000).toFixed(1)} Mb/s` : ''
    $('.dat', el).title = c.lat ? [c.lat.que, c.formato, c.decodificador].filter(Boolean).join(' · ') : ''
    cls($('.dat', el), { alta: c.lat && c.lat.nivel !== 'bien' })
    const k = $(`.canal[data-canal="${c.n}"]`)
    $('.nom span', k).textContent = c.cfg.nombre
    poner($('.vol', k), c.cfg.volumen); poner($('.ret', k), c.cfg.retraso)
    cls($('.mudo', k), { rojo: c.cfg.silencio }); cls($('.sigue', k), { si: c.cfg.sigue_video })
  }
  const mk = $('.canal[data-canal=mic]'), ma = $('.canal[data-canal=m]')
  poner($('.vol', mk), E.mic.volumen); poner($('.ret', mk), E.mic.retraso); cls($('.mudo', mk), { rojo: E.mic.silencio })
  $('.elegir', mk).textContent = E.mic.dispositivo ? (E.mic.error ? 'Con error' : 'Cambiar') : 'Elegir'; $('.elegir', mk).title = E.mic.error || E.mic.dispositivo
  poner($('.vol', ma), E.master.volumen); cls($('.mudo', ma), { rojo: E.master.silencio })
  for (const b of $$('[data-esc]')) cls(b, { verde: b.dataset.esc === E.previo.tipo, roja: b.dataset.esc === E.programa.tipo && b.dataset.esc !== E.previo.tipo })
  for (const b of $$('#teclas button')) {
    const n = +b.dataset.cam, p = E.programa.cams.includes(n)
    cls(b, { roja: p, verde: !p && E.previo.cams.includes(n) })
  }
  cls($('#fundido'), { roja: E.fundiendo })
  poner($('#dur'), E.ajustes.fundido); $('#dur-t').textContent = (E.ajustes.fundido / 1000).toFixed(1) + ' s'
  const g = E.grabacion, act = g.archivos.find(a => a.estado === 'grabando'), conv = g.archivos.some(a => a.estado === 'convirtiendo')
  cls($('#grabar'), { roja: g.activa })
  $('#grabar').innerHTML = act ? `Detener grabación <small>${reloj(act.segundos)}</small>` : conv ? 'Guardando MP4…' : 'Grabar'
  $('#grabar').disabled = conv && !act
  const firma = JSON.stringify(E.destinos)
  if ($('#destinos').dataset.f !== firma) {
    $('#destinos').dataset.f = firma
    $('#destinos').innerHTML = E.destinos.map(d => {
      const t = d.tx, est = !t ? (d.clave ? `Clave ${d.clave}` : 'Sin clave') : t.estado === 'transmitiendo' ? `En línea ${reloj(t.segundos)}, ${(t.kbps / 1000).toFixed(1)} Mb/s` : t.estado === 'reconectando' ? `Reconectando: ${t.detalle}` : 'Conectando…'
      return `<div class="destino" data-id="${h(d.id)}"><div class="info"><b>${h(d.nombre)}</b><small title="${h(est)}">${d.formato === 'v' ? 'Vertical' : 'Horizontal'}. ${h(est)}</small></div>
        ${t ? '' : '<button class="mini editar">Editar</button>'}<button class="tecla bt ${t ? 'roja' : ''} tx">${t ? 'Detener' : 'Transmitir'}</button></div>`
    }).join('') || '<p class="nota">Agrega YouTube, Instagram u otro destino RTMP. Puedes transmitir a varios a la vez.</p>'
  }
  cls($('#b-demo'), { si: E.demo }); $('#b-demo').textContent = E.demo ? 'Quitar demo' : 'Demo'
  if (E.co) refrescarCo(); else refrescarGraficas()
  if (E.previo.tipo === 'pausa' || E.co || !E.previo.cams.some(n => E.camaras[n - 1].senal)) pintarPrevio()
}

/* ---------- gráficas ---------- */
const GR = {
  nombre: ['Nombre y cargo', [['nombre', 'text', 'Nombre'], ['cargo', 'text', 'Cargo']], [['color', 'Acento'], ['fondo', 'Fondo'], ['texto', 'Texto']]],
  marcador: ['Marcador', null, [['color_a', 'Local'], ['color_b', 'Visita'], ['fondo', 'Puntos'], ['texto', 'Texto']]],
  cintillo: ['Cintillo', [['etiqueta', 'text', 'Etiqueta (opcional)'], ['mensaje', 'text', 'Mensaje que se desplaza']], [['color', 'Acento'], ['fondo', 'Fondo'], ['texto', 'Texto']]],
  logo: ['Logo', null, []],
}
function armarGraficas() {
  $('#g-lista').innerHTML = Object.entries(GR).map(([k, [t, campos, col]]) => {
    let c = (campos || []).map(([f, , p]) => `<input type="text" data-c="${f}" placeholder="${p}" aria-label="${p}" maxlength="${f === 'mensaje' ? 1500 : 80}">`).join('')
    if (k === 'nombre' || k === 'cintillo') c = campos.map(([f, , p]) => `<input type="text" data-c="${f}" placeholder="${p}" aria-label="${p}" maxlength="${f === 'mensaje' ? 1500 : 80}">`).join('')
    if (k === 'marcador') c = ['a', 'b'].map(x => `<div class="lin"><input type="text" data-c="${x}" placeholder="${x === 'a' ? 'Local' : 'Visita'}" aria-label="Equipo ${x === 'a' ? 'local' : 'visita'}" maxlength="40"><div class="punto"><button class="mini" data-p="${x}" data-d="-1" aria-label="Restar punto">−</button><input type="text" inputmode="numeric" data-c="puntos_${x}" data-num aria-label="Puntos"><button class="mini" data-p="${x}" data-d="1" aria-label="Sumar punto">+</button></div></div>`).join('') + '<input type="text" data-c="periodo" placeholder="Periodo o tiempo (opcional)" aria-label="Periodo" maxlength="20">'
    if (k === 'logo') c = '<div class="lin"><button class="mini subir" style="height:28px">Subir PNG</button><select data-c="posicion" aria-label="Posición"><option value="izquierda">Izquierda</option><option value="centro">Centro</option><option value="derecha">Derecha</option></select></div><div class="lin"><label>Tamaño <input type="range" data-c="tamano" data-num min="3" max="40"></label></div>'
    if (k === 'cintillo') c += '<div class="lin"><label>Velocidad <input type="range" data-c="velocidad" data-num min="30" max="400" step="10"></label></div>'
    return `<div class="graf" data-g="${k}"><div class="cab"><b>${t}</b><button class="tecla ver">Mostrar</button></div>${c}
      ${col.length ? `<div class="lin">${col.map(([f, n]) => `<label class="col"><input type="color" data-c="${f}">${n}</label>`).join('')}</div>` : ''}</div>`
  }).join('') + '<button class="plano" id="copiar"></button>'
}
function refrescarGraficas() {
  for (const b of $$('.pestanas button')) cls(b, { si: b.dataset.f === fmt })
  for (const el of $$('.graf')) {
    const d = E.graficas[fmt][el.dataset.g]
    for (const i of $$('[data-c]', el)) poner(i, d[i.dataset.c])
    const b = $('.ver', el); cls(b, { roja: d.visible }); b.textContent = d.visible ? 'Quitar' : 'Mostrar'
  }
  $('#copiar').textContent = fmt === 'h' ? 'Copiar estas gráficas a la vertical' : 'Copiar estas gráficas a la horizontal'
}
const grafica = (tipo, cambios) => hacer('grafica', { formato: fmt, tipo, cambios })

/* ---------- eventos ---------- */
let espera = {}
const luego = (k, f, ms = 120) => { clearTimeout(espera[k]); espera[k] = setTimeout(f, ms) }
function aPrevio(n) {
  if (!E) return
  const p = E.previo, uno = ['completa', 'pausa', 'comienza', 'arpa', 'joropo', 'volvemos', 'gracias'].includes(p.tipo)
  const cams = uno ? [n] : p.tipo === 'chat' ? [n] : p.tipo === 'cuatro' ? [n, ...p.cams.filter(c => c !== n)] : [n, ...p.cams.filter(c => c !== n)].slice(0, 2)
  hacer('previo', { escena: { tipo: uno ? 'completa' : p.tipo, cams } })
}
document.addEventListener('click', async (e) => {
  const t = e.target.closest('button,[data-cam]'); if (!t || !E) return
  if (t.dataset.cam) return aPrevio(+t.dataset.cam)
  if (t.dataset.esc) return hacer('previo', { escena: { tipo: t.dataset.esc, cams: E.previo.cams.length ? E.previo.cams : [1] } })
  if (t.dataset.panel) return PANELES[t.dataset.panel]()
  if (t.dataset.f) { fmt = t.dataset.f; document.activeElement?.blur(); return refrescarGraficas() }
  if (t.id === 'corte') return hacer('cortar')
  if (t.id === 'fundido') return hacer('fundir')
  if (t.id === 'grabar') return hacer('grabar', { activo: !E.grabacion.activa })
  if (t.id === 'nuevo-destino') return PANELES.destino()
  if (t.id === 'copiar') return hacer('copiar_graficas', { hacia: fmt === 'h' ? 'v' : 'h' }).then(() => avisar('Gráficas copiadas'))
  if (t.id === 'sincronizar') return sincronizar(t)
  if (t.id === 'd-cerrar') return $('#dialogo').close()
  const de = t.closest('.destino')
  if (de) {
    const d = E.destinos.find(x => x.id === de.dataset.id)
    if (t.classList.contains('editar')) return PANELES.destino(d)
    return hacer('transmitir', { id: d.id, activo: !d.tx })
  }
  const ca = t.closest('.canal')
  if (ca) {
    const id = ca.dataset.canal, src = id === 'mic' ? E.mic : id === 'm' ? E.master : E.camaras[id - 1].cfg
    if (t.classList.contains('elegir')) return PANELES.microfono()
    return audio(id, t.classList.contains('mudo') ? { silencio: !src.silencio } : { sigue_video: !src.sigue_video })
  }
  const g = t.closest('.graf')
  if (g) {
    const k = g.dataset.g, d = E.graficas[fmt][k]
    if (t.classList.contains('ver')) {
      const cambios = { visible: !d.visible }
      for (const i of $$('[data-c]', g)) cambios[i.dataset.c] = i.hasAttribute('data-num') ? Number(i.value) || 0 : i.value
      return grafica(k, cambios)
    }
    if (t.dataset.p) return grafica(k, { ['puntos_' + t.dataset.p]: d['puntos_' + t.dataset.p] + Number(t.dataset.d) })
    if (t.classList.contains('subir')) return subirLogo()
  }
})
const audio = (id, cambios) => id === 'mic' ? hacer('mic', { cambios }) : id === 'm' ? hacer('master', { cambios }) : hacer('camara', { n: +id, cambios })
document.addEventListener('input', (e) => {
  const t = e.target, ca = t.closest('.canal'), g = t.closest('.graf')
  if (t.id === 'dur') { $('#dur-t').textContent = (t.value / 1000).toFixed(1) + ' s'; return luego('dur', () => hacer('ajustes', { cambios: { fundido: +t.value } })) }
  if (ca) {
    const id = ca.dataset.canal
    if (t.classList.contains('vol')) return luego('vol' + id, () => audio(id, { volumen: +t.value }), 40)
    if (t.classList.contains('ret')) return luego('ret' + id, () => audio(id, { retraso: Math.max(0, Math.min(800, +t.value || 0)) }), 500)
  }
  if (g && t.dataset.c) {
    const v = t.hasAttribute('data-num') ? Number(t.value) || 0 : t.value
    luego('g' + fmt + g.dataset.g + t.dataset.c, ((f) => () => hacer('grafica', { formato: f, tipo: g.dataset.g, cambios: { [t.dataset.c]: v } }))(fmt), 250)
  }
})
document.addEventListener('keydown', (e) => {
  if ($('#dialogo').open || !$('#patron').hidden) return
  const el = document.activeElement
  if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return
  if (el && el.matches('input:not([type=range]):not([type=color]),textarea,select')) { if (e.key === 'Escape' || (e.key === 'Enter' && el.tagName === 'INPUT')) el.blur(); return }
  if (/^[1-4]$/.test(e.key)) { e.preventDefault(); aPrevio(+e.key) }
  else if (e.key === ' ') { e.preventDefault(); el?.blur(); hacer('cortar') }
  else if (e.key === 'Enter') { e.preventDefault(); el?.blur(); hacer('fundir') }
})
/* encuadre vertical: arrastrar mueve, la rueda acerca */
{
  const c = $('#vertical'); let ini = null
  const cam = (e) => { const r = c.getBoundingClientRect(), fx = (e.clientX - r.left) / r.width * 720, fy = (e.clientY - r.top) / r.height * 1280
    return [...E.programa.cams].map((n, i) => ({ n, i })).reverse().map(x => x.n).find(() => true) && camEn(fx, fy) }
  const camEn = (x, y) => {
    const t = E.programa.tipo, p = E.programa.cams
    if (t === 'completa') return p[0]
    if (t === 'recuadro') return x > 403 && y > 134 && y < 442 ? p[1] : p[0]
    if (t === 'dos') return y < 640 ? p[0] : p[1]
    if (t === 'marcos') return y < 581 ? p[0] : p[1]
    if (t === 'chat') return y < 455 && p[0]
    if (t === 'cuatro') return p[(x > 360) + 2 * (y > 640)]
  }
  c.title = 'Arrastra para mover el encuadre. Rueda para acercar.'
  c.addEventListener('pointerdown', e => { const n = cam(e); if (n) { ini = { n, x: e.clientX, y: e.clientY, v: { ...E.camaras[n - 1].cfg.vertical }, w: c.clientWidth, h: c.clientHeight }; c.setPointerCapture(e.pointerId) } })
  c.addEventListener('pointermove', e => {
    if (!ini) return
    const v = { x: Math.max(0, Math.min(1, ini.v.x - (e.clientX - ini.x) / ini.w * .5 / ini.v.zoom)), y: Math.max(0, Math.min(1, ini.v.y - (e.clientY - ini.y) / ini.h / ini.v.zoom)), zoom: ini.v.zoom }
    luego('enc', () => ini !== undefined && hacer('camara', { n: (ini || { n: 1 }).n, cambios: { vertical: v } }), 30)
    ini.u = v
  })
  c.addEventListener('pointerup', () => { if (ini?.u) { clearTimeout(espera.enc); hacer('camara', { n: ini.n, cambios: { vertical: ini.u } }) } ini = null })
  c.addEventListener('wheel', e => { e.preventDefault(); const n = cam(e); if (!n) return
    const v = E.camaras[n - 1].cfg.vertical; v.zoom = Math.max(1, Math.min(4, v.zoom * (e.deltaY < 0 ? 1.05 : .95))); luego('zoom', () => hacer('camara', { n, cambios: { vertical: v } }), 60) }, { passive: false })
}

async function sincronizar(b) {
  b.disabled = true; const t = b.textContent; b.textContent = 'Escuchando…'
  try {
    const r = await api('sincronizar')
    dialogo(r.seguro ? 'Cámaras igualadas' : 'No se cambió nada', `<p>${r.seguro ? 'Se aplicaron estos retrasos:' : 'La comparación de sonido no es confiable. Haz una palmada fuerte cerca de todas las cámaras, espera 10 segundos e intenta de nuevo.'}</p>
      ${r.seguro ? `<ol style="list-style:none;padding:0">${Object.entries(r.retrasos).map(([n, ms]) => `<li>Cámara ${n}: <b>${ms} ms</b></li>`).join('')}</ol>` : ''}<p class="nota">${r.detalle.map(h).join('<br>')}</p>`, true)
  } catch { } finally { b.disabled = false; b.textContent = t }
}
function subirLogo() {
  const i = document.createElement('input'); i.type = 'file'; i.accept = 'image/png'; const f = fmt
  i.onchange = async () => {
    if (!i.files[0]) return
    const r = await fetch('/api/logo?formato=' + f, { method: 'POST', headers: { 'X-Poderoso': '1' }, body: i.files[0] })
    const j = await r.json(); avisar(r.ok ? 'Logo guardado' : j.error, r.ok ? 'info' : 'alerta')
  }
  i.click()
}

/* ---------- diálogos ---------- */
function dialogo(titulo, html, angosta) {
  $('#d-titulo').textContent = titulo; $('#d-cuerpo').innerHTML = html
  $('.caja').classList.toggle('angosta', !!angosta)
  if (!$('#dialogo').open) $('#dialogo').showModal()
  $('.caja').scrollTop = 0
  return $('#d-cuerpo')
}
async function copiar(texto) {
  try { await navigator.clipboard.writeText(texto) } catch {
    const t = document.createElement('textarea'); t.value = texto; ($('#dialogo').open ? $('#dialogo') : document.body).append(t); t.select(); document.execCommand('copy'); t.remove()
  }
  avisar('Copiado')
}
const PANELES = {
  iphones() {
    const c = dialogo('Conectar iPhones', `<p>El iPhone y este equipo deben estar en la misma red Wi-Fi. Cada iPhone usa su propia cámara.</p>
      <div class="qrs">${E.camaras.map(k => `<div><img src="/qr/${k.n}.svg?${Date.now()}" alt="QR de la cámara ${k.n} para Larix"><b>Cámara ${k.n}</b><code>${h(k.url)}</code></div>`).join('')}</div>
      <h3>Larix Broadcaster</h3><p>Escanea el QR con la cámara del iPhone, ábrelo en Larix y acepta importar. Después toca el botón rojo.</p>
      <h3>Moblin</h3><p>Crea un stream y escribe la dirección de arriba en URL, con <code>?latency=${E.ajustes.latencia_srt}</code> al final.</p>
      <h3>Mavis Camera</h3><p>En Editar SRT pon Modo SRT: Caller, la dirección IP, el puerto de la cámara (${E.camaras.map(k => k.puerto).join(', ')}) y <b>Latencia ms: ${E.ajustes.latencia_srt}</b>. Deja vacías la frase de contraseña y el ID. Si dejas 1000 ms, esa cámara llegará un segundo tarde.</p>
      <div class="form dos">${E.camaras.map(k => `<label>Nombre de la cámara ${k.n}<input type="text" maxlength="40" data-nom="${k.n}" value="${h(k.cfg.nombre)}"></label>`).join('')}</div>`)
    $$('[data-nom]', c).forEach(i => i.onchange = () => hacer('camara', { n: +i.dataset.nom, cambios: { nombre: i.value.trim() || 'Cámara ' + i.dataset.nom } }))
  },
  demo() { hacer('demo', { activo: !E.demo }) },
  destino(d) {
    const c = dialogo(d ? 'Editar destino' : 'Agregar destino', `<div class="form">
      <label>Servicio<select id="q-s"><option value="">Otro</option><option value="rtmps://a.rtmps.youtube.com:443/live2">YouTube</option><option value="rtmps://live-upload.instagram.com:443/rtmp">Instagram</option></select></label>
      <label>Nombre<input type="text" id="q-n" maxlength="60" value="${h(d?.nombre || '')}"></label>
      <label>Dirección del servidor<input type="url" id="q-u" placeholder="rtmps://" value="${h(d?.url || '')}"></label>
      <label>Clave de transmisión<input type="password" id="q-c" autocomplete="off" placeholder="${d?.clave ? 'Guardada ' + d.clave + '. Escribe otra para cambiarla' : ''}"></label>
      <label>Formato<select id="q-f"><option value="h">Horizontal 1920×1080</option><option value="v">Vertical 720×1280</option></select></label>
      <p class="nota">La clave se guarda solo en este equipo, en un archivo privado, y nunca se muestra completa.</p></div>
      <div class="botones"><button class="accion" id="q-ok">Guardar</button>${d ? '<button class="sec" id="q-x">Borrar destino</button>' : ''}</div>`, true)
    $('#q-f').value = d?.formato || 'h'
    $('#q-s').onchange = e => { if (e.target.value) { $('#q-u').value = e.target.value; $('#q-n').value ||= e.target.selectedOptions[0].text; if (e.target.selectedIndex === 2) $('#q-f').value = 'v' } }
    $('#q-ok').onclick = () => api('destino_guardar', { id: d?.id, nombre: $('#q-n').value, url: $('#q-u').value, clave: $('#q-c').value, formato: $('#q-f').value }).then(() => $('#dialogo').close(), () => {})
    if (d) $('#q-x').onclick = () => api('destino_borrar', { id: d.id }).then(() => $('#dialogo').close(), () => {})
  },
  async microfono() {
    window.webkit?.messageHandlers?.nativo?.postMessage('microfono')
    const c = dialogo('Micrófono o interfaz', '<p>Buscando dispositivos…</p>', true)
    const r = await api('dispositivos').catch(() => ({ dispositivos: [] }))
    c.innerHTML = `<div class="form"><label>Dispositivo<select id="q-m"><option value="">Ninguno</option><option value="predeterminado">El predeterminado del sistema</option>${r.dispositivos.map(d => `<option value="${h(d.id)}">${h(d.nombre)}</option>`).join('')}</select></label>
      ${E.mic.error ? `<p class="nota">${h(E.mic.error)}</p>` : ''}<p class="nota">El sistema te pedirá permiso para usar el micrófono la primera vez.</p></div>`
    $('#q-m').value = E.mic.dispositivo
    $('#q-m').onchange = e => hacer('mic', { cambios: { dispositivo: e.target.value } })
  },
  ajustes() {
    const a = E.ajustes
    const c = dialogo('Ajustes', `<div class="form dos">
      <label>Calidad horizontal (kb/s)<input type="number" data-a="kbps.h" value="${a.kbps.h}" step="500"></label>
      <label>Calidad vertical (kb/s)<input type="number" data-a="kbps.v" value="${a.kbps.v}" step="500"></label>
      <label>Latencia SRT (ms)<input type="number" data-a="latencia_srt" value="${a.latencia_srt}" step="20" min="80" max="2000"></label>
      <label>Dirección IP de este equipo<input type="text" data-a="ip" value="${h(a.ip)}" placeholder="Automática"></label></div>
      <div class="form"><label class="chk"><input type="checkbox" data-a="vertical_activa" ${a.vertical_activa ? 'checked' : ''}>Producir la salida vertical (usa más procesador)</label>
      <label class="chk"><input type="checkbox" data-a="rescate" ${a.rescate ? 'checked' : ''}>Rescate: si se cae la cámara al aire, pasar a otra con señal</label>
      <label class="chk"><input type="checkbox" data-a="grabar.h" ${a.grabar.h ? 'checked' : ''}>Grabar la salida horizontal</label>
      <label class="chk"><input type="checkbox" data-a="grabar.v" ${a.grabar.v ? 'checked' : ''}>Grabar la salida vertical</label></div>
      <h3>Pantalla de pausa</h3><div class="form"><label>Texto<textarea data-a="pausa.texto" maxlength="200">${h(a.pausa.texto)}</textarea></label>
      <div class="lin"><label class="col"><input type="color" data-a="pausa.fondo" value="${h(a.pausa.fondo)}">Fondo</label><label class="col"><input type="color" data-a="pausa.color" value="${h(a.pausa.color)}">Texto</label></div></div>
      <div class="botones"><button class="sec" id="q-g">Abrir grabaciones</button><button class="sec" id="q-d">Diagnóstico</button></div>
      <p class="nota">La calidad cambia al iniciar la próxima transmisión o grabación. Versión ${h(E.version)}.</p>`)
    $$('[data-a]', c).forEach(i => i.onchange = () => {
      const v = i.type === 'checkbox' ? i.checked : i.type === 'number' ? +i.value : i.value, [x, y] = i.dataset.a.split('.')
      hacer('ajustes', { cambios: { [x]: y ? { [y]: v } : v } })
    })
    $('#q-g').onclick = () => hacer('carpeta'); $('#q-d').onclick = PANELES.diagnostico
  },
  async diagnostico() {
    const c = dialogo('Diagnóstico', '<p>Midiendo decodificación y codificación. Tarda cerca de un minuto; no lo uses mientras estás al aire.</p>')
    try {
      const r = await api('diagnostico')
      c.innerHTML = `<pre>${h(r.texto)}</pre><div class="botones"><button class="accion" id="q-cp">Copiar texto</button></div>`
      $('#q-cp').onclick = () => copiar(r.texto)
    } catch (e) { c.innerHTML = `<p>${h(e.message)}</p>` }
  },
  latencia: () => panelLatencia(),
  async salud() {
    const c = dialogo('Salud del equipo', '<div class="rev"></div><p class="nota" id="sa-n"></p><div class="form"><label class="chk"><input type="checkbox" id="sa-f">Modo fresco: monitores más despacio. Lo que sale sigue igual</label><label class="chk"><input type="checkbox" id="sa-v">Producir la salida vertical</label></div>', true)
    $('#sa-f').onchange = e => hacer('ajustes', { cambios: { fresco: e.target.checked } })
    $('#sa-v').onchange = e => hacer('ajustes', { cambios: { vertical_activa: e.target.checked } })
    let firma = ''
    while ($('#dialogo').open && $('#sa-f')) {
      const r = await api('salud', {}, true).catch(() => null), s = E.sistema
      if (!$('#sa-f')) break
      $('#sa-f').checked = E.ajustes.fresco; $('#sa-v').checked = E.ajustes.vertical_activa
      $('#sa-n').textContent = `${s.fps.h} cuadros por segundo, ${s.perdidos} perdidos. Procesador ${s.cpu ?? 0} %${s.velocidad != null ? `, a ${s.velocidad} % de su velocidad` : ''}.`
      if (r && JSON.stringify(r) !== firma) {
        firma = JSON.stringify(r)
        $('.rev', c).innerHTML = r.map((x, i) => `<div class="n${x.nivel}"><i></i><b>${h(x.titulo)}</b><span>${h(x.texto)}${x.boton ? ` <button class="mini" data-i="${i}">${h(x.boton)}</button>` : ''}</span></div>`).join('')
        $$('.rev button', c).forEach(b => b.onclick = () => hacer('ajustes', { cambios: r[b.dataset.i].cambios }))
      }
      await new Promise(s => setTimeout(s, 1000))
    }
  },
  async revisar() {
    const c = dialogo('Revisión antes de salir', '<div class="rev"></div>', true)
    while ($('#dialogo').open && $('.rev', c)) {
      const r = await api('revisar', {}, true).catch(() => [])
      if (!$('.rev', c)) return
      $('.rev', c).innerHTML = r.map(([n, t, d]) => `<div class="n${n}"><i></i><b>${h(t)}</b><span>${h(d)}</span></div>`).join('')
      await new Promise(r => setTimeout(r, 1500))
    }
  },
}

/* ---------- asistente de latencia ---------- */
let resMedida = null, resClaude = null
const COL = { srt: '#e0603f', colchon: '#d9a531', mezcla: '#5f9fc4', retraso: '#8d7fc7' }
async function panelLatencia() {
  const c = dialogo('Latencia', '<p>Leyendo las cámaras…</p>')
  let a; try { a = await api('latencia_analizar') } catch { return }
  const tarj = a.camaras.map(k => {
    const m = resMedida?.[k.n]
    return `<div class="${k.nivel}"><b>${h(E.camaras[k.n - 1].cfg.nombre)}</b><div class="num">${m?.imagen ?? k.total}<small> ms ${m?.imagen ? 'medidos' : 'estimados'}</small></div>
      <div class="barra">${['srt', 'colchon', 'mezcla', 'retraso'].map(x => `<i style="width:${k[x] / Math.max(1, k.total) * 100}%;background:${COL[x]}" title="${x}: ${k[x]} ms"></i>`).join('')}</div>
      ${m ? `<div class="nota">Imagen: ${m.imagen ?? 'no la vio'}${m.imagen ? ' ms' : ''}. Sonido: ${m.sonido ?? 'no lo oyó'}${m.sonido ? ' ms' : ''}</div>` : ''}
      ${k.texto.map(t => `<div>${h(t)}</div>`).join('')}
      <details ${k.telefono ? 'open' : ''}><summary>Pasos en el iPhone</summary>${Object.entries(k.pasos).map(([n, p]) => `<b>${n}</b><ol>${p.map(t => `<li>${h(t)}</li>`).join('')}</ol>`).join('')}</details></div>`
  }).join('')
  c.innerHTML = (a.camaras.length ? `<div class="leyenda"><span><i style="background:${COL.srt}"></i>Red SRT</span><span><i style="background:${COL.colchon}"></i>Colchón</span><span><i style="background:${COL.mezcla}"></i>Mezcla</span><span><i style="background:${COL.retraso}"></i>Retraso manual</span></div><div class="lat">${tarj}</div>` : '<p>No hay cámaras conectadas. Conecta un iPhone y vuelve a abrir este panel.</p>')
    + (a.ajustes.length ? `<h3>Ajustes recomendados en esta app</h3>${a.ajustes.map(x => `<div>${h(x.texto)}</div>`).join('')}<div class="botones"><button class="accion" id="l-ap">Aplicar todo</button><span class="nota">Las cámaras que no están al aire se reconectan un momento.</span></div>` : a.camaras.length ? '<p>Esta app ya está bien ajustada para tu red.</p>' : '')
    + `<h3>Medir la latencia real</h3><p>Apunta los iPhones a esta pantalla y sube el volumen. Durante 12 segundos se verán cambios lentos de claro a oscuro, con pitidos.</p>
      <div class="botones"><button class="sec" id="l-me" ${a.camaras.length ? '' : 'disabled'}>Medir ahora</button></div>
      <h3>Pedir ayuda a Claude</h3>
      ${E.claude ? `<div class="form"><label>Cuéntale qué pasa<textarea id="l-q" maxlength="2000" placeholder="Por ejemplo: la cámara 2 llega tarde y se corta"></textarea></label>
      <label class="chk"><input type="checkbox" id="l-a" checked>Permitir que ajuste esta app</label>
      <label class="chk"><input type="checkbox" id="l-v">Enviarle una imagen de cada cámara</label></div>
      <div class="botones"><button class="sec" id="l-cl">Preguntar</button><button class="plano" id="l-bo">Quitar clave ${h(E.claude)}</button></div>
      ${resClaude ? `<div class="resp">${resClaude.cambios.length ? `<b>${resClaude.aplicado ? 'Cambió' : 'Propone'}:</b> ${resClaude.cambios.map(h).join('. ')}\n\n` : ''}${h(resClaude.texto)}</div>` : ''}`
      : `<p>Es opcional. Usa tu propia clave de la API de Claude, que se cobra aparte de tu plan. Se crea en platform.claude.com. Se envían las mediciones, y las imágenes solo si lo autorizas; nunca tus claves de transmisión.</p>
      <div class="form"><label>Clave de API<input type="password" id="l-k" autocomplete="off"></label></div><div class="botones"><button class="sec" id="l-gk">Guardar clave</button></div>`}`
  const on = (id, f) => { const b = $(id); if (b) b.onclick = f }
  on('#l-ap', async () => { for (const x of a.ajustes) await hacer(x.accion === 'colchon' ? 'colchon' : 'ajustes', x.accion === 'colchon' ? { valor: x.valor } : { cambios: { latencia_srt: x.valor } }); avisar('Ajustes aplicados'); setTimeout(panelLatencia, 2500) })
  on('#l-me', medir)
  on('#l-gk', () => $('#l-k').value.trim() && api('claude_clave', { clave: $('#l-k').value }).then(() => setTimeout(panelLatencia, 600), () => {}))
  on('#l-bo', () => hacer('claude_clave', { clave: '' }).then(() => setTimeout(panelLatencia, 600)))
  on('#l-cl', async (e) => {
    const b = e.target; b.disabled = true; b.textContent = 'Revisando…'
    try { resClaude = await api('claude', { pregunta: $('#l-q').value, aplicar: $('#l-a').checked, ver: $('#l-v').checked }); panelLatencia() } catch { b.disabled = false; b.textContent = 'Preguntar' }
  })
}
const cuadro = () => new Promise(r => requestAnimationFrame(r))
async function medir() {
  const p = $('#patron')
  let mejor = Infinity, dif = 0
  for (let i = 0; i < 12; i++) {
    const a = performance.now(), r = await (await fetch('/api/reloj')).json(), b = performance.now()
    if (b - a < mejor) { mejor = b - a; dif = r.ns / 1e6 - (a + b) / 2 }
  }
  const ac = new (window.AudioContext || window.webkitAudioContext)(); await ac.resume()
  $('#dialogo').close(); p.hidden = false
  let cancelar = false; p.onclick = () => { cancelar = true }
  const cambios = []
  const poner = async (on) => {
    p.style.background = on ? '#fff' : '#000'; p.style.color = on ? '#000' : '#fff'
    p.textContent = 'Apunta el iPhone a esta pantalla'
    await cuadro(); await cuadro()
    cambios.push([Math.round((performance.now() + dif) * 1e6), on])
    if (on) {
      const o = ac.createOscillator(), g = ac.createGain(); o.frequency.value = 1000; g.gain.value = .5
      o.connect(g).connect(ac.destination); o.start(); o.stop(ac.currentTime + .1)
    }
  }
  await poner(0); await new Promise(r => setTimeout(r, 1200))
  await api('latencia_empezar').catch(() => { cancelar = true })
  cambios.length = 0; let on = 0
  const t0 = performance.now()
  while (performance.now() - t0 < 12000 && !cancelar) { await poner(on); on = 1 - on; await new Promise(r => setTimeout(r, 480 + Math.random() * 520)) }
  if (!cancelar) { await poner(0); p.textContent = 'Calculando…'; await new Promise(r => setTimeout(r, 3300)) }
  p.hidden = true; ac.close()
  if (!cancelar) { try { resMedida = await api('latencia_medir', { cambios }); if (!Object.values(resMedida).some(x => x.imagen || x.sonido)) avisar('Ninguna cámara vio ni oyó el patrón. Acerca el iPhone a la pantalla.', 'alerta') } catch { } }
  panelLatencia()
}

/* menú nativo de la app de Mac */
window.menu = (x) => PANELES[x]?.()
$('#dialogo').addEventListener('click', e => { if (e.target === $('#dialogo')) $('#dialogo').close() })
addEventListener('load', conectar)
