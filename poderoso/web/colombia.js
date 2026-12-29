'use strict'
/* Edición "La poderosa Colombia": escenas, rótulos, tarjetas y ajustes de la Línea Orquídea. */
Object.assign(ESC, {
  marcos: ['Dos con marco', '<path d="M1 1h30v3H1z"/><rect x="1" y="6" width="14" height="9"/><rect x="17" y="6" width="14" height="9"/>'],
  chat: ['Con chat', '<rect x="1" y="1" width="20" height="11"/><rect x="1" y="14" width="20" height="3"/><rect x="23" y="6" width="8" height="11"/>'],
  comienza: ['Ya comienza', '<path d="M12 2l10 7-10 7z"/>'], arpa: ['Arpa', '<path d="M9 1c10 0 14 6 14 16H9zM12 5v9M15 5v9M18 7v7" stroke="currentColor"/>'],
  joropo: ['Joropo', '<circle cx="11" cy="6" r="4"/><circle cx="21" cy="6" r="4"/><path d="M10 9l1 8h1l1-8zM20 9l1 8h1l1-8z"/>'],
  volvemos: ['Ya volvemos', '<path d="M16 2a7 7 0 1 0 7 7h-3a4 4 0 1 1-4-4v3l5-4.500-5-4.500z"/>'], gracias: ['Gracias', '<path d="M16 17C6 10 6 2 11.500 2 14 2 16 5 16 5s2-3 4.500-3C26 2 26 10 16 17z"/>'],
})
const ORDEN = ['completa', 'marcos', 'chat', 'recuadro', 'dos', 'cuatro', 'comienza', 'arpa', 'joropo', 'volvemos', 'gracias', 'pausa']
const co = (o) => hacer('co', o), cx = (o) => hacer('co', { a: 'x', ...o })
const lin = t => (t || '').split('\n').map(x => x.trim()).filter(Boolean)
const mm = s => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
const DIB = [['0', 'Pajarito'], ['1', 'YouTube'], ['2', 'Página web'], ['3', 'Instagram'], ['4', 'Delegados']]
let hoja = 'rotulos', firmaCo = '', chatT = 0
const coImg = {}
const imagenCo = (u) => { if (!coImg[u]) { coImg[u] = new Image(); coImg[u].onload = () => pintarPrevio(); coImg[u].src = u } return coImg[u].complete && coImg[u].naturalWidth ? coImg[u] : null }

function previoCo(x, W, H, capa) {
  const t = E.previo.tipo, X = E.co
  if (!capa) {
    const f = imagenCo(t === 'arpa' || t === 'joropo' ? `/co/entrada-${t}.jpg` : '/co/fondo.jpg')
    if (f && t !== 'pausa') x.drawImage(f, 0, 0, W, H)
    return
  }
  if (!['marcos', 'chat', 'comienza', 'volvemos', 'gracias'].includes(t)) return
  const k = { marcos: ['be', 'bt', 'bq'], chat: ['be', 'bt'], comienza: ['c1', 'c2', 'c3', 'c4'], volvemos: ['v1', 'v2', 'v3', 'v4'], gracias: ['g1', 'g2', 'g3'] }[t]
  const m = imagenCo(`/co/marco/${t}.png?${encodeURIComponent(k.map(c => X[c]).join('|'))}`)
  if (m) x.drawImage(m, 0, 0, W, H)
}

function armarCo() {
  document.body.classList.add('colombia'); document.title = 'La poderosa Colombia'
  $('h1').innerHTML = '<img src="/co/redondo-0.png" alt="">La poderosa Colombia'
  $('#escenas').innerHTML = ORDEN.map(k => `<button class="tecla esc" data-esc="${k}"><svg viewBox="0 0 32 18">${ESC[k][1]}</svg>${ESC[k][0]}</button>`).join('')
  $('#teclas').innerHTML = [1, 2, 3, 4].map(n => `<button class="tecla" data-cam="${n}">${n}<small></small></button>`).join('')
  $('.pasos').insertAdjacentHTML('beforeend', '<button data-telon="hojas" class="tecla ancha">Hojas<small>H</small></button><button data-telon="colibri" class="tecla ancha">Colibrí<small>C</small></button>')
  $('#graficas').innerHTML = `<div class="pestanas" role="tablist"><button data-hoja="rotulos">Rótulos</button><button data-hoja="tarjetas">Tarjetas</button><button data-hoja="estilo">Estilo y textos</button></div>
    <div id="co-lista"></div><div class="co-pie"><button class="tecla" data-co='{"a":"quitar"}' id="co-quitar">Quitar</button><button class="tecla" data-co='{"a":"limpia"}'>Limpiar todo</button></div>`
}

const op = (k, L) => `<div class="ops">${L.map(([v, t]) => `<button class="mini ${E.co[k] === v ? 'si' : ''}" data-co='${JSON.stringify({ a: 'x', [k]: v })}'>${t}</button>`).join('')}</div>`
const si = (k, t) => `<button class="mini ${E.co[k] !== '0' ? 'si' : ''}" data-co='${JSON.stringify({ a: 'x', [k]: E.co[k] === '0' ? '1' : '0' })}'>${t}</button>`
const fila = (r, a, b) => `<div class="co-fila"><button class="tecla ${E.co.rot === r ? 'roja' : ''}" data-rot="${r}">${h(a)}<small>${h(b)}</small></button><button class="mini" data-ed="${r}">Editar</button></div>`
const caja = (t, on, ver, cuerpo, ed) => `<div class="graf"><div class="cab"><b>${t}</b>${ed ? `<button class="mini" data-ed="${ed}">Escribir</button>` : ''}${ver}</div>${cuerpo || ''}</div>`
const boton = (on, o, t = ['Mostrar', 'Quitar']) => `<button class="tecla ${on ? 'roja' : ''}" data-co='${JSON.stringify(o).replace(/'/g, '&#39;')}'>${on ? t[1] : t[0]}</button>`

const HOJAS = {
  rotulos() {
    const X = E.co, P = [1, 2, 3, 4, 5, 6, 7, 8].filter(i => X[`p${i}n`]), L = [1, 2, 3, 4, 5, 6].filter(i => X[`l${i}g`])
    return `<div class="graf"><div class="cab"><b>Personas</b>${P.length < 8 ? '<button class="mini" data-ed="p+">Agregar</button>' : ''}</div>${P.map(i => fila('p' + i, X[`p${i}n`], X[`p${i}c`])).join('')}</div>
      <div class="graf"><div class="cab"><b>Llamados</b>${L.length < 6 ? '<button class="mini" data-ed="l+">Agregar</button>' : ''}</div>${L.map(i => fila('l' + i, X[`l${i}g`], X[`l${i}p`])).join('')}</div>
      <div class="graf"><div class="cab"><b>Programa</b></div>${fila('b', X.bt, X.be)}</div>
      <div class="graf"><div class="cab"><b>Comentario del público</b><button class="mini" data-ed="chat">Elegir del chat</button></div>${fila('c', X.cm, X.cn)}</div>`
  },
  tarjetas() {
    const X = E.co, T = lin(X.temas), O = lin(X.ops).slice(0, 4), P = X.pct.split(','), N = lin(X.nombres), te = X.te
    return caja('Hoy hablamos de', 0, boton(X.von === '1', { a: 'x', von: X.von === '1' ? '0' : '1' }), T.slice(0, 6).map((t, i) => `<button class="mini tema ${+X.tema === i ? 'si' : ''}" data-co='{"a":"x","tema":"${i}"}'>${i + 1}. ${h(t)}</button>`).join(''), 'temas')
      + caja('Sondeo', 0, '', O.length ? `<p class="nota">${h(X.preg)}</p>${O.map((o, i) => `<label class="lin"><span class="co-op">${h(o)}</span><input type="number" min="0" max="100" class="pct" value="${h(P[i] || '')}" aria-label="Porcentaje de ${h(o)}"> %</label>`).join('')}
        <div class="lin"><button class="tecla ${X.son === '1' ? 'roja' : ''}" data-son="1">Pedir votos</button><button class="tecla ${X.son === '2' ? 'roja' : ''}" data-son="2">Resultado</button><button class="mini" data-co='{"a":"x","son":"0"}'>Quitar</button></div>` : '', 'sondeo')
      + caja('Código QR', 0, boton(X.qr === '1', { a: 'x', qr: X.qr === '1' ? '0' : '1' }), X.qrl ? `<p class="nota">${h(X.qrt)} ${h(X.qrl)}</p>` : '', 'qr')
      + caja('Cintillo', 0, boton(X.ntv === '1', { a: 'x', ntv: X.ntv === '1' ? '0' : '1' }), op('ntm', [['1', 'Una por una'], ['2', 'Corrido']]), 'cintillo')
      + caja('Cuenta regresiva', 0, `<b id="co-cuenta"></b>`, `<div class="ops">${[1, 3, 5, 10, 15].map(m => `<button class="mini" data-co='{"a":"cuenta","s":${m * 60}}'>${m} min</button>`).join('')}<button class="mini" data-co='{"a":"cuenta","s":0}'>Quitar</button></div>
        <div class="lin"><input type="time" id="co-hora" value="19:00"><button class="mini" data-hasta>Contar hasta esa hora</button></div><p class="nota">Sale en Ya comienza y Ya volvemos.</p>`)
      + caja('Reloj de debate', 0, `<b id="co-turno"></b>`, `<div class="ops">${N.map(n => `<button class="mini ${X.tn === n ? 'si' : ''}" data-turno="${h(n)}">${h(n)}</button>`).join('')}</div>
        <div class="ops">${[60, 90, 120, 180].map(s => `<button class="mini" data-ini="${s}">${mm(s)}</button>`).join('')}</div>
        ${te !== '0' ? `<div class="ops"><button class="mini" data-co='{"a":"turno","op":"${te === '1' ? 'pausa' : 'sigue'}"}'>${te === '1' ? 'Pausa' : 'Seguir'}</button><button class="mini" data-co='{"a":"turno","op":"mas"}'>+30 s</button>
        <button class="mini ${X.tp !== '0' ? 'si' : ''}" data-co='{"a":"turno","op":"ver","v":"${X.tp !== '0' ? 0 : 1}"}'>Se ve al aire</button><button class="mini" data-co='{"a":"turno","op":"fin"}'>Terminar</button></div>` : ''}`, 'nombres')
  },
  estilo() {
    const X = E.co
    return caja('En pantalla', 0, '', `<div class="ops">${si('viv', 'EN VIVO')}${si('mos', 'Mosca')}${si('hora', 'Hora')}${si('chat', 'Chat en la esquina')}${si('mov', 'Fondo en movimiento')}</div>`)
      + caja('Rótulos', 0, '', op('est', [['verde', 'Verde'], ['crema', 'Crema'], ['dorado', 'Dorado'], ['terracota', 'Terracota']]) + op('tam', [['1', 'Pequeño'], ['2', 'Normal'], ['3', 'Grande']])
        + `<div class="ops">${si('flo', 'Flor')}${si('sal', 'Quitar al cambiar de escena')}<button class="mini ${+X.seg ? 'si' : ''}" data-co='{"a":"x","seg":"${+X.seg ? 0 : 8}"}'>Quitar a los 8 s</button></div>`)
      + caja('Mosca', 0, '', op('mof', [['1', 'A color'], ['2', 'Blanca']]) + op('mot', [['1', 'Pequeña'], ['2', 'Normal'], ['3', 'Grande']]))
      + caja('Chat de YouTube', 0, '', `<p class="nota">${X.ej === '1' ? 'Hay mensajes de ejemplo. Quítalos antes del directo.' : X.vid ? 'Video ' + h(X.vid) : 'Pon el enlace del directo y la clave.'}</p><div class="ops"><button class="mini" data-ed="yt">Enlace y clave</button>${si('ej', 'Ver ejemplo')}</div>`)
      + caja('Textos de las pantallas', 0, '', `<div class="ops">${[['b', 'Barra del programa'], ['comienza', 'Ya comienza'], ['volvemos', 'Ya volvemos'], ['gracias', 'Gracias'], ['ciu', 'Ciudad']].map(([k, t]) => `<button class="mini" data-ed="${k}">${t}</button>`).join('')}</div>`)
  },
}
function refrescarCo() {
  const X = E.co
  for (const b of $$('#teclas button')) $('small', b).textContent = E.camaras[b.dataset.cam - 1].cfg.nombre.replace(/^Cámara \d$/, '')
  for (const b of $$('[data-hoja]')) cls(b, { si: b.dataset.hoja === hoja })
  const f = hoja + JSON.stringify({ ...X, ahora: 0 }), foco = document.activeElement
  if (f !== firmaCo && !(foco?.closest('#co-lista') && foco.tagName === 'INPUT')) { firmaCo = f; $('#co-lista').innerHTML = HOJAS[hoja]() }
  $('#co-quitar').disabled = !X.rot && X.von === '0' && X.son === '0' && X.qr === '0'
  const c = $('#co-cuenta'), t = $('#co-turno')
  if (c) c.textContent = +X.cuenta > X.ahora ? mm(Math.ceil((X.cuenta - X.ahora) / 1000)) : ''
  if (t) t.textContent = X.te === '0' ? '' : mm(Math.max(0, Math.ceil((X.te === '2' ? +X.tq : X.tf - X.ahora) / 1000)))
}

/* ---------- ventanas para escribir ---------- */
function ventana(titulo, campos, guardar, borrar) {
  const c = dialogo(titulo, `<div class="form">${campos.map(([k, l, v, m, t]) => `<label>${l}${Array.isArray(t) ? `<select data-k="${k}">${t.map(([a, b]) => `<option value="${a}" ${a === v ? 'selected' : ''}>${b}</option>`).join('')}</select>`
    : t ? `<textarea data-k="${k}" maxlength="${m}" rows="${t}">${h(v)}</textarea>` : `<input type="text" data-k="${k}" maxlength="${m}" value="${h(v)}">`}</label>`).join('')}</div>
    <div class="botones"><button class="accion" id="v-ok">Guardar</button>${borrar ? '<button class="sec" id="v-no">Borrar</button>' : ''}</div>`, true)
  const listo = p => p.then(() => { $('#dialogo').close(); avisar('Guardado') }, () => {})
  $('#v-ok').onclick = () => listo((guardar || (v => api('co', { a: 'x', ...v })))(Object.fromEntries($$('[data-k]', c).map(i => [i.dataset.k, i.value.trim()]))))
  if (borrar) $('#v-no').onclick = () => listo(borrar())
  $('[data-k]', c)?.focus()
}
function editar(r) {
  const X = E.co, c = (k, l, m, t) => [k, l, X[k], m, t]
  if (r === 'p+' || r === 'l+') r = r[0] + [1, 2, 3, 4, 5, 6, 7, 8].find(i => !X[r[0] + i + (r[0] === 'p' ? 'n' : 'g')])
  if (/^p\d/.test(r)) return ventana('Persona', [c(r + 'n', 'Nombre', 50), c(r + 'c', 'Cargo o cuenta', 60)], null, X[r + 'n'] && (async () => { if (E.co.rot === r) await api('co', { a: 'rot', v: '' }); return api('co', { a: 'x', [r + 'n']: '', [r + 'c']: '' }) }))
  if (/^l\d/.test(r)) return ventana('Llamado', [c(r + 'p', 'Renglón pequeño', 40), c(r + 'g', 'Texto grande', 50), c(r + 'i', 'Dibujo', 0, DIB)], null, X[r + 'g'] && (async () => { if (E.co.rot === r) await api('co', { a: 'rot', v: '' }); return api('co', { a: 'x', [r + 'p']: '', [r + 'g']: '' }) }))
  const V = {
    b: ['Barra del programa', [c('be', 'Renglón pequeño', 40), c('bt', 'Título', 60), c('bq', 'Cuenta de Instagram', 24)]],
    c: ['Comentario del público', [c('cn', 'Nombre', 40), c('cm', 'Mensaje, hasta 2 renglones', 130, 3)]],
    temas: ['Hoy hablamos de', [c('temas', 'Un tema por renglón, hasta 6', 400, 6)]],
    sondeo: ['Sondeo', [c('preg', 'Pregunta', 90), c('ops', 'Una respuesta por renglón, hasta 4', 200, 4)]],
    qr: ['Código QR', [c('qrl', 'Enlace', 300), c('qrt', 'Texto', 28)]],
    cintillo: ['Cintillo', [c('ntl', 'Etiqueta', 18), c('nt', 'Una frase por renglón, hasta 8', 1100, 7)]],
    nombres: ['Reloj de debate', [c('nombres', 'Un nombre por renglón, hasta 6', 240, 6)]],
    ciu: ['Ciudad que sale con la hora', [c('ciu', 'Ciudad', 24)]],
    comienza: ['Ya comienza', [c('c1', 'Título, renglón 1', 60), c('c2', 'Título, renglón 2', 60), c('c3', 'Hora o frase', 60), c('c4', 'Renglón final', 60)]],
    volvemos: ['Ya volvemos', [c('v1', 'Título, renglón 1', 60), c('v2', 'Título, renglón 2', 60), c('v3', 'Hora o frase', 60), c('v4', 'Renglón final', 60)]],
    gracias: ['Gracias', [c('g1', 'Título, renglón 1', 60), c('g2', 'Título, renglón 2', 60), c('g3', 'Renglón final', 60)]],
  }[r]
  if (V) return ventana(...V)
  if (r === 'yt') {
    const d = dialogo('Chat de YouTube', `<div class="form"><label>Enlace del directo<input type="text" id="y-v" maxlength="300" placeholder="https://www.youtube.com/watch?v=" value="${h(X.vid)}"></label>
      <label>Clave de YouTube Data API v3<input type="password" id="y-k" autocomplete="off" placeholder="${X.clave_yt ? 'Guardada. Escribe otra para cambiarla' : ''}"></label></div>
      <p class="nota">La clave es gratis y se crea en Google Cloud, activando YouTube Data API v3. Se guarda solo en este equipo. El chat se consulta únicamente mientras está en pantalla, porque cada consulta gasta cupo diario.</p>
      <div class="botones"><button class="accion" id="y-ok">Guardar</button>${X.clave_yt ? '<button class="sec" id="y-no">Quitar clave</button>' : ''}</div>`, true)
    $('#y-ok', d).onclick = async () => { try { await api('co', { a: 'x', vid: $('#y-v').value.trim(), ej: '0' }); if ($('#y-k').value.trim()) await api('co', { a: 'clave', k: $('#y-k').value.trim() }); $('#dialogo').close(); avisar('Guardado') } catch { } }
    if (X.clave_yt) $('#y-no', d).onclick = () => co({ a: 'clave', k: '' }).then(() => $('#dialogo').close())
    return
  }
  if (r === 'chat') return elegirChat()
}
async function elegirChat() {
  clearTimeout(chatT)
  dialogo('Toca un comentario', '<p id="ch-e">Leyendo el chat…</p><div id="ch-l"></div>', true)
  const leer = async () => {
    if (!$('#ch-l') || !$('#dialogo').open) return
    const r = await api('co', { a: 'chat' }, true).catch(() => null)
    if (r && $('#ch-l')) {
      $('#ch-e').textContent = r.error || (r.mensajes.length ? '' : 'Todavía no hay comentarios.')
      const f = r.mensajes.map(m => m.id).join()
      if ($('#ch-l').dataset.f !== f) {
        $('#ch-l').dataset.f = f
        $('#ch-l').innerHTML = [...r.mensajes].reverse().map((m, i) => `<button class="co-msg" data-i="${i}"><b>${h(m.n)}</b>${h(m.m)}</button>`).join('')
        $$('.co-msg').forEach(b => b.onclick = () => { const m = [...r.mensajes].reverse()[b.dataset.i]; co({ a: 'com', n: m.n, m: m.m }).then(() => $('#dialogo').close()) })
      }
    }
    chatT = setTimeout(leer, 2500)
  }
  leer()
}

/* ---------- eventos ---------- */
document.addEventListener('click', (e) => {
  const t = e.target.closest('button'); if (!t || !E?.co) return
  const X = E.co
  if (t.dataset.telon) return hacer('cortinilla', { nombre: t.dataset.telon })
  if (t.dataset.hoja) { hoja = t.dataset.hoja; firmaCo = ''; $('#co-lista').scrollTop = 0; return refrescarCo() }
  if (t.dataset.ed) return editar(t.dataset.ed)
  if (t.dataset.rot) {
    if (['comienza', 'arpa', 'joropo', 'volvemos', 'gracias', 'pausa'].includes(E.programa.tipo) && X.rot !== t.dataset.rot) return avisar('Los rótulos salen en las escenas de cámara')
    return co({ a: 'rot', v: X.rot === t.dataset.rot ? '' : t.dataset.rot })
  }
  if (t.dataset.son) {
    if (t.dataset.son === '1') return cx({ son: '1' })
    const P = $$('.pct').map(i => Math.round(+i.value || 0)), s = P.reduce((a, b) => a + b, 0)
    if (s < 98 || s > 102 || P.some(v => v < 0)) return avisar('Los porcentajes deben sumar 100', 'alerta')
    return cx({ son: '2', pct: P.join(',') })
  }
  if ('hasta' in t.dataset) return co({ a: 'cuenta', h: $('#co-hora').value })
  if ('turno' in t.dataset) return co({ a: 'turno', op: 'ini', n: t.dataset.turno, s: Math.round(X.tt / 1000) })
  if (t.dataset.ini) return co({ a: 'turno', op: 'ini', s: +t.dataset.ini })
  if (t.dataset.co) {
    const o = JSON.parse(t.dataset.co)
    const falta = (o.von === '1' && !lin(X.temas).length && 'temas') || (o.qr === '1' && !X.qrl && 'qr') || (o.ntv === '1' && !lin(X.nt).length && 'cintillo')
    return falta ? editar(falta) : co(o)
  }
})
document.addEventListener('keydown', (e) => {
  if (!E?.co || $('#dialogo').open || !$('#patron').hidden || e.metaKey || e.ctrlKey || e.altKey || e.repeat || /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) return
  const n = { h: 'hojas', c: 'colibri' }[e.key.toLowerCase()]
  if (n) { e.preventDefault(); hacer('cortinilla', { nombre: n }) }
})
