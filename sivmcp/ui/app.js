/* =====================================================================
   SIVMCP · lógica de interfaz (puente con Python vía pywebview)
   ===================================================================== */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const fmt = (n, d = 0) => Number(n).toLocaleString('es-PE', {minimumFractionDigits: d, maximumFractionDigits: d});
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const base = p => String(p || '').split(/[\\/]/).pop();

const ETAPAS = ['Maestro', 'Certificados', 'Validación', 'Paso final', 'Entregables'];
const S = {maestro: null, csv: [], zips: [], salida: null, modo: 'A', busy: false, salidas: {}};
let API = null;

/* ---------------- utilidades de UI ---------------- */
function toast(msg, err = false){
  const t = $('#toast'); t.textContent = msg; t.className = 'toast show' + (err ? ' err' : '');
  clearTimeout(toast._t); toast._t = setTimeout(() => t.className = 'toast', 4200);
}
function hora(){ return new Date().toLocaleTimeString('es-PE', {hour12: false, timeZone: 'America/Lima'}); }
function log(msg, tipo){
  const L = $('#log'); const cur = L.querySelector('.cursor'); if (cur) cur.classList.remove('cursor');
  String(msg).split('\n').forEach(line => {
    const k = tipo || (/^\s*✔/.test(line) ? 'ok' : /^\s*(⚠|!)/.test(line) ? 'warn' : /^\s*✕|error/i.test(line) ? 'err' : /^\s*(◆|📦)/.test(line) ? 'hl' : '');
    const d = document.createElement('div'); if (k) d.className = k;
    d.innerHTML = `<time>${hora()}</time>${esc(line)}`; L.appendChild(d);
  });
  L.lastChild && L.lastChild.classList.add('cursor');
  L.scrollTop = L.scrollHeight;
}
function setFile(sel, ruta, txt){
  const el = $(sel); el.classList.toggle('ok', !!ruta);
  el.innerHTML = `<span title="${esc(ruta || '')}">${esc(txt || (ruta ? base(ruta) : 'Ningún archivo seleccionado'))}</span>`;
}
function setCsv(lista, origen){
  S.csv = lista || [];
  $('#n-csv').textContent = fmt(S.csv.length);
  const show = S.csv.slice(0, 10).map(p => `<span>${esc(base(p).replace(/\.csv$/i, ''))}</span>`).join('');
  $('#cert-chips').innerHTML = show + (S.csv.length > 10 ? `<span class="more">+${fmt(S.csv.length - 10)} más</span>` : '');
  $('#st-csv').classList.toggle('done', S.csv.length > 0);
  if (origen && S.csv.length) log(`▸ ${fmt(S.csv.length)} certificados cargados (${origen})`);
  refresh();
}
function refresh(){
  $('#st-maestro').classList.toggle('done', !!S.maestro);
  $('#st-salida').classList.toggle('done', !!S.salida);
  const listo = S.maestro && S.csv.length && S.salida && !S.busy;
  $('#run').disabled = !listo;
  $('#run-hint').textContent = S.busy ? 'Procesando…' : !S.maestro ? 'Selecciona la base maestra' : !S.csv.length ? 'Carga los certificados de laboratorio' :
    !S.salida ? 'Define la carpeta de salida' : `${fmt(S.csv.length)} certificados listos para validar`;
  $('[data-act=compilar]').disabled = !S.zips.length || S.busy;
  $$('.btn').forEach(b => { if (b.dataset.act !== 'compilar') b.disabled = S.busy; });
}
function busy(on, txt){
  S.busy = on; $('.status').classList.toggle('busy', on);
  $('#motor').textContent = on ? (txt || 'PROCESANDO') : 'MOTOR EN LÍNEA';
  $('#run').classList.toggle('running', on); refresh();
}

/* ---------------- pipeline / KPIs ---------------- */
function pipeline(n, fail){
  $('#pipe-nodes').innerHTML = ETAPAS.map((e, i) => `<div class="node ${fail && i === n ? 'fail' : i < n ? 'done' : i === n ? 'active' : ''}"><i>${i < n ? '✓' : i + 1}</i>${e}</div>`).join('');
  const pct = n < 0 ? 0 : Math.min(100, (n / (ETAPAS.length - 1)) * 100);
  $('#pipe-fill').style.width = pct + '%';
}
function ring(pct, color){
  const r = 23, c = 2 * Math.PI * r, off = c * (1 - Math.max(0, Math.min(100, pct)) / 100);
  return `<svg class="ring" viewBox="0 0 58 58" style="--k:${color}"><circle class="tr" cx="29" cy="29" r="${r}"/><circle class="pr" cx="29" cy="29" r="${r}" stroke-dasharray="${c}" stroke-dashoffset="${off}"/></svg>`;
}
function kpis(k){
  const V = (v, f) => k ? f(v) : '—';
  const c = k && k.cov;
  const items = [
    {l: 'Muestras validadas', v: V(k?.muestras_unicas ?? k?.muestras, fmt), d: k ? `códigos únicos · ${fmt(k.valores)} leyes` : 'MA405 · Cu Ag Mo As Zn', c: 'var(--cyan)'},
    {l: 'Coincidencia PELIM', v: V(k?.pct_pelim, x => fmt(x, x % 1 ? 2 : 0) + '%'), d: k ? `${k.pelim_validos} PELIM en col. S` : 'Archivo vs. columna S', c: k ? (k.pct_pelim >= 99.99 ? 'var(--good)' : 'var(--warn)') : '', ring: k ? k.pct_pelim : null},
    {l: 'Discrepancias de ley', v: V(k?.discrepancias, fmt), d: k ? `${fmt(k.muestras_con_disc)} muestras afectadas` : 'Certificado vs. maestro', c: k ? (k.discrepancias ? 'var(--crit)' : 'var(--good)') : ''},
    {l: 'Sobrelímites MA402', v: k ? `${fmt(k.sl_ok)}/${fmt(k.sobrelimites)}` : '—', d: k ? (k.sl_error ? `${k.sl_error} mal aplicados` : 'correctamente aplicados') : 'Re-ensaye > límite MA405', c: k ? (k.sl_error ? 'var(--crit)' : 'var(--good)') : ''},
    {l: 'Muestras repetidas', v: V(k?.rep_codigos ?? 0, fmt), d: k ? (k.rep_codigos ? `${fmt(k.rep_distintos)} con resultados distintos` : 'ningún código repetido') : 'Código col. A en 2+ CSV', c: k ? (k.rep_distintos ? 'var(--serious)' : 'var(--good)') : ''},
    {l: 'Cobertura del maestro', v: c ? fmt(c.pct_leyes_validadas, 1) + '%' : '—', d: c ? `${c.pelim_sin_cert} PELIM sin certificado` : 'Paso final', c: c ? (c.pct_leyes_validadas >= 99.99 ? 'var(--good)' : 'var(--warn)') : '', ring: c ? c.pct_leyes_validadas : null},
  ];
  $('#kpis').innerHTML = items.map(i => `<div class="kpi" style="--k:${i.c || 'var(--line-2)'}">${i.ring != null ? ring(i.ring, i.c) : ''}<div class="tx"><div class="l">${i.l}</div><div class="v">${i.v}</div><div class="d">${esc(i.d)}</div></div></div>`).join('');
}
function verdict(kind, title, sub){
  const v = $('#verdict'); v.dataset.k = kind; $('#v-title').textContent = title; $('#v-sub').textContent = sub;
}
function salidas(out){
  S.salidas = out || {};
  const L = Object.entries(S.salidas);
  $('#open-dir').disabled = !S.salida;
  if (!L.length){ $('#outs').innerHTML = '<li class="empty">Los archivos generados aparecerán aquí.</li>'; return; }
  const name = {html: 'Reporte gerencial interactivo', excel: 'Excel de auditoría técnica', duplicados: 'Reporte de errores · duplicados',
                zip_csv: 'CSV acumulados (correctos + duplicados)', reporte_zip: 'Reporte de duplicados (código de muestra)'};
  $('#outs').innerHTML = L.map(([k, p]) => { const ext = (p.split('.').pop() || '').toLowerCase(); const cls = ext === 'html' ? 'html' : ext === 'zip' ? 'zip' : 'xlsx';
    return `<li><div class="out-ic ${cls}">${ext.toUpperCase()}</div><div class="out-tx"><b title="${esc(p)}">${esc(name[k] || base(p))}</b><small>${esc(base(p))}</small></div><button data-open="${esc(p)}" title="Abrir"><svg><use href="#i-open"/></svg></button></li>`; }).join('');
}

/* ---------------- acciones ---------------- */
const ACT = {
  async maestro(){ const r = await API.seleccionar_maestro(); if (!r) return;
    S.maestro = r.ruta; setFile('#f-maestro', r.ruta, `${r.nombre} · ${r.tam}`); log(`▸ Maestro: ${r.nombre}`); refresh(); },
  async csv(){ const r = await API.seleccionar_csv(); if (r && r.length) setCsv(r, 'selección manual'); },
  async carpeta_csv(){ const r = await API.seleccionar_carpeta_csv(); if (!r) return;
    if (!r.csv.length) return toast('La carpeta no contiene archivos CSV.', true); setCsv(r.csv, base(r.carpeta)); },
  async zip(){ const r = await API.seleccionar_zip(); if (!r || !r.length) return;
    S.zips = r; setFile('#f-zip', r[0], r.map(base).join(', ')); refresh(); },
  async compilar(){
    if (!S.salida) return toast('Define primero la carpeta de salida (paso 03).', true);
    busy(true, 'COMPILANDO ZIP'); log('◆ Opción B · Descompresión y compilación en csv_acumulados');
    try{ const r = await API.compilar_zip(S.zips, S.salida);
      if (!r.ok) throw new Error(r.error);
      setCsv(r.csv, 'csv_acumulados');
      salidas(Object.assign({}, S.salidas, r.salidas));
      toast(`${fmt(r.resumen.extraidos)} CSV compilados · ${fmt(r.resumen.rep_codigos)} códigos de muestra repetidos (${fmt(r.resumen.rep_distintos)} con resultados distintos)`);
    } catch(e){ log('✕ ' + e.message, 'err'); toast(e.message, true); }
    finally{ busy(false); }
  },
  async comp_carpeta(){ await compilado('carpeta'); },
  async comp_zip(){ await compilado('zip'); },
  async salida(){ const r = await API.seleccionar_salida(); if (!r) return;
    S.salida = r; setFile('#f-salida', r, r); $('#open-dir').disabled = false; refresh(); },
};
async function compilado(tipo){
  busy(true, 'CARGANDO COMPILADO');
  try{ const r = await API.seleccionar_compilado(tipo); if (r && !r.ok) throw new Error(r.error);
       if (r) setCsv(r.csv, `compilado · ${r.duplicados} duplicados excluidos`); }
  catch(e){ log('✕ ' + e.message, 'err'); toast(e.message, true); }
  finally{ busy(false); }
}
async function ejecutar(){
  busy(true, 'VALIDANDO'); pipeline(0); kpis(null);
  verdict('run', 'Validación en curso', 'Cruzando certificados contra la base maestra…');
  log('◆ Inicio de validación MA405 / MA402');
  try{
    const r = await API.ejecutar({maestro: S.maestro, csv: S.csv, salida: S.salida, autor: $('#autor').value,
                                  abrir_html: $('#abrir-html').checked, abrir_carpeta: $('#abrir-carpeta').checked});
    if (!r.ok) throw new Error(r.error);
    pipeline(ETAPAS.length); kpis(r.kpis);
    const k = r.kpis, err = k.discrepancias + k.no_encontradas + k.sl_error + k.criticos;
    if (err) verdict('crit', 'CON ERRORES · REQUIERE CORRECCIÓN', `${fmt(k.hallazgos)} hallazgos · ${fmt(k.criticos)} críticos · cobertura del maestro ${fmt(k.cov.pct_leyes_validadas, 1)} %`);
    else if (k.hallazgos) verdict('warn', 'VALIDADA CON OBSERVACIONES', `${fmt(k.hallazgos)} hallazgos menores · cobertura del maestro ${fmt(k.cov.pct_leyes_validadas, 1)} %`);
    else verdict('ok', 'BASE DE DATOS VALIDADA · 100 % CONFORME', `${fmt(k.muestras)} muestras sin observaciones`);
    salidas(Object.assign({}, S.salidas, r.salidas));
    toast('Validación completada. Entregables generados.');
  } catch(e){
    const n = $$('.node.active').length ? ETAPAS.indexOf($('.node.active').textContent.slice(1)) : 0;
    pipeline(Math.max(n, 0), true); verdict('crit', 'Proceso interrumpido', e.message); log('✕ ' + e.message, 'err'); toast(e.message, true);
  } finally { busy(false); }
}

/* ---------------- API expuesta a Python ---------------- */
window.SIV = {
  log: (m, t) => log(m, t),
  etapa: n => pipeline(n),
};

/* ---------------- arranque ---------------- */
function reloj(){
  const d = new Date();
  $('#reloj').textContent = d.toLocaleTimeString('es-PE', {hour12: false, timeZone: 'America/Lima'});
  $('#fecha').textContent = 'LIMA · ' + d.toLocaleDateString('es-PE', {day: '2-digit', month: 'short', year: 'numeric', timeZone: 'America/Lima'}).toUpperCase();
}
function bind(){
  $$('[data-act]').forEach(b => b.addEventListener('click', () => ACT[b.dataset.act] && ACT[b.dataset.act]()));
  $$('.seg button').forEach(b => b.addEventListener('click', () => {
    S.modo = b.dataset.modo; $$('.seg button').forEach(x => x.classList.toggle('on', x === b));
    $$('.pane').forEach(p => p.hidden = p.dataset.pane !== S.modo);
  }));
  $('#run').addEventListener('click', ejecutar);
  $('#clear-log').addEventListener('click', () => { $('#log').innerHTML = ''; });
  $('#open-dir').addEventListener('click', () => S.salida && API.abrir(S.salida));
  $('#outs').addEventListener('click', e => { const b = e.target.closest('[data-open]'); if (b) API.abrir(b.dataset.open); });
}
async function init(){
  API = window.pywebview.api;
  const e = await API.estado_inicial();
  $('#ver').textContent = 'v' + e.version; $('#empresa').textContent = e.empresa;
  if (e.logo){ $('#logo').src = e.logo; $('#logo').hidden = false; }
  if (e.salida){ S.salida = e.salida; setFile('#f-salida', e.salida, e.salida); $('#open-dir').disabled = false; }
  if (e.autor) $('#autor').value = e.autor;
  log(`◆ SIVMCP v${e.version} · motor de validación listo`);
  log('  Paso 01: selecciona la base maestra Assay_KPDI_Integral');
  refresh();
}
pipeline(-1); kpis(null); setCsv([]); reloj(); setInterval(reloj, 1000); bind();
if (window.pywebview && window.pywebview.api) init(); else window.addEventListener('pywebviewready', init);
