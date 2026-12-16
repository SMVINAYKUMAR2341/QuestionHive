'use strict'
/* Question Hive exam studio - frontend */
const $ = id => document.getElementById(id)
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';')
const ico = n => `<i data-lucide="${n}"></i>`
const icons = () => { try { lucide.createIcons() } catch (e) {} }
const btn = (text, act, icon = '', cls = '', extra = '') => `<button type=button class="${cls}" onclick="${act}" ${extra}>${icon ? ico(icon) : ''}${text}</button>`
const STATUS = { pending: ['Pending', ''], queued: ['Queued', 'b-blue'], retrieving: ['Retrieving sources', 'b-blue'], generating: ['Generating', 'b-violet'], drafted: ['Drafted', 'b-ok'], review: ['Requires review', 'b-warn'], validated: ['Validated', 'b-ok'], failed: ['Failed', 'b-bad'] }
const ROLE = { question_paper: ['Question paper', 'b-ok'], answer_key: ['Answer key', 'b-warn'], correspondence: ['Letter', 'b-bad'], circular: ['Circular', 'b-bad'], blank: ['Blank', ''], other: ['Other', ''] }
const VIEWS = ['Question Paper', 'Answer Key', 'Marking Scheme', 'CO-PO-PSO Mapping', 'Source References']
const VKEY = ['paper', 'key', 'scheme', 'mapping', 'refs']
const LTABS = ['Paper Settings', 'Header and Footer', 'Questions', 'Marking Scheme', 'Outcome Mapping', 'References']
const STEPS = [['documents', 'Documents'], ['template', 'Template'], ['syllabus', 'Syllabus'], ['outcomes', 'Outcomes'], ['pattern', 'Pattern'], ['editor', 'Editor']]
let health = null, s = null, route = 'dashboard', step = 'documents', tab = 2, view = 0, cur = 0, zoom = 0, saveTimer, pollTimer, jobTimer
let tplPage = 0, tplItems = null, drag = null, fit = true

function toast(t, hold = false) { const e = $('toast'); e.hidden = false; e.textContent = t; clearTimeout(e._t); if (!hold) e._t = setTimeout(() => e.hidden = true, 6500) }
window.onunhandledrejection = ev => toast(ev.reason?.message || String(ev.reason))
window.onerror = (m) => toast('Script error: ' + m)
async function api(path, data, method) {
  const opt = data instanceof FormData ? { method: 'POST', body: data } : data !== undefined ? { method: method || 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) } : { method: method || 'GET' }
  const r = await fetch(path, opt)
  if (!r.ok) { let t = await r.text(); try { t = JSON.parse(t).detail } catch (e) {} ; throw Error(typeof t === 'string' ? t : JSON.stringify(t)) }
  const ct = r.headers.get('content-type') || ''
  return ct.includes('json') ? r.json() : r.blob()
}
function saveBlob(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 30000) }
function modal(html) { $('modal').innerHTML = '<div>' + html + '</div>'; $('modal').hidden = false; icons() }
function closeModal() { $('modal').hidden = true; $('modal').innerHTML = '' }

/* ------------------------------------------------------------ frame */
function rail(){
  const items=[['dashboard','Dashboard','layout-grid'],['create','Create Paper','square-pen'],['papers','My Papers','file'],['outcomes-list','Outcome Mapping','network'],['system','System Status','monitor']]
  const dark=document.documentElement.dataset.theme==='dark'
  $('rail').innerHTML=`<div class=brand>${ico('layers')}Question Hive</div><nav aria-label="Workspace">${items.map(([k,t,i])=>btn(t,`go('${k}')`,i,(route==='project'?'papers':route)===k?'on':'')).join('')}</nav>
    <div class=tools>${btn('','switchTheme()',dark?'sun':'moon','','aria-label="Switch to '+(dark?'light':'dark')+' mode"')}<span title="Local workspace">${ico('user')}</span></div>`
  $('top').hidden=route!=='project'
  document.body.dataset.route=route
}
function pills() {
  const h = health
  if (!h) return `<span class=pill><span class=dot></span>Checking Ollama...</span>`
  let o
  if (!h.connected) o = `<span class=pill title="${esc(h.error)}" onclick="go('system')"><span class="dot bad"></span>Ollama offline</span>`
  else if (h.ready) o = `<span class=pill title="Ollama ${esc(h.version)} at ${esc(h.host)}. Test: ${esc(h.test?.response)} in ${h.test?.ms} ms" onclick="go('system')"><span class="dot ok"></span>Ollama ready · ${esc(h.model)}</span>`
  else o = `<span class=pill title="${esc(h.test?.error || 'Inference test pending')}" onclick="go('system')"><span class="dot warn"></span>${h.testing ? 'Testing ' + esc(h.model) + '...' : 'Ollama connected · ' + esc(h.model || 'no model') + (h.test && !h.test.ok ? ' · test failed' : ' · not tested')}</span>`
  const g = h.gpu || {}
  const gp = g.available ? `<span class=pill title="Driver ${esc(g.driver)} · ${g.util}% utilisation" onclick="go('system')"><span class="dot ok"></span>${esc(g.name.replace('NVIDIA GeForce ', ''))} · ${g.used_mib}/${g.total_mib} MiB</span>` : `<span class=pill title="${esc(g.error)}"><span class="dot bad"></span>GPU not detected</span>`
  const l = (h.loaded || []).find(x => x.name === h.model)
  const al = l ? `<span class=pill title="Context ${l.context} · ${l.vram_mib} MiB in VRAM of ${l.size_mib} MiB"><span class="dot ${l.gpu_percent >= 100 ? 'ok' : l.gpu_percent > 0 ? 'warn' : 'bad'}"></span>${esc(l.name)} ${l.gpu_percent}% GPU</span>` : `<span class=pill title="The model loads on first use and unloads after idle time"><span class=dot></span>Model not loaded</span>`
  return o + gp + al
}
function topbar() {
  const crumb = route === 'project' && s ? `${esc(s.title)} <span class=muted>/ ${STEPS.find(x => x[0] === step)?.[1]}</span>` : { dashboard: 'Dashboard', create: 'Create Question Paper', papers: 'My Question Papers', 'outcomes-list': 'Outcome Mapping', system: 'System Status' }[route]
  $('top').innerHTML = `<div class=crumb>${crumb}</div><div class=spacer></div>${pills()}`
}
async function refreshHealth(){
  try{health=await api('/api/health')}catch(e){health={connected:false,error:e.message}}
  topbar()
  if(route==='system' && !document.activeElement.matches('select'))renderSystem()
  if($('gpuSummary')){ $('gpuSummary').innerHTML=gpuSummary(); $('localModel').innerHTML=modelSummary(); icons() }
}
setInterval(refreshHealth,10000)
async function go(r){
  if(r===route && r==='create')return
  await flush()
  route=r
  if(r!=='project'){s=null;stopPoll()}
  render()
}
function render(){rail();topbar();({dashboard:renderDash,create:renderCreate,papers:renderDash,'outcomes-list':renderDash,system:renderSystem,project:renderProject})[route]();icons()}
const formatCount=n=>Number(n).toLocaleString('en-US')
const pct=(a,b)=>b>0?Math.max(0,Math.min(100,100*a/b)):0
function meter(v){
  return `<div class=meter role=meter aria-label="Usage" aria-valuenow="${Math.round(v)}">${Array.from({length:10},(_,i)=>`<span><i style="width:${pct(v-i*10,10)}%"></i></span>`).join('')}</div>`
}
function gauge(v,caption=''){
  return `<div class="dial ${caption?'memory':''}"><svg viewBox="0 0 220 125" aria-hidden=true><path d="M12 112a98 98 0 0 1 196 0"/><path d="M12 112a98 98 0 0 1 196 0" pathLength="100" style="stroke-dasharray:${v} 100;opacity:${v?1:0}"/></svg><div><strong>${Math.round(v)}%</strong>${caption}</div></div>`
}
function modelSummary(){
  return `<div>Local Model<strong>${esc(health?.model||'—')}</strong></div><span class="badge ${health?.connected?'b-ok':''}">${health?.connected?'Running':health?'Offline':'Checking'}</span>`
}
function gpuSummary(){
  const g=health?.gpu,v=pct(g?.used_mib,g?.total_mib)
  return `<h2>System Status</h2><div class=row>${ico('memory-stick')}<div><b>${esc(g?.available?g.name.replace('NVIDIA GeForce ',''):health?'GPU unavailable':'Checking GPU')}</b><p>${g?.available?formatCount(g.used_mib)+' / '+formatCount(g.total_mib)+' MiB':''}</p></div><b class=push>${g?.available?Math.round(v)+'%':'—'}</b></div>${meter(v)}<div class=row>${ico('info')}${health?.loaded?.some(x=>x.name===health.model)?'Model loaded':'Model not loaded'}${btn('Setup Guide','setupGuide()','external-link','plain guide')}</div>`
}
async function renderDash(){
  const current=route
  $('page').innerHTML='<div class=loading></div>'
  const ps=await api('/api/projects')
  if(current!==route)return
  const sum=k=>ps.reduce((t,p)=>t+p[k],0)
  const card=(i,t,n)=>`<div class="card stat">${ico(i)}<div>${t}<strong>${formatCount(n)}</strong></div></div>`
  $('page').innerHTML=`<div class="row between"><h1>${{dashboard:'Dashboard',papers:'My Question Papers','outcomes-list':'Outcome Mapping'}[current]}</h1>${btn('New Question Paper',"go('create')",'plus','blue')}</div>
  ${current==='dashboard'?`<div class="grid g4 stats">${card('file','Papers',ps.length)}<div class='card stat'>${ico('file-check')}<div>Selected set · drafted<strong id=draftCount>—</strong></div></div>${card('layers','Indexed Passages',sum('chunks'))}<div class="card stat">${ico('cpu')}<div id=localModel>${modelSummary()}</div></div></div>
  <div class="grid summaries"><section class=card><h2>Drafting Progress</h2><div class=row><select aria-label="Progress paper" id=progressPaper onchange="loadProgress()" style="flex:1">${ps.map(p=>`<option value="${p.id}" ${p.id===sessionStorage.lastPaper?'selected':''}>${esc(p.title)}</option>`).join('')}</select><select aria-label="Progress set" id=progressSet disabled></select></div><div id=progressBody aria-live=polite></div></section><section class=card id=gpuSummary>${gpuSummary()}</section></div>`:''}
  <section class="card papers"><h2>Question Papers</h2><label class=search>${ico('search')}<input type=search aria-label="Search papers" placeholder="Search papers..." oninput="filterPapers(this.value)"></label>
  <div class=overflow><table class=tbl><thead><tr>${['Title','Subject','Active parts','With text','Status',''].map(t=>`<th>${t}</th>`).join('')}</tr></thead><tbody>${ps.map(p=>`<tr><td><b>${esc(p.title)}</b></td><td>${esc(p.subject)} ${esc(p.code)}</td><td>${p.confirmed?p.rows:'Not confirmed'}</td><td>${p.done} / ${p.rows}</td><td><span class="badge ${p.failed?'b-bad':p.stage?.toLowerCase()==='ready'?'b-ok':''}">${p.failed?p.failed+' failed':p.stage?.toLowerCase()==='ready'?ico('check'):''}${p.failed?'':esc(p.stage?.replace(/^./,c=>c.toUpperCase()))}</span></td><td>${btn('Open',`openProject('${p.id}','${current==='outcomes-list'?'outcomes':''}')`,'arrow-up-right')}</td></tr>`).join('')}</tbody></table></div><p id=empty ${ps.length?'hidden':''}>${ps.length?'No matching papers.':'No papers yet.'}</p></section>`
  icons()
  if(current==='dashboard')await loadProgress()
}
function draftStats(rows){
  let failed=0,done=0,review=0
  for(const r of rows){
    if(r.status==='failed'){failed++;continue}
    if(!r.question?.trim()||r.pending_task||['queued','retrieving','generating','answering','reviewing'].includes(r.status))continue
    done++
    if(r.status==='review')review++
  }
  return {total:rows.length,done,failed,review,remaining:rows.length-done-failed}
}
async function loadProgress(){
  const id=$('progressPaper').value,body=$('progressBody'),picker=$('progressSet')
  picker.disabled=true;picker.innerHTML=''
  $('draftCount').textContent='—'
  if(!id){body.textContent='Create a paper to see progress.';return}
  body.textContent='Loading progress…'
  try{
    const project=await api('/api/p/'+id)
    if(!body.isConnected||$('progressPaper').value!==id)return
    sessionStorage.lastPaper=id
    const active=project.active_set||'A',sets={...project.other_sets,[active]:project.rows||[]}
    const keys=Object.keys(sets).sort()
    picker.innerHTML=keys.map(k=>`<option value="${esc(k)}">Set ${esc(k)}</option>`).join('')
    picker.value=active;picker.disabled=keys.length===1
    picker.onchange=()=>{
      const {total,done,failed,review,remaining}=draftStats(sets[picker.value])
      $('draftCount').textContent=done+' / '+total
      body.innerHTML=`<div class=split>${gauge(pct(done,total))}<div><b>${done} of ${total} parts drafted</b>
        <p><i class="dot ok"></i>${review} drafts need review</p><p><i class=dot></i>${remaining} pending</p>
        ${failed?`<p><i class="dot bad"></i>${failed} failed · excluded from drafts</p>`:''}</div></div>`
    }
    picker.onchange()
  }catch(e){if(body.isConnected&&$('progressPaper').value===id)body.textContent='Progress unavailable. '+e.message}
}
function filterPapers(value){
  const rows=document.querySelectorAll('.papers tbody tr')
  rows.forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(value.trim().toLowerCase()))
  $('empty').hidden=[...rows].some(r=>!r.hidden)
}
function renderSystem(){
  const h=health||{},g=h.gpu||{},t=h.test,l=h.loaded?.find(x=>x.name===h.model),ok=h.ready&&g.available&&h.tesseract?.found
  const info=(icon,label,value)=>`<div class=detail>${ico(icon)}${label}<span>${esc(value||'—')}</span></div>`
  $('page').innerHTML=`<div class=row><h1>System Status</h1><i class="dot ${ok?'ok':'warn'}"></i>${ok?'All systems operational':!health||h.testing?'Checking systems':'Check system details'}</div>
  <div class="grid diagnostics"><section class="card stack"><h2>${ico('bot')} Ollama <span class="badge ${h.connected?'b-ok':'b-bad'}">${h.connected?'Connected':health?'Offline':'Checking'}</span></h2>
  ${esc(h.error)}${info('box','Version',h.version)}${info('link','Endpoint',h.host)}${info('folder','Model directory',h.ollama_models_dir)}
  <label>Selected model<select onchange="pickModel(this.value)">${h.models?.map(m=>`<option ${m===h.model?'selected':''}>${esc(m)}</option>`).join('')||'<option>No models</option>'}</select></label>
  <div class=row>Loaded in VRAM <span class=push>${l?formatCount(l.vram_mib)+' / '+formatCount(l.size_mib)+' MiB':'Model not loaded'}</span>${l?`<span class=badge>${l.gpu_percent}% GPU</span>`:''}</div>${meter(pct(l?.vram_mib,l?.size_mib))}
  ${(h.loaded||[]).filter(x=>x!==l).map(x=>info('cpu',esc(x.name),x.vram_mib+' MiB')).join('')}
  <div class="note row ${h.testing?'':t?.ok?'ok':t?'bad':''}">${h.testing?'Inference test running…':t?.ok?`${ico('circle-check')}<b title="${esc(t.at+' · '+t.response+' · load '+t.load_ms+' ms · '+t.gpu_percent+'% GPU')}">Inference test passed</b><div class=push>${ico('zap')} ${t.tps} tokens/s<br>${ico('clock')} ${formatCount(t.ms)} ms total</div>`:t?'Inference test failed · '+esc(t.error):'Not tested yet'}</div>
  ${btn('Run inference test','runTest()','play','blue',h.testing||!h.model?'disabled':'')}</section>
  <section class=card><h2>${ico('cpu')} GPU</h2>${g.available?`<b>${esc(g.name)}</b>　•　Driver ${esc(g.driver)}<div class=split>${gauge(pct(g.used_mib,g.total_mib),`Memory used<br>${formatCount(g.used_mib)} / ${formatCount(g.total_mib)} MiB`)}<div>${ico('gauge')} GPU utilisation<strong>${g.util}%</strong>${meter(pct(g.util,100))}</div></div>`:esc(g.error||'GPU unavailable')}</section>
  <section class=card><h2>${ico('scan-line')} OCR</h2><div class=row>${h.tesseract?.found?`<span class="badge b-ok">${ico('check')} Tesseract found</span>${esc(h.tesseract.path)}`:'Tesseract unavailable. Scanned pages cannot be read.'}</div></section></div>`
  icons()
}
async function runTest() { health.testing = true; renderSystem(); try { await api('/api/health/test', {}) } finally { await refreshHealth() } }
async function pickModel(m) { await api('/api/model', { name: m }); toast('Selected ' + m + '. Running an inference test.'); setTimeout(refreshHealth, 1500) }

/* ------------------------------------------------------------- create */
function renderCreate(){
  const zone=(name,title,multi=false,optional=false)=>`<div class=slot><label class="drop ${optional?'compact':''}" ondragover="event.preventDefault();this.classList.add('over')" ondragleave="this.classList.remove('over')" ondrop="dropFiles(event,this)">
    <input type=file name="${name}" ${multi?'multiple':''} accept=".pdf,.docx,.txt,.png,.jpg,.jpeg" onchange="showFiles(this)">
    ${ico('file-text')}${title}${optional?ico('plus'):'<small>Drop files here or <u>Browse</u></small>'}</label><div aria-live=polite></div></div>`
  $('page').innerHTML=`<h1>Create Question Paper</h1><section class="card upload">
    <label>Paper title<input id=ptitle placeholder="e.g. BCS403 DBMS Semester End Examination"></label>
    <h3>Required files</h3><p>These files are essential for generating the question paper.</p>
    <div class=grid>${zone('syllabus','Syllabus *')}${zone('sources','Textbooks and notes *',true)}</div>
    <h3>Optional files</h3><p>Add supporting files for better analysis and mapping.</p>
    <div class="grid g3">${zone('template','Question paper template',false,true)}${zone('outcomes','CO / PO / PSO document',false,true)}${zone('history','Previous question papers',true,true)}</div>
    <div class=row>${ico('info')} Scanned templates take about one minute at 300 DPI.
    ${btn('Upload and analyse','createProject()','upload','blue push','id=submitFiles')}</div><output id=transfer aria-live=polite></output></section>`
  icons()
  try{uploadCache($('page'))}catch{toast('Browser storage unavailable. Keep this page open while uploading.')}
}
function setFiles(input,files){
  const dt=new DataTransfer()
  files.forEach(f=>dt.items.add(f))
  input.files=dt.files
  input.dispatchEvent(new Event('change',{bubbles:true}))
}
function dropFiles(e,label){
  e.preventDefault();label.classList.remove('over')
  const input=label.querySelector('input'),files=[...e.dataTransfer.files]
  if(!files.length||input.disabled)return
  if(!input.multiple&&files.length>1)return toast('Choose one file for this field.')
  if(files.some(f=>!input.accept.split(',').some(ext=>f.name.toLowerCase().endsWith(ext))))return toast('Choose PDF, DOCX, TXT, PNG or JPEG files.')
  setFiles(input,input.multiple?[...input.files,...files]:files)
}
function showFiles(input){
  const target=input.closest('.slot').lastElementChild
  target.innerHTML=[...input.files].map((f,i)=>`<div class=row>${esc(f.name)}${btn('',`removeUpload(this,${i})`,'x','plain','aria-label="Remove '+esc(f.name)+'"')}</div>`).join('')
  icons()
}
function removeUpload(button,i){
  const input=button.closest('.slot').querySelector('input')
  setFiles(input,[...input.files].filter((_,j)=>i!==j))
}
function activity(title,detail,complete=false){
  return `<div class="activity ${complete?'complete':''}" role=status>
    <div class=row>${ico(complete?'circle-check':'loader-circle')}<b>${esc(title)}</b><span>${esc(detail)}</span></div>
    ${complete?'':'<div class="track busy" role="progressbar" aria-label="'+esc(title)+'"><i></i></div>'}</div>`
}
async function createProject(){
  const title=$('ptitle').value.trim(),output=$('transfer')
  if(!title)return toast('Enter a paper title.')
  const fd=new FormData()
  fd.append('title',title)
  for(const input of document.querySelectorAll('.slot input'))for(const f of input.files)fd.append(input.name,f)
  if(!fd.has('syllabus'))return toast('Choose the syllabus file.')
  if(!fd.has('sources'))return toast('Choose at least one textbook or notes file.')
  const controls=document.querySelectorAll('.upload :is(button,input)')
  controls.forEach(x=>x.disabled=true)
  const submit=$('submitFiles')
  const cancel=document.createElement('button')
  cancel.textContent='Cancel upload'
  submit.after(cancel)
  output.innerHTML=activity('Uploading','Preparing files…')
  icons()
  const track=output.querySelector('.track')
  const detail=output.querySelector('span')
  let timer
  try{
    const p=await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest()
      xhr.open('POST','/api/projects')
      xhr.responseType='json'
      const progress=text=>{
        submit.textContent=text
        clearTimeout(timer)
        timer=setTimeout(()=>{
          reject(Error('Upload stopped responding. Check My Papers before retrying.'))
          xhr.abort()
        },60000)
      }
      cancel.onclick=()=>xhr.abort()
      xhr.onabort=()=>reject(Error('Upload cancelled. Your selections are still here.'))
      progress('Uploading…')
      xhr.upload.onprogress=e=>{
        progress('Uploading…')
        if(!e.lengthComputable||!e.total)return
        const value=Math.floor(pct(e.loaded,e.total))
        track.classList.remove('busy')
        track.setAttribute('aria-valuenow',value)
        track.firstElementChild.style.width=value+'%'
        detail.textContent=value+'% · '+formatCount(e.loaded)+' / '+formatCount(e.total)+' bytes'
      }
      xhr.upload.onload=()=>{
        progress('Saving documents…')
        output.innerHTML=activity('Transfer complete','Waiting for the server to confirm receipt…')
        icons()
      }
      xhr.onload=()=>{
        const detail=xhr.response?.detail
        if(xhr.status>=200&&xhr.status<300&&xhr.response?.id)resolve(xhr.response)
        else reject(Error(Array.isArray(detail)?detail.map(x=>x.msg).join(', '):detail||'Upload failed (HTTP '+xhr.status+').'))
      }
      xhr.onerror=()=>reject(Error('Upload failed. Check the local server and reselect any moved or changed files.'))
      xhr.send(fd)
    })
    clearTimeout(timer)
    try{uploadCache(null,true)}catch{}
    if(!output.isConnected)toast('Uploaded. Follow analysis in My Papers.')
    if(output.isConnected){
      stopPoll()
      s=p;sessionStorage.lastPaper=p.id;route='project';cur=0;tplItems=null;tplPage=0;step='documents'
      render();poll()
    }
  }catch(e){output.textContent=e.message;toast(e.message)}
  finally{clearTimeout(timer);cancel.remove();submit.innerHTML=ico('upload')+'Upload and analyse';controls.forEach(x=>x.disabled=false);icons()}
}
async function openProject(id, st) {
  await flush()
  s = await api('/api/p/' + id); sessionStorage.lastPaper=id; route = 'project'; cur = 0; tplItems = null; tplPage = 0
  step = st || (!s.processing?.done ? 'documents' : !s.template?.confirmed ? (s.template?.status === 'none' ? 'pattern' : 'template') : 'editor')
  render(); poll()
}
function stopPoll() { clearTimeout(pollTimer); clearTimeout(jobTimer) }
async function poll() {
  clearTimeout(pollTimer)
  if (route !== 'project' || !s) return
  if (!s.processing?.done) {
    const current=s
    pollTimer=setTimeout(async()=>{
      if(s!==current)return
      try{
        const response=await fetch('/api/p/'+current.id,{signal:AbortSignal.timeout(15000)})
        if(!response.ok)throw Error('HTTP '+response.status)
        const next=await response.json()
        if(s!==current)return
        s=next
        if(next.processing?.done)tplItems=null
        if(next.processing?.done||next.processing?.stage!==current.processing?.stage)renderProject()
      }catch(e){
        if(s!==current)return
        toast('Analysis status unavailable. Retrying… '+e.message)
      }
      poll()
    },2000)
  }
  if (s.job?.running) watchJob()
}
function stepNav() { return `<div class=steps>${STEPS.map(([k, t], i) => btn(`<b>${i + 1}</b>${t}`, `setStep('${k}')`, '', step === k ? 'on' : '')).join('')}</div>` }
async function setStep(k) { await flush(); step = k; if (k === 'template') tplItems = null; renderProject() }
function processingBanner() {
  const p = s.processing || {}
  if (p.error) return `<div class="note bad" style="margin-top:10px">${esc(p.message)}: ${esc(p.error)}</div>`
  const count=s.files?.length||0
  const uploaded=count+' file'+(count===1?'':'s')+' uploaded'
  if(!p.done)return activity(p.stage==='queued'?'Waiting for analysis':'Analysing documents',uploaded+' · '+(p.message||'Processing documents'))
  return step==='documents'?activity('Analysis complete',uploaded+' · '+formatCount(s.chunks||0)+' passages indexed',true):''
}
function renderProject() {
  if (!s) return
  rail(); topbar()
  const head = `<div class="row between"><h1>${esc(s.title)}</h1><div class=row>${step === 'editor' ? genButtons() : ''}</div></div>${stepNav()}${processingBanner()}<div id=content></div>`
  $('page').innerHTML = head
  if (s.processing?.done && ['template','pattern','editor'].includes(step)) $('content').insertAdjacentHTML('beforebegin','<div id=workbench>'+projectTools()+'</div>')
  ;({ documents: renderDocuments, template: renderTemplate, syllabus: renderSyllabus, outcomes: renderOutcomes, pattern: renderPattern, editor: renderEditor })[step]()
  icons()
}

/* ---------------------------------------------------------- documents */
function renderDocuments() {
  const roles = { syllabus: 'Syllabus', source: 'Reference', template: 'Template', outcomes: 'Outcomes', past: 'Previous paper' }
  $('content').innerHTML = `<div class="card stack"><h2>Uploaded documents</h2><table class=tbl><tr><th>Role</th><th>File</th><th></th></tr>${s.files.map(f => `<tr><td>${roles[f.role] || f.role}</td><td>${esc(f.original)}</td><td><a href="/api/p/${s.id}/file/${f.name}" target=_blank>Open original</a></td></tr>`).join('')}</table>
  <div class=row><span class=badge>${s.chunks} indexed reference passages</span><span class=badge>${Object.keys(s.mods || {}).length} syllabus modules</span><span class=badge>${(s.catalog?.statements || []).length} course outcomes</span><span class=badge>Template: ${esc(s.template?.status || 'pending')}</span></div>
  ${s.processing?.done ? `<div class=row>${btn('Continue to template review', "setStep('template')", 'arrow-right', 'blue')}</div>` : ''}</div>`
}

/* ----------------------------------------------------------- template */
function tplFile() { return s.files.find(f => f.role === 'template')?.name }
function renderTemplate() {
  const t = s.template || {}
  const f = tplFile()
  if (!f) { $('content').innerHTML = `<div class="card stack"><h2>No template uploaded</h2><p>Define the examination structure under Pattern. Question Hive never creates a default layout automatically.</p>${btn('Define structure', "setStep('pattern')", 'arrow-right', 'blue')}</div>`; return }
  if (!s.processing?.done && t.status === 'pending') { $('content').innerHTML = `<div class=card><p>Template analysis is running. Rendered pages appear when it finishes.</p></div>`; return }
  if (!tplItems) tplItems = structuredClone(t.confirmed && t.confirmed_items ? t.confirmed_items : (t.items || []))
  const pages = t.pages || []
  const st = summarize(tplItems)
  const warn = (t.warnings || []).map(w => `<div class="note warn">${esc(w)}</div>`).join('')
  const h = t.header || {}
  $('content').innerHTML = `<div class="card stack"><div class="row between"><div class=row><h2>Template review</h2>${t.confirmed ? '<span class="badge b-ok">Confirmed</span>' : `<span class="badge ${t.status === 'detected' ? 'b-blue' : 'b-warn'}">${t.status === 'detected' ? 'Detected - confirm below' : 'Needs review'}</span>`}</div>
   <div class=row>${btn('Re-analyze selected pages', 'reanalyze(false)', 'refresh-cw')}${btn('Retry OCR', 'reanalyze(true)', 'scan-text')}${btn('Analysis log', 'showLog()', 'list')}${btn('Confirm template', 'confirmTemplate()', 'check', 'blue')}</div></div>
   ${warn}
   <div class=thumbs>${pages.map((p, i) => `<div class="thumb ${i === tplPage ? 'cur' : ''}" onclick="tplPage=${i};renderTemplate();icons()"><img loading=lazy src="/api/p/${s.id}/page/${f}/${i}?dpi=30"><div><input type=checkbox ${p.selected ? 'checked' : ''} onclick="event.stopPropagation()" onchange="s.template.pages[${i}].selected=this.checked"> p${i + 1}</div><span class="badge ${ROLE[p.role]?.[1] || ''}">${ROLE[p.role]?.[0] || esc(p.role)}</span><div><small>${esc(p.method)}${p.method === 'ocr' ? ' ' + Math.round(p.conf) + '%' : ''}</small></div></div>`).join('') || '<p>No pages rendered.</p>'}</div>
  </div>
  <div class=tpl style="margin-top:12px">
   <div class="card stack" style="margin:0"><div class="row between"><b>Page ${tplPage + 1} of ${pages.length} · ${ROLE[pages[tplPage]?.role]?.[0] || ''}</b><div class=row>${btn('', 'tplPage=Math.max(0,tplPage-1);renderTemplate();icons()', 'chevron-left')}${btn('', `tplPage=Math.min(${pages.length - 1},tplPage+1);renderTemplate();icons()`, 'chevron-right')}<small>Drag on the page to define a region</small></div></div>
    <div class=viewer id=viewer><img id=tplimg draggable=false src="/api/p/${s.id}/page/${f}/${tplPage}?dpi=110&boxes=1&t=${Date.now()}" onmousedown="dragStart(event)"><div class=sel id=sel hidden></div></div>
    <small>Blue: detected question rows · green: marks / level / CO cells · orange: module and OR rows.</small>
    ${(pages[tplPage]?.conflicts||[]).map(x=>`<div class="note warn">Check printed value · Tesseract read ${esc(x.primary)} · Windows read ${esc(x.secondary)}</div>`).join('')}</div>
   <div class="card stack" style="margin:0">
    <div class="grid g3"><div><small>University</small><div>${esc(h.university || '-')}</div></div><div><small>Heading</small><div>${esc(h.exam_heading || '-')}</div></div><div><small>Subject / code</small><div>${esc(h.subject || '-')} ${esc(h.code || '')}</div></div><div><small>Duration / max marks</small><div>${esc(h.duration || '-')} / ${esc(h.max_marks ?? '-')}</div></div><div><small>USN boxes</small><div>${h.usn ? (h.usn_boxes || 'present') : '-'}</div></div><div><small>Rule</small><div>${esc(h.rule?.text || '-')}</div></div></div>
    <div class="row"><span class=badge>${st.modules} modules</span><span class=badge>${st.questions} full questions</span><span class=badge>${tplItems.length} subquestions</span><span class=badge>${st.or} OR alternatives</span>${st.bad.map(x => `<span class="badge b-warn">${esc(x)}</span>`).join('')}</div>
    <div class=scrollbox><table class=tbl><tr><th style="width:46px">Q</th><th style="width:40px">Part</th><th style="width:50px">Mod</th><th>Question text (from template)</th><th style="width:52px">Marks</th><th style="width:50px">BL</th><th style="width:70px">CO</th><th style="width:34px" title="OR before this question">OR</th><th style="width:30px"></th></tr>
    ${tplItems.map((r, i) => `<tr onclick="if(${r.page ?? -1}>=0&&tplPage!==${r.page ?? 0}){tplPage=${r.page ?? 0};renderTemplate();icons()}"><td><input value="${esc(r.q)}" onchange="tplItems[${i}].q=this.value.replace(/\\D/g,'')"></td><td><input value="${esc(r.part)}" onchange="tplItems[${i}].part=this.value"></td><td><input value="${esc(r.module)}" onchange="tplItems[${i}].module=this.value"></td><td><textarea rows=2 onchange="tplItems[${i}].text=this.value">${esc(r.text)}</textarea>${r.inferred ? '<small class=muted>number inferred</small> ' : ''}${r.confidence && r.confidence < 75 ? `<small class=muted>OCR ${Math.round(r.confidence)}%</small>` : ''}${r.figure ? ' <span class="badge b-warn">figure</span>' : ''}</td><td><input value="${esc(r.marks ?? '')}" style="${r.marks == null ? 'border-color:var(--warning)' : ''}" onchange="tplItems[${i}].marks=this.value===''?null:+this.value;renderTemplate();icons()"></td><td><input value="${esc(r.bl)}" onchange="tplItems[${i}].bl=this.value.toUpperCase()"></td><td><input value="${esc(r.co)}" onchange="tplItems[${i}].co=this.value.toUpperCase()"></td><td><input type=checkbox ${r.after_or ? 'checked' : ''} onchange="tplItems[${i}].after_or=this.checked"></td><td>${btn("Split",`editDetected(${i},false)`)}${btn("Merge",`editDetected(${i},true)`)}${btn('', `tplItems.splice(${i},1);renderTemplate();icons()`, 'trash-2', 'plain danger')}</td></tr>`).join('')}
    </table></div>
    <div class=row>${btn('Add row', "tplItems.push({q:'',part:'',module:'',text:'',marks:null,bl:'',co:'',page:tplPage});renderTemplate();icons()", 'plus')}<small>Edit any detected cell. Rows are kept in this order.</small></div>
   </div></div>`
}
function summarize(items) {
  const qs = {}, mods = new Set(); let or = 0
  items.forEach(r => { (qs[r.q] ??= []).push(r.marks); if (r.module) mods.add(r.module); if (r.after_or) or++ })
  const bad = []
  for (const [q, m] of Object.entries(qs)) if (m.some(x => x == null || isNaN(x))) bad.push(`Q${q}: marks missing`)
  return { questions: Object.keys(qs).length, modules: mods.size, or, bad }
}
function showLog() { modal(`<h2>Analysis log</h2><pre style="white-space:pre-wrap;font-size:11.5px">${esc((s.template.log || []).join('\n'))}</pre><div class=row>${btn('Close', 'closeModal()')}</div>`) }
async function reanalyze(retry) {
  const pages = (s.template.pages || []).map((p, i) => p.selected ? i : -1).filter(i => i >= 0)
  await api(`/api/p/${s.id}/template/analyze`, { pages: pages.length ? pages : null, retry_ocr: retry })
  s.processing = { stage: 'template', message: retry ? 'Re-running OCR on all pages' : 'Re-analysing template', done: false }
  tplItems = null; renderProject(); poll()
}
async function confirmTemplate() {
  if (!tplItems.length) return toast('No rows to confirm. Add rows or define regions on the page.')
  const missing = tplItems.filter(r => r.marks == null || r.marks === '' || isNaN(r.marks))
  if (missing.length) return toast('Enter marks for ' + missing.map(r => 'Q' + r.q + (r.part || '')).join(', ') + '.')
  const has = s.rows?.some(r => r.question)
  if (has && !confirm('This replaces the drafted questions with the new structure. Continue?')) return
  s = await api(`/api/p/${s.id}/template/confirm`, { items: tplItems, replace: has })
  toast('Template confirmed: ' + s.rows.length + ' question slots. Review the pattern next.')
  step = 'pattern'; renderProject()
}
function dragStart(ev) {
  ev.preventDefault()
  const img = $('tplimg'), box = img.getBoundingClientRect()
  drag = { x: ev.clientX - box.left, y: ev.clientY - box.top, box }
  const sel = $('sel'); sel.hidden = false
  const move = e => { const x = e.clientX - box.left, y = e.clientY - box.top; Object.assign(sel.style, { left: Math.min(x, drag.x) + img.offsetLeft + 'px', top: Math.min(y, drag.y) + img.offsetTop + 'px', width: Math.abs(x - drag.x) + 'px', height: Math.abs(y - drag.y) + 'px' }); drag.x2 = x; drag.y2 = y }
  const up = () => { document.removeEventListener('mousemove', move); document.removeEventListener('mouseup', up); regionDone() }
  document.addEventListener('mousemove', move); document.addEventListener('mouseup', up)
}
function regionDone() {
  if (!drag || drag.x2 == null || Math.abs(drag.x2 - drag.x) < 8 || Math.abs(drag.y2 - drag.y) < 8) { $('sel').hidden = true; return }
  const p = s.template.pages[tplPage], k = p.width / drag.box.width
  const bbox = [Math.min(drag.x, drag.x2) * k, Math.min(drag.y, drag.y2) * k, Math.max(drag.x, drag.x2) * k, Math.max(drag.y, drag.y2) * k].map(v => Math.round(v * 10) / 10)
  drag.bbox = bbox
  modal(`<h2>Selected region · page ${tplPage + 1}</h2><p>Choose what this region is.</p><div class=row style="margin-top:10px">${btn('Add as question row', 'regionAs("row")', 'plus', 'blue')}${btn('Use as logo', 'regionAs("logo")', 'image')}${btn('Use as instructions panel', 'regionAs("panel")', 'layout-panel-top')}${btn('Read text', 'regionAs("text")', 'scan-text')}${btn('Cancel', 'closeModal();$("sel").hidden=true')}</div><div id=regout></div>`)
}
async function regionAs(kind) {
  const bbox = drag.bbox
  if (kind === 'panel') {
    await flush()
    const {panel} = await api(`/api/p/${s.id}/template/logo`, {page: tplPage, bbox, kind})
    Object.assign(s.layout, {custom_panel:panel, paper_style:'exam', use_panel:true})
    closeModal(); toast('Instructions panel saved. Check the student paper in Editor.'); return
  }
  if (kind === 'logo') { const r = await api(`/api/p/${s.id}/template/logo`, { page: tplPage, bbox }); s.layout.logo = r.logo; closeModal(); toast('Logo updated from the template region.'); return }
  $('regout').innerHTML = '<div class=loading style="margin-top:10px"></div>'
  const r = await api(`/api/p/${s.id}/template/region`, { page: tplPage, bbox })
  if (kind === 'text') { $('regout').innerHTML = `<pre style="white-space:pre-wrap">${esc(r.text || '(no text found)')}</pre>`; return }
  const last = tplItems[tplItems.length - 1] || {}
  tplItems.push({ q: '', part: '', module: last.module || '', text: r.text.replace(/\s+/g, ' ').trim(), marks: null, bl: '', co: '', page: tplPage, bbox, method: 'manual' })
  closeModal(); renderTemplate(); icons(); toast('Row added. Enter its question number, part and marks.')
}

/* ----------------------------------------------------------- syllabus */
function renderSyllabus() {
  const a = s.analysis || {}
  $('content').innerHTML = `<div class="card stack"><div class="row between"><h2>${Object.keys(s.mods || {}).length} syllabus modules</h2>${btn('Re-analyze topics', 'reSyllabus()', 'refresh-cw')}</div>
  ${Object.entries(s.mods || {}).map(([m, t]) => `<details ${m === '1' ? 'open' : ''}><summary><b>Module ${esc(m)}</b> · ${esc(a[m]?.title || '')} · ${a[m]?.topics?.length || 0} topics ${a[m]?.hours ? '· ' + esc(a[m].hours) + ' hours' : ''}</summary><div style="margin:8px 0">${(a[m]?.topics || []).map(x => `<span class=chip>${esc(x)}</span>`).join('')}</div><label>Module text (edit to correct topics)<textarea rows=6 onchange="s.mods['${m}']=this.value;dirty(['mods'])">${esc(t)}</textarea></label></details>`).join('')}</div>`
}
async function reSyllabus() { await flush(); s = await api(`/api/p/${s.id}/syllabus/reanalyze`, {}); renderProject(); toast('Topics refreshed') }

/* ----------------------------------------------------------- outcomes */
function mappingTable() { return (s.catalog?.tables || []).find(t => t.type === 'mapping' && !t.duplicate) }
function renderOutcomes() {
  const c = s.catalog || {}
  const st = c.statements || []
  const m = mappingTable()
  const att = (c.tables || []).filter(t => t.type !== 'mapping')
  const opts = ['', '1', '2', '3', '-']
  $('content').innerHTML = `<div class="card stack"><div class="row between"><h2>Course outcome definitions</h2><div class=row>${btn('Re-extract', 'reOutcomes()', 'refresh-cw')}${btn('Add outcome', "s.catalog.statements.push({code:'CO'+(s.catalog.statements.length+1),text:'',printed:false,proposed:true});dirty(['statements']);renderOutcomes();icons()", 'plus')}</div></div>
   ${(c.notes || []).map(n => `<div class="note warn">${esc(n)}</div>`).join('')}
   <table class=tbl><tr><th style="width:80px">Code</th><th>Statement</th><th style="width:70px">Bloom</th><th style="width:170px">Source</th><th style="width:30px"></th></tr>${st.map((x, i) => `<tr><td><input value="${esc(x.code)}" onchange="s.catalog.statements[${i}].code=this.value.toUpperCase().replace(/\\s/g,'');s.catalog.statements[${i}].proposed=false;dirty(['statements'])"></td><td><textarea rows=2 onchange="s.catalog.statements[${i}].text=this.value;dirty(['statements'])">${esc(x.text)}</textarea></td><td>${esc(x.bloom || '')}</td><td>${x.printed ? '<span class="badge b-ok">Printed code</span>' : x.proposed ? '<span class="badge b-warn">Proposed numbering</span>' : '<span class="badge b-blue">Faculty confirmed</span>'}<br><small>${esc(x.source || '')}</small></td><td>${btn('', `s.catalog.statements.splice(${i},1);dirty(['statements']);renderOutcomes();icons()`, 'trash-2', 'plain danger')}</td></tr>`).join('')}</table>
   ${st.some(x => x.proposed) ? btn('Confirm proposed numbering', "s.catalog.statements.forEach(x=>x.proposed=false);dirty(['statements']);renderOutcomes();icons()", 'check') : ''}</div>
  <div class="card stack"><div class="row between"><h2>CO-PO-PSO mapping matrix</h2><label class=row style="font-size:13px"><input type=checkbox ${s.approved ? 'checked' : ''} onchange="s.approved=this.checked;dirty(['approved'])"> Approve matrix for PO/PSO retrieval</label></div>
   ${m ? `<p>${esc(m.title)} ${m.section ? '· Section ' + esc(m.section) : ''} ${m.edited ? '<span class="badge b-blue">Faculty edited</span>' : `<span class=badge>Extracted from page ${(m.page ?? 0) + 1}</span>`}. Values are mapping strengths (1 low, 2 medium, 3 high). Empty cells mean no mapping.</p>
   <div style="overflow:auto"><table class=tbl><tr><th>CO</th>${m.columns.map(x => `<th>${esc(x)}</th>`).join('')}</tr>${m.rows.map((r, i) => `<tr><td><b>${esc(r.co)}</b></td>${m.columns.map(col => `<td><select style="width:52px" onchange="mappingTable().rows[${i}].values['${col}']=this.value;dirtyMatrix()">${opts.map(o => `<option ${String(r.values[col] ?? '') === o ? 'selected' : ''}>${o}</option>`).join('')}</select></td>`).join('')}</tr>`).join('')}</table></div>
   <div class=row>${btn('Add CO row', 'addMatrixRow()', 'plus')}</div>` : `<div class=note>No CO-PO-PSO mapping matrix was found in the uploaded outcome document. ${btn('Create matrix', 'createMatrix()', 'plus')}</div>`}
  </div>
  ${att.map(t => `<div class="card stack"><h2>${t.type === 'co_attainment' ? 'CO attainment (direct / indirect)' : 'CO-PO attainment'} <span class="badge b-violet">Attainment values - not mapping strengths</span></h2><p>${esc(t.title)} ${t.section ? '· Section ' + esc(t.section) : ''} · page ${(t.page ?? 0) + 1}${t.duplicate ? ' · duplicate of an earlier table' : ''}</p><div style="overflow:auto"><table class=tbl><tr><th>CO</th>${t.columns.map((x, j) => `<th>${esc(x)}${t.column_kinds ? ` <span class=badge>${t.column_kinds[j]}</span>` : ''}</th>`).join('')}</tr>${t.rows.map(r => `<tr><td><b>${esc(r.co)}</b></td>${(Array.isArray(r.values) ? r.values : t.columns.map(c => r.values[c])).map(v => `<td>${esc(v || '')}</td>`).join('')}</tr>`).join('')}</table></div></div>`).join('')}`
}
function dirtyMatrix() { const m = mappingTable(); s._matrix = { columns: m.columns, rows: m.rows }; dirty(['matrix']) }
function addMatrixRow() { const m = mappingTable(); const code = prompt('Outcome code', 'CO' + (m.rows.length + 1)); if (!code) return; m.rows.push({ co: code.toUpperCase(), values: {} }); dirtyMatrix(); renderOutcomes(); icons() }
function createMatrix() { const cols = prompt('Columns separated by commas', 'PO1,PO2,PO3,PO4,PO5,PO6,PO7,PO8,PO9,PO10,PO11,PO12,PSO1,PSO2'); if (!cols) return; const columns = cols.split(',').map(x => x.trim().toUpperCase()).filter(Boolean); (s.catalog.tables ??= []).unshift({ type: 'mapping', title: 'Faculty entered CO-PO-PSO mapping', columns, rows: (s.catalog.statements || []).map(x => ({ co: x.code, values: {} })), duplicate: false, meta: [], edited: true }); dirtyMatrix(); renderOutcomes(); icons() }
async function reOutcomes() { if (!confirm('Re-extract outcomes from the documents? Faculty edits to statements and the matrix are replaced.')) return; s = await api(`/api/p/${s.id}/outcomes/reanalyze`, {}); renderProject() }

/* ------------------------------------------------------------ pattern */
function groups() { const g = new Map(); for (const r of s.rows) { const k = r.group || ('Q' + r.q); if (!g.has(k)) g.set(k, new Map()); const o = g.get(k); const ok = r.option || ('Q' + r.q); if (!o.has(ok)) o.set(ok, []); o.get(ok).push(r) } return g }
function audit() {
  const issues = []; let total = 0
  const p = s.pattern || {}, exp = p.question_marks || {}
  for (const r of s.rows) if (!Number.isInteger(r.marks) || r.marks < 1) issues.push(`${r.label}: marks must be a positive whole number.`)
  const out = []
  for (const [g, opts] of groups()) {
    const sums = [...opts].map(([o, xs]) => [o, xs.reduce((a, x) => a + (+x.marks || 0), 0)])
    let n = s.attempts?.[g] ?? 1
    if (!Number.isInteger(n) || n < 1 || n > sums.length) { issues.push(`${g}: attempt between 1 and ${sums.length}.`); n = Math.max(1, Math.min(sums.length, +n || 1)) }
    const vals = sums.map(x => x[1])
    if (n < vals.length && new Set(vals).size > 1) issues.push(`${g}: alternatives carry different marks (${sums.map(x => x.join('=')).join(', ')}).`)
    const got = [...vals].sort((a, b) => b - a).slice(0, n).reduce((a, b) => a + b, 0)
    total += got
    for (const [o, xs] of opts) { const e = exp[o]; const sum = xs.reduce((a, x) => a + (+x.marks || 0), 0); if (e && sum !== +e) issues.push(`${o}: ${xs.map(x => x.marks).join(' + ')} = ${sum}, expected ${e}.`) }
    out.push({ g, n, sums, got })
  }
  const mm = +(p.max_marks || s.paper?.max_marks || 0)
  if (mm && total !== mm) issues.push(`Attempted marks ${total} differ from maximum marks ${mm}.`)
  return { total, mm, issues, out }
}
function markAdjustments(a) {
  if (!a.mm || a.total === a.mm || s.pattern.rule !== 'custom') return ''
  const buttons = []
  for (const {g, n, got} of a.out) {
    const options = [...groups().get(g).values()]
    if (options.length < 2 || n !== 1 || options.some(xs => xs.length !== options[0].length || xs.some(r => r.choice_kind !== 'set'))) continue
    const total = got + a.mm - a.total
    const marks = total / options[0].length
    if (marks > 0 && Number.isInteger(marks)) {
      const idx = a.out.findIndex(x => x.g === g)
      buttons.push(btn(`Set ${esc(g)} to ${total} (${options[0].map(() => marks).join(' + ')})`, `adjustSets(${idx},${marks})`))
    }
  }
  return buttons.length ? `<div class="note warn">Questions count for ${a.total} marks. The maximum is ${a.mm}. Choose a correction only if it matches your exam rules. Each button updates every alternative in that question.<div class=row>${buttons.join('')}</div></div>` : ''
}
function adjustSets(index, marks) {
  const {g} = audit().out[index]
  for (const rows of groups().get(g).values()) {
    for (const r of rows) {
      if (r.steps?.length && r.marks !== marks) r.status = 'review'
      r.marks = marks
    }
  }
  dirty(['rows'])
  renderPattern()
}
function renderPattern() {
  const p = s.pattern ||= {}
  if (!s.rows?.length) return renderBuilder()
  const a = audit()
  const pct = (obj, keys, k) => `<div class="grid ${keys.length > 3 ? 'g3' : 'g3'}">${keys.map(x => `<label>${x} %<input type=number min=0 max=100 value="${obj?.[x] ?? 0}" onchange="s.pattern.${k}['${x}']=+this.value;dirty(['pattern'])"></label>`).join('')}</div>`
  p.difficulty ||= { Easy: 30, Medium: 50, Hard: 20 }; p.bloom ||= { L1: 10, L2: 50, L3: 30, L4: 10, L5: 0, L6: 0 }
  const qnums = [...new Set(s.rows.map(r => r.q))]
  $('content').innerHTML = `<div class=grid style="grid-template-columns:minmax(0,1fr) minmax(0,1.25fr)">
  <div class="card stack"><h2>Examination pattern</h2>${p.detected ? '<div class="note ok">Values below were detected from the uploaded question paper. Edit before generating.</div>' : ''}
   ${markAdjustments(a)}
   ${s.rows.some(r => r.module_inferred) ? '<div class="note warn">The paper did not specify modules. Check the suggested syllabus matches in the editor.</div>' : ''}
   <div class=grid>
    <label>Maximum examination marks<input type=number value="${esc(p.max_marks ?? s.paper.max_marks ?? '')}" onchange="s.pattern.max_marks=+this.value;s.paper.max_marks=+this.value;dirty(['pattern','paper']);renderPattern()"></label>
    <label>Examination duration<input value="${esc(p.duration || s.paper.duration || '')}" onchange="s.pattern.duration=this.value;s.paper.duration=this.value;dirty(['pattern','paper'])"></label>
    <label>Number of modules<input type=number value="${new Set(s.rows.map(r => r.module)).size}" disabled></label>
    <label>Number of full questions<input type=number value="${qnums.length}" disabled></label>
    <label>Choice pattern<select onchange="s.pattern.rule=this.value;dirty(['pattern']);saveNow().then(renderPattern)">${[['per_module', 'Answer N question(s) from each module'], ['any_n', 'Answer any N questions'], ['all', 'All questions compulsory'], ['custom', 'Custom groups']].map(([v, t]) => `<option value=${v} ${p.rule === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label>
    ${p.rule === 'per_module' ? `<label>Questions to answer per module<input type=number min=1 value="${p.per_module_n || 1}" onchange="s.pattern.per_module_n=+this.value;dirty(['pattern']);saveNow().then(renderPattern)"></label>` : p.rule === 'any_n' ? `<label>Questions to answer (N)<input type=number min=1 value="${p.attempt_n || ''}" onchange="s.pattern.attempt_n=+this.value;dirty(['pattern']);saveNow().then(renderPattern)"></label>` : '<div></div>'}
    <label>Compulsory questions (e.g. 1, 2)<input value="${esc((p.compulsory || []).join(', '))}" onchange="s.pattern.compulsory=this.value.split(/[ ,]+/).filter(Boolean).map(x=>x.replace(/\\D/g,''));dirty(['pattern']);saveNow().then(renderPattern)"></label>
   </div>
   <h3>Difficulty distribution</h3>${pct(p.difficulty, ['Easy', 'Medium', 'Hard'], 'difficulty')}
   <h3>Bloom's level distribution (used when a slot has no printed level)</h3>${pct(p.bloom, ['L1', 'L2', 'L3', 'L4', 'L5', 'L6'], 'bloom')}
   <div class="note ${a.issues.length ? 'warn' : 'ok'}"><b>Attempted marks ${a.total}${a.mm ? ' / ' + a.mm : ''}</b>${a.issues.length ? '<br>' + a.issues.map(esc).join('<br>') : ' · structure is consistent'}</div>
   <div class=row>${btn('Open editor', "setStep('editor')", 'arrow-right', 'blue')}</div></div>
  <div class="card stack"><h2>Marks per module and question</h2><p>Enter subquestion marks as 5+8+7. Expected total is the printed full-question value. Attempted marks are computed from the choice pattern, not from printed totals.</p>
   ${a.out.map(({ g, n, sums, got }) => `<div class=card style="margin-top:6px;padding:10px"><div class="row between"><b>${esc(g)}</b><div class=row><small>attempt</small><input type=number min=1 max=${sums.length} value="${n}" style="width:60px" onchange="s.attempts['${esc(g)}']=+this.value;dirty(['attempts']);renderPattern()"><small>of ${sums.length} · counts ${got} marks</small></div></div>
     <div class="grid g3">${sums.map(([o, t]) => `<label>${esc(o)} subquestions<input value="${groups().get(g).get(o).map(r => r.marks).join('+')}" onchange="splitMarks('${esc(g)}','${esc(o)}',this.value)"><small>= ${t}${p.question_marks?.[o] ? ' · expected ' + p.question_marks[o] : ''} ${p.question_marks?.[o] && +p.question_marks[o] !== t ? '<span class="badge b-bad">mismatch</span>' : ''}</small></label>`).join('')}</div>
     <div class="grid g3">${sums.map(([o]) => `<label>${esc(o)} expected total<input type=number value="${p.question_marks?.[o] ?? ''}" onchange="(s.pattern.question_marks??={})['${esc(o)}']=this.value?+this.value:undefined;dirty(['pattern']);renderPattern()"></label>`).join('')}</div></div>`).join('')}
  </div></div>`
}
function splitMarks(g, o, val) {
  const parts = groups().get(g).get(o)
  const v = val.split('+').map(x => +x.trim())
  if (v.length !== parts.length || v.some(x => !Number.isInteger(x) || x < 1)) { toast(`${o} has ${parts.length} subquestion(s). Enter ${parts.length} positive whole numbers separated by +.`); return renderPattern() }
  parts.forEach((r, i) => { if (r.marks !== v[i]) { r.marks = v[i]; if (r.steps?.length) r.status = 'review' } })
  dirty(['rows']); renderPattern()
}
function renderBuilder() {
  $('content').innerHTML = `<div class="card stack"><h2>Choose a paper structure</h2><div class=row>${btn('Build sections and choices','openBuilder(-1)','plus','blue')}${btn('Use a saved pattern','openLibrary()','library')}${btn('Module wizard','moduleWizard()')}</div></div>`
}
function moduleWizard() {
  const b = s._builder ||= { modules: 5, perModule: 2, parts: '10+10', rule: 'per_module', max: 100, duration: '3 Hours' }
  $('content').innerHTML = `<div class="card stack" style="max-width:900px"><h2>Define the examination structure</h2>
  <div class="note">${s.template?.status === 'none' ? 'No template was uploaded.' : 'The template structure is not confirmed yet. You can confirm detected rows in the Template step instead.'} Describe the pattern below and create the slots explicitly.</div>
  <div class="grid g3"><label>Number of modules<input type=number min=1 value=${b.modules} onchange="s._builder.modules=+this.value;moduleWizard()"></label><label>Full questions per module<input type=number min=1 value=${b.perModule} onchange="s._builder.perModule=+this.value;moduleWizard()"></label><label>Default subquestion marks<input value="${esc(b.parts)}" onchange="s._builder.parts=this.value;moduleWizard()"></label>
  <label>Choice pattern<select onchange="s._builder.rule=this.value">${[['per_module', 'One question from each module'], ['any_n', 'Answer any N'], ['all', 'All compulsory']].map(([v, t]) => `<option value=${v} ${b.rule === v ? 'selected' : ''}>${t}</option>`).join('')}</select></label><label>Maximum marks<input type=number value=${b.max} onchange="s._builder.max=+this.value"></label><label>Duration<input value="${esc(b.duration)}" onchange="s._builder.duration=this.value"></label></div>
  <table class=tbl><tr><th>Module</th><th>Question</th><th>Subquestion marks</th></tr>${Array.from({ length: b.modules }, (_, m) => Array.from({ length: b.perModule }, (_, k) => { const q = m * b.perModule + k + 1; const key = 'Q' + q; return `<tr><td>${m + 1}</td><td>Q${q}</td><td><input value="${esc(b[key] || b.parts)}" onchange="s._builder['${key}']=this.value"></td></tr>` }).join('')).join('')}</table>
  <div class=row>${btn('Create structure', 'buildStructure()', 'check', 'blue')}</div></div>`
  icons()
}
async function buildStructure() {
  const b = s._builder, mods = []
  for (let m = 0; m < b.modules; m++) {
    const qs = []
    for (let k = 0; k < b.perModule; k++) { const q = m * b.perModule + k + 1; const parts = String(b['Q' + q] || b.parts).split('+').map(x => +x.trim()); if (parts.some(x => !Number.isInteger(x) || x < 1)) return toast(`Q${q}: enter marks like 10+10.`); qs.push({ q, parts: parts.map(mk => ({ marks: mk })) }) }
    mods.push({ module: String(m + 1), questions: qs, or: b.rule === 'per_module' })
  }
  const qm = {}; mods.forEach(m => m.questions.forEach(q => qm['Q' + q.q] = q.parts.reduce((a, x) => a + x.marks, 0)))
  s = await api(`/api/p/${s.id}/structure`, { modules: mods, pattern: { rule: b.rule, max_marks: b.max, duration: b.duration, question_marks: qm, per_module_n: 1, detected: false }, replace: true })
  s.paper.max_marks = b.max; s.paper.duration = b.duration; dirty(['paper'])
  toast('Structure created: ' + s.rows.length + ' slots.'); renderProject()
}

/* ------------------------------------------------------------- saving */
let pending = new Set()
function dirty(keys) {
  if(keys.includes('rows')&&['Approved','Finalized'].includes(s.paper.workflow)){
    s.paper.workflow='Under review';pending.add('paper')
  }
  keys.forEach(k => pending.add(k)); clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 700)
}
let saving = Promise.resolve()
function saveNow() {
  saving=saving.then(writePending)
  return saving
}
async function writePending() {
  clearTimeout(saveTimer)
  if (!s || !pending.size) return
  const keys = [...pending]; pending.clear()
  const body = {active_set:s.active_set||'A'}
  for (const k of keys) body[k] = k === 'statements' ? s.catalog.statements : k === 'matrix' ? s._matrix : s[k]
  try {
    const r = await api('/api/p/' + s.id, body, 'PUT')
    if (r.rows) mergeRows(r.rows)
    if (r.attempts) s.attempts = r.attempts
    if (r.analysis) s.analysis = r.analysis
  } catch (e) { keys.forEach(k => pending.add(k)); toast('Save failed: ' + e.message) }
}
async function flush() { await saving; if (pending.size) await saveNow() }
function mergeRows(rows) {
  if (rows.length !== s.rows.length) { s.rows = rows; return }
  rows.forEach((r, i) => { if ((r.rev || 0) > (s.rows[i].rev || 0)) s.rows[i] = r; else { s.rows[i].po = r.po; s.rows[i].group = r.group; s.rows[i].option = r.option } })
}
window.addEventListener('beforeunload', () => { if (pending.size) navigator.sendBeacon && saveNow() })

/* ------------------------------------------------------------- editor */
const languages = {gu: 'Gujarati', hi: 'Hindi'}
function languageCode() { return (s.paper.language || 'en').split('-')[0] }
function languageButton() {
  const code = languageCode()
  const label = languages[code] ? languages[code] + (s.paper.language.endsWith('-en') ? ' + English' : '') : 'English'
  return btn(label, 'languageDialog()', 'languages', '', 'title="Question paper language"')
}
function translation(item, field) {
  const entry = item[translationKey(field)]?.[languageCode()]
  return entry?.source === item[field] ? entry : null
}
function paperText(item, field, english) {
  const code = languageCode()
  if ((view !== 0 && !(view===1 && s.paper.translate_key)) || code === 'en' || !item[field]?.trim()) return english
  const text = translation(item, field)?.text.trim()
  const line = text ? `<div lang="${code}" style="white-space:pre-wrap;font-family:'Nirmala UI',sans-serif;line-height:1.5">${esc(text)}</div>` : '<div class=pending>[Translation pending]</div>'
  return line + (s.paper.language.endsWith('-en') ? english : '')
}
function languageItems() {
  return [[s.paper, 'instructions', 'Instructions'], ...s.rows.flatMap((r,i)=>[[r,'question',r.label],...(r.section && r.section!==s.rows[i-1]?.section?[[r,'section',r.label+' section']]:[]),...(r.prompt_title && r.group!==s.rows[i-1]?.group?[[r,'prompt_title',r.label+' heading']]:[]),...(s.paper.translate_key?(r.steps||[]).map((x,j)=>[x,'answer',r.label+' step '+(j+1)]):[])])]
    .filter(([item, field]) => item[field]?.trim())
}
function translationKey(field) { return ['section','prompt_title'].includes(field)?'translations_'+field:'translations' }
function setTranslation(i, text, reviewed) {
  const [item, field] = languageItems()[i]
  item[translationKey(field)] ??= {}
  item[translationKey(field)][languageCode()] = {source: item[field], text, reviewed}
  dirty([item === s.paper ? 'paper' : 'rows'])
  drawPreview()
}
function languageDialog() {
  const mode = s.paper.language || 'en', code = languageCode()
  const options = {en:'English', gu:'Gujarati · ગુજરાતી', 'gu-en':'Gujarati + English', hi:'Hindi · हिन्दी', 'hi-en':'Hindi + English'}
  const items = languageItems()
  modal(`<div class=stack><div class="row between"><h2>Question paper language</h2>${btn('Done','closeModal();renderProject()','check','blue')}</div>
    <select id=paperLanguage onchange="s.paper.language=this.value;dirty(['paper']);view=0;languageDialog();drawPreview()">${Object.entries(options).map(([k,v])=>`<option value="${k}" ${mode===k?'selected':''}>${v}</option>`).join('')}</select>
    <small>Choose a single language for a separate export, or a paired language for bilingual output.</small>
    ${code==='en'?'':`<label><input type=checkbox ${s.paper.translate_key?'checked':''} onchange="s.paper.translate_key=this.checked;dirty(['paper']);languageDialog()"> Translate answer key too</label><label>Subject terms · one English = translation per line<textarea onchange="(s.paper.glossary??={})['${code}']=this.value;dirty(['paper'])">${esc(s.paper.glossary?.[code])}</textarea></label>`}
    ${code === 'en' ? '' : `<div class="note warn">Check every translation for meaning, numbers and formulas before marking it reviewed. Local AI can make mistakes.</div>
    ${items.length ? btn('Translate missing text', 'translateMissing(this)', 'languages') : '<p>No text to translate yet.</p>'}
    <small id=translationProgress></small>
    ${items.map(([item,field,label],i) => {
      const entry = translation(item,field)
      return `<div class="card stack"><b>${esc(label)}</b><div style="white-space:pre-wrap">${esc(item[field])}</div>
      <textarea id=tr${i} lang="${code}" rows=3 placeholder="Enter ${languages[code]} translation" oninput="$('review${i}').checked=false;setTranslation(${i},this.value,false)">${esc(entry?.text)}</textarea>
      <label><input type=checkbox id=review${i} ${entry?.reviewed?'checked':''} onchange="setTranslation(${i},$('tr${i}').value,this.checked)"> Reviewed</label><small id=error${i}></small></div>`
    }).join('')}`}</div>`)
}
async function translateMissing(button) {
  const code = languageCode(), items = languageItems()
  button.disabled = true
  let failed = 0
  for (const [i, [item, field]] of items.entries()) {
    if (!button.isConnected) return
    const input = $('tr' + i)
    if (input.value.trim()) continue
    $('translationProgress').textContent = `Translating ${i+1} of ${items.length}…`
    $('error'+i).textContent = ''
    try {
      const result = await api('/api/translate', {source:item[field], code, glossary:s.paper.glossary?.[code]||''})
      if (!button.isConnected) return
      if (!input.value.trim()) {
        input.value = result.text
        input.dispatchEvent(new Event('input'))
      }
    } catch (e) {
      if (!button.isConnected) return
      $('error'+i).textContent = e.message
      failed++
    }
  }
  button.disabled = false
  $('translationProgress').textContent = failed ? `${failed} failed. Edit manually or retry.` : 'Ready for review.'
}
function genButtons() {
  const j = s.job
  const failed = s.rows.filter(r => r.status === 'failed').length
  if (j?.running) return `<div class=row style="min-width:340px"><div style="flex:1"><div class=bar><i style="width:${100 * j.done / j.total}%"></i><i class=f style="width:${100 * j.failed / j.total}%"></i></div><small>${j.done} completed · ${j.failed} failed · ${j.total - j.done - j.failed} remaining${j.current != null ? ' · ' + esc(s.rows[j.current]?.label) + ' ' + esc(STATUS[j.stage]?.[0] || '') : ''}</small></div>${btn('Cancel', 'cancelJob()', 'square')}</div>`
  return languageButton() + btn('Generate Entire Paper', "generate('all')", 'sparkles', 'blue') + (failed ? btn(`Retry ${failed} failed`, "generate('failed')", 'rotate-ccw') : '') + (j && !j.running ? btn('Generation log', 'showJobLog()', 'list') : '')
}
function showJobLog() { modal(`<h2>Generation log</h2><pre style="white-space:pre-wrap;font-size:11.5px">${esc((s.job?.log || []).join('\n'))}</pre>${btn('Close', 'closeModal()')}`) }
async function generate(mode, rows, answerOnly = false, replaceEdited = false, optionsOnly = false) {
  if (!s.template?.confirmed) return toast('Confirm the paper structure in the Template or Pattern step first.')
  const a = audit()
  if (mode === 'all' && a.issues.length && !confirm('The mark structure has issues:\n' + a.issues.join('\n') + '\n\nGenerate anyway?')) return
  await flush()
  if(pending.size)return toast('Save the question settings before generating.')
  if (mode==='all') {
    const pre = await api(projectPath('generation/preflight'))
    if (!pre.passages) return toast('No indexed textbook passages. Check Documents.')
    if (pre.academic.length && !confirm(pre.academic.map(x=>x.message).join('\n')+'\nContinue with eligible slots?'))return readiness()
    if (pre.weak.length && !confirm('Missing or weak coverage for '+pre.weak.join(', ')+'. Continue?')) return
  }
  try { s.job = await api(`/api/p/${s.id}/generate`, { mode, rows, answer_only: answerOnly, replace_edited: replaceEdited, options_only: optionsOnly }) } catch (e) { return toast(e.message) }
  for (const i of s.job.pending) s.rows[i].status = 'queued'
  renderProject(); watchJob()
}
async function cancelJob() { await api(`/api/p/${s.id}/job/cancel`, {}); toast('Stopping after the current question.') }
function watchJob() {
  clearTimeout(jobTimer)
  jobTimer = setTimeout(async () => {
    if (route !== 'project' || !s) return
    const r = await api(`/api/p/${s.id}/job`)
    s.job = r.job
    if ($('workbench')) $('workbench').innerHTML=projectTools()
    const changed = r.rows.filter(x => x.rev > (s.rows[x.i]?.rev || 0)).map(x => x.i)
    if (changed.length) { const rows = await api(`/api/p/${s.id}/rows?idx=` + changed.join(',')); for (const k in rows) if (s.rows[k] && (rows[k].rev || 0) > (s.rows[k].rev || 0)) s.rows[k] = rows[k] }
    if (step === 'editor') { const h = document.querySelector('#page > .row.between > .row'); if (h) h.innerHTML = genButtons(); icons(); if (changed.length) { if (changed.includes(cur)) renderLeft(); drawPreview() } }
    if (s.job?.running) watchJob()
    else { toast(`Generation finished: ${s.job.done} completed, ${s.job.failed} failed.`); if(['batch','resume'].includes(s.job.mode))return openProject(s.id,step); renderProject() }
  }, 1500)
}
function row() { return s.rows[cur] }
function renderEditor() {
  if (!s.rows?.length) { $('content').innerHTML = `<div class="card stack"><h2>No question slots</h2><p>Confirm the template or define the structure first.</p>${btn('Template', "setStep('template')")}${btn('Define structure', "setStep('pattern')")}</div>`; return }
  cur = Math.min(cur, s.rows.length - 1)
  $('content').innerHTML = `<div class=workspace>
   <section class=pane><div class=head><div class=tabs>${LTABS.map((t, i) => btn(t, `openEditorTab(${i})`, '', tab === i ? 'on' : '', `id=tab${i}`)).join('')}</div></div><div class=body id=left></div></section>
   <section class=pane id=prevpane><div class=head><select onchange="view=this.selectedIndex;drawPreview()">${VIEWS.map((v, i) => `<option ${i === view ? 'selected' : ''}>${v}</option>`).join('')}</select>
    ${btn('', 'zoomBy(-.1)', 'zoom-out', 'plain', 'title="Zoom out"')}<small id=zl style="width:38px;text-align:center"></small>${btn('', 'zoomBy(.1)', 'zoom-in', 'plain', 'title="Zoom in"')}${btn('', 'fit=true;zoom=0;drawPreview()', 'move-horizontal', 'plain', 'title="Fit to width"')}${btn('', 'fullscreen()', 'maximize', 'plain', 'title="Fullscreen"')}
    <div class=spacer></div>${btn('', 'pageBy(-1)', 'chevron-left', 'plain', 'title="Previous page"')}<small id=pgl></small>${btn('', 'pageBy(1)', 'chevron-right', 'plain', 'title="Next page"')}
    ${btn('PDF', 'downloadPdf()', 'download')}${btn('Word', 'downloadWord()', 'file-text')}</div>
    <div class=viewport id=vp onscroll="pageLabel()"></div></section></div>`
  renderLeft(); drawPreview()
}
function setTab(i) { tab = i; document.querySelectorAll('.tabs button').forEach((b, k) => b.classList.toggle('on', k === i)) }
function field(label, val, on, type = 'text', extra = '') { return `<label>${label}<input type="${type}" value="${esc(val ?? '')}" oninput="${on}" ${extra}></label>` }
function lineHeight(){return Math.max(1,Math.min(3,Number(s.layout.spacing)||1.19))}
function studentPreview(){
  view=0
  document.querySelector('#prevpane select').selectedIndex=0
  $('vp').scrollTop=0
}
function openEditorTab(i){
  if(i===1){studentPreview();drawPreview()}
  tab=i
  renderLeft()
  $('left').scrollTop=0
}
function renderLeft() {
  setTab(tab)
  const P = s.paper, L = s.layout, r = row()
  const upd = (o, k, d = 'paper') => `s.${o}.${k}=this.value;dirty(['${d}']);drawPreview()`
  let h = ''
  if (tab === 0) h = `<div class=stack><h2>Paper settings</h2><div class=grid>${field('University', P.university, upd('paper', 'university'))}${field('Examination heading', P.heading, upd('paper', 'heading'))}${field('Subject', P.subject, upd('paper', 'subject'))}${field('Subject code', P.code, upd('paper', 'code'))}${field('Semester', P.semester, upd('paper', 'semester'))}${field('Examination date', P.date, upd('paper', 'date'))}${field('Duration', P.duration, upd('paper', 'duration'))}${field('Maximum marks', P.max_marks, "s.paper.max_marks=+this.value;s.pattern.max_marks=+this.value;dirty(['paper','pattern']);drawPreview()", 'number')}</div><label>Instructions<textarea rows=4 oninput="${upd('paper', 'instructions')}">${esc(P.instructions)}</textarea></label>${auditBox()}</div>`
  if (tab === 1) h = `<div class=stack><h2>Header and footer</h2><label>Logo<input type=file accept="image/png,image/jpeg" onchange="loadLogo(this)"></label><div class=row>${L.logo ? `<img src="${L.logo}" style="max-height:50px;border:1px solid #ddd">` + btn('Remove logo', "s.layout.logo='';dirty(['layout']);renderLeft();drawPreview()", 'trash-2') : '<small>No logo. Upload one or drag a region on the template page and choose "Use as logo".</small>'}</div>
   ${field('Examination heading', P.heading, upd('paper', 'heading'))}
   <div class="grid g3"><label class="row chk-field"><input type=checkbox ${L.show_usn ? 'checked' : ''} onchange="s.layout.show_usn=this.checked;if(this.checked&&!usnCount())s.layout.usn_boxes=10;dirty(['layout']);renderLeft();drawPreview()"> Show USN boxes</label>${field('USN boxes', L.usn_boxes, "s.layout.usn_boxes=Math.max(1,Math.min(20,Math.trunc(+this.value)));dirty(['layout']);drawPreview()", 'number', 'min=1 max=20 step=1 onchange="this.value=s.layout.usn_boxes" '+(L.show_usn?'':'disabled'))}${field('Margins (mm)', L.margin_mm, "s.layout.margin_mm=+this.value;dirty(['layout']);drawPreview()", 'number')}
   <label>Font family<select onchange="s.layout.font_family=this.value;dirty(['layout']);drawPreview()">${['Times New Roman', 'Cambria', 'Georgia', 'Arial', 'Calibri'].map(f => `<option ${L.font_family === f ? 'selected' : ''}>${f}</option>`).join('')}</select></label>${field('Font size (pt)', L.font_size, "s.layout.font_size=+this.value;dirty(['layout']);drawPreview()", 'number', 'min=8 max=16 step=.5')}
   <label>Header alignment<select onchange="s.layout.align=this.value;dirty(['layout']);drawPreview()">${['left', 'center', 'right'].map(f => `<option ${L.align === f ? 'selected' : ''}>${f}</option>`).join('')}</select></label></div>
   <div class="grid g3">${(paperStyle()==='table'?['m', 'l', 'c']:[]).map((k, i) => field(['Marks', 'Bloom', 'Outcome'][i] + ' column label', L.columns?.[k]??k.toUpperCase(), `s.layout.columns??={};s.layout.columns.${k}=this.value;dirty(['layout']);drawPreview()`)).join('')}</div>
   ${field('Footer text', L.footer, upd('layout', 'footer', 'layout'))}${field('Page numbering ({n} and {total})', L.page_numbering, upd('layout', 'page_numbering', 'layout'))}</div>`
  if (tab === 1 || tab === 0) {
    const art = {...s.template?.artwork, panel:L.custom_panel || s.template?.artwork?.panel}
    h = `<div class=stack><label>Student paper layout<select onchange="studentPreview();s.layout.paper_style=this.value;dirty(['layout']);renderLeft();drawPreview()">
      <option value="original" ${paperStyle()==='original'?'selected':''}>Original template · artwork and numbering</option>
      <option value="traditional" ${paperStyle()==='traditional'?'selected':''}>Exam sheet · numbered questions</option>
      <option value="table" ${paperStyle()==='table'?'selected':''}>Table · marks, Bloom level and outcomes</option>
      </select></label>
      ${paperStyle()==='original' && art.panel ? `<label><input type=checkbox ${L.use_panel!==false?'checked':''} onchange="s.layout.use_panel=this.checked;dirty(['layout']);renderLeft();drawPreview()"> Original instructions, seat number and signature panel</label>` : ''}
      ${paperStyle()==='original' && art.banner ? `<label><input type=checkbox ${L.use_banner!==false?'checked':''} onchange="s.layout.use_banner=this.checked;dirty(['layout']);drawPreview()"> Original barcode and paper code (when the code matches)</label>` : ''}
      ${paperStyle()==='original'&&art.banner&&art.code!==P.code?'<small>Barcode hidden because the subject code differs from the scanned code.</small>':''}
      ${layoutOptions()}${h}</div>`
  }
  if (tab === 2) h = questionTab(r)
  if (tab === 3) h = schemeTab(r)
  if (tab === 4) h = outcomeTab(r)
  if (tab === 5) h = `<div class=stack><h2>${esc(r.label)} · reference passages</h2>${(r.refs || []).map(([src, t]) => `<div class=card style="margin:0"><b>${esc(src)}</b><p style="white-space:pre-wrap;color:var(--text-primary)">${esc(t)}</p></div>`).join('') || '<p>Passages appear after generation.</p>'}${r.original ? `<div class=card style="margin:0"><b>Template question (style example)</b><p>${esc(r.original)}</p></div>` : ''}</div>`
  $('left').innerHTML = h; icons()
  if (tab === 2 && $('qed')) $('qed').innerHTML = r.rich || esc(r.question).replace(/\n/g, '<br>')
}
function auditBox() { const a = audit(); return `<div class="note ${a.issues.length ? 'warn' : 'ok'}">Attempted marks <b>${a.total}</b>${a.mm ? ' of ' + a.mm : ''}${a.issues.length ? '<br>' + a.issues.map(esc).join('<br>') : ''}</div>` }
STATUS.reviewing = ['Examiner review', 'b-violet']
STATUS.answering = ['Writing answer', 'b-violet']
function statusBadge(r) { const [t, c] = STATUS[r.status || 'pending'] || [r.status, '']; return `<span class="badge ${c}">${t}</span>` }
function questionTab(r) {
  const mods = [...new Set(s.rows.map(x => x.module))]
  const qs = [...new Set(s.rows.map(x => x.q))]
  const parts = s.rows.map((x, i) => [x, i]).filter(([x]) => x.q === r.q)
  const tops = s.analysis?.[r.module]?.topics || []
  const pick = (list, val, fn) => `<select onchange="${fn}">${list.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(val) ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select>`
  const busy = ['queued', 'retrieving', 'generating','reviewing','answering'].includes(r.status)
  return `<div class=stack>
   <div class=qsel><label>Module${pick(mods.map(m => [m, 'Module ' + m]), r.module, "selectRow(s.rows.findIndex(x=>x.module===this.value))")}</label><label>Question${pick(qs.map(q => [q, 'Q' + q]), r.q, "selectRow(s.rows.findIndex(x=>x.q===this.value))")}</label><label>Subquestion${pick(parts.map(([x, i]) => [i, x.part ? '(' + x.part + ')' : 'whole']), cur, 'selectRow(+this.value)')}</label></div>
   <div class="row between"><div class=row><h2>${esc(r.label)}</h2>${statusBadge(r)}${r.figure ? '<span class="badge b-warn">Figure question</span>' : ''}</div><div class=row>${btn('', 'selectRow(cur-1)', 'chevron-left', 'plain')}<small>${cur + 1} / ${s.rows.length}</small>${btn('', 'selectRow(cur+1)', 'chevron-right', 'plain')}</div></div>
   ${btn('Generation evidence','showEvidence()','book-open')}
   ${r.status === 'failed' ? `<div class="note bad"><b>Generation failed.</b> ${esc(r.error)}</div>` : ''}
   ${(r.issues || []).length && r.status !== 'validated' ? `<div class="note warn">${r.issues.map(esc).join('<br>')}</div>` : ''}
   <label>Syllabus topic<input list=toplist value="${esc(r.topic)}" placeholder="Search topics in module ${esc(r.module)}" onchange="row().topic=this.value;row().manual_topic=true;dirty(['rows'])"><datalist id=toplist>${tops.map(t => `<option value="${esc(t)}">`).join('')}</datalist></label>
   <div class="grid g4">${field('Marks', r.marks, "setMarks(+this.value)", 'number', 'min=1')}<label>Bloom level${pick([['', '-'], ...['L1', 'L2', 'L3', 'L4', 'L5', 'L6'].map(x => [x, x])], r.bl, "row().bl=this.value;dirty(['rows']);drawPreview()")}</label><label>Difficulty${pick([['', '-'], ['Easy', 'Easy'], ['Medium', 'Medium'], ['Hard', 'Hard']], r.difficulty, "setDifficulty(this.value)")}</label><label>Type${pick(types.map(x => [x, x]), r.qtype, "changeKind(this.value)")}</label></div>
   ${questionOptions(r)}${r.qtype==='MCQ'?mcqEditor(r,pick):`<label>Question</label><div class=rte><div class=tb>${['bold', 'italic', 'underline', 'superscript', 'subscript'].map(c => btn('', `fmt('${c}')`, c, '', `title="${c}"`)).join('')}${btn('', "fmt('insertOrderedList')", 'list-ordered', '', 'title="Numbered list"')}</div><div contenteditable=true id=qed oninput="readQ()" onpaste="paste(event)"></div></div>`}
   <label>Formula (LaTeX)<input value="${esc(r.formula)}" placeholder="e.g. \\pi_{Sname}(\\sigma_{Rating>7}(SAILOR))" oninput="row().formula=this.value;dirty(['rows']);$('fx').innerHTML=tex(this.value);drawPreview()"></label><div id=fx>${tex(r.formula)}</div>
   <label>Student paper diagram (PNG/JPEG)<input type=file accept="image/png,image/jpeg" onchange="loadFig(this)"></label>${r.image ? `<div class=row><img src="${r.image}" style="max-height:80px;border:1px solid #ddd">${btn('Remove diagram', "row().image='';dirty(['rows']);renderLeft();drawPreview()", 'trash-2')}</div>` : ''}
   <div class=row>${btn(r.question ? 'Regenerate question' : 'Generate question', 'genOne(false)', 'sparkles', 'blue', busy || s.job?.running ? 'disabled' : '')}${btn('Generate answer for this question', 'genOne(true)', 'wand-2', '', r.qtype==='MCQ'||busy || s.job?.running || !r.question ? 'disabled' : '')}${btn('Mark validated', 'validateRow()', 'check-check', '', !r.question ? 'disabled' : '')}</div>
   ${answerTools(r)}${r.gen ? `<small>Generated by ${esc(r.gen.model)} in ${r.gen.ms} ms (${r.gen.tokens} tokens)</small>` : ''}
   ${r.original ? `<details><summary>Template question (style example only)</summary><p>${esc(r.original)}</p></details>` : ''}</div>`
}
function tex(t) { if (!t) return ''; try { return katex.renderToString(t, { throwOnError: true }) } catch (e) { return `<small class=muted>Formula error: ${esc(e.message)}</small>` } }
function selectRow(i) { if (i < 0 || i >= s.rows.length) return; cur = i; if (tab > 4 || tab < 2) tab = 2; renderLeft(); drawPreview(true) }
function setMarks(v) { const r = row(); if (!Number.isInteger(v) || v < 1) return; r.marks = v; if(r.qtype==="MCQ"&&r.steps?.length===1)r.steps[0].marks=v; if (r.steps?.length) r.status = 'review'; dirty(['rows']); drawPreview() }
function fmt(c) { $('qed').focus(); document.execCommand(c); readQ() }
function paste(ev) { ev.preventDefault(); document.execCommand('insertText', false, ev.clipboardData.getData('text/plain')) }
function readQ() { const r = row(); r.question = $('qed').innerText.trim(); r.rich = $('qed').innerHTML; r.edited = true; if (r.status === 'pending' && r.question) r.status = 'review'; dirty(['rows']); drawPreview() }
function loadImg(input, cb) { const f = input.files[0]; if (!f) return; if (f.size > 2.5e6) return toast('Choose an image up to 2.5 MB.'); const rd = new FileReader(); rd.onload = () => cb(rd.result); rd.readAsDataURL(f) }
function loadLogo(i) { loadImg(i, u => { s.layout.logo = u; dirty(['layout']); renderLeft(); drawPreview() }) }
function loadFig(i) { loadImg(i, u => { row().image = u; dirty(['rows']); renderLeft(); drawPreview() }) }
async function genOne(answer) {
  const r = row()
  if(!permitted())return
  if(answer&&r.qtype==='MCQ')return toast('Select the correct option in Questions or regenerate the entire MCQ.')
  if (!answer && (r.question || r.steps?.length) && !confirm('Replace the existing question and answer for ' + r.label + '?')) return
  if (answer && r.steps?.length && !confirm('Replace the existing marking scheme for ' + r.label + '?')) return
  await generate('rows', [cur], answer, !answer)
}
function validateRow() {
  const r = row(), st = r.steps || []
  const sum = st.reduce((a, x) => a + (+x.marks || 0), 0)
  if(r.qtype==='MCQ'&&!mcqReady(r))return toast('Complete all four options and choose the correct answer.')
  if (!r.question.trim()) return toast('Enter the question first.')
  if (!st.length) return toast('Add marking steps in the Marking Scheme tab, or generate the answer.')
  if (sum !== r.marks) return toast(`Marking steps total ${sum}; the question carries ${r.marks}. Adjust the step marks in the Marking Scheme tab.`)
  if (st.some(x => !x.answer.trim())) return toast('Every marking step needs an expected answer.')
  r.status = 'validated'; r.issues = []; dirty(['rows']); renderLeft(); toast(r.label + ' validated.')
}
function schemeTab(r) {
  if(r.qtype==='MCQ')return `<div class=stack><h2>${esc(r.label)} · ${esc(r.marks)} marks</h2>
    <div style="white-space:pre-wrap">${esc(r.question)}</div><strong>${choiceStatus(r)}</strong>
    <div>${esc(r.steps?.[0]?.explanation||'')}</div>${sourceLine(r.steps?.[0]||{})}
    ${btn('Edit choices and answer','openEditorTab(2)')}</div>`
  const st = r.steps ||= []
  const sum = st.reduce((a, x) => a + (+x.marks || 0), 0)
  return `<div class=stack><div class="row between"><h2>${esc(r.label)} · marking scheme</h2>${st.length ? `<span class="badge ${sum === r.marks ? 'b-ok' : 'b-warn'}">${sum} / ${r.marks} marks</span>` : '<span class=badge>No steps yet</span>'}</div>
  <p>${esc(r.question || 'No question yet.')}</p>
  <table class=tbl><tr><th style="width:36px">Step</th><th>Answer</th><th style="width:22%">Formula</th><th style="width:60px">Marks</th><th style="width:82px">Actions</th></tr>
  ${st.map((x, i) => `<tr><td>${i + 1}</td><td><textarea rows=3 oninput="row().steps[${i}].answer=this.value;stepEdit()">${esc(x.answer)}</textarea>${x.source ? `<small title="${esc(x.quote)}">${esc(x.source)} · support ${Math.round((x.support || 0) * 100)}%</small>` : ''}</td><td><textarea rows=2 oninput="row().steps[${i}].formula=this.value;stepEdit()">${esc(x.formula)}</textarea></td><td><input type=number min=1 value="${x.marks}" onchange="row().steps[${i}].marks=+this.value;stepEdit(true)"></td><td><div class=acts>${btn('', `moveStep(${i},-1)`, 'arrow-up', 'plain')}${btn('', `moveStep(${i},1)`, 'arrow-down', 'plain')}${btn('', `moveStep(${i},0)`, 'trash-2', 'plain danger')}</div></td></tr>`).join('')}
  <tr><td></td><td><b>Total</b></td><td></td><td><b>${sum}</b></td><td></td></tr></table>
  <div class=row>${btn('Add step', "row().steps.push({answer:'',formula:'',marks:1});stepEdit(true)", 'plus')}${btn('Generate answer', 'genOne(true)', 'wand-2', '', !r.question ? 'disabled' : '')}</div></div>`
}
function stepEdit(re) { const r = row(); if(r.answerDiagram?.summary)delete r.answerDiagram; if (r.status === 'validated') r.status = 'review'; dirty(['rows']); drawPreview(); if (re) renderLeft() }
function moveStep(i, d) { const st = row().steps; if (!d) { if (!confirm('Delete this step?')) return; st.splice(i, 1) } else if (st[i + d]) [st[i], st[i + d]] = [st[i + d], st[i]]; stepEdit(true) }
function outcomeTab(r) {
  const st = s.catalog?.statements || []
  const sel = (r.co || '').split(/[ ,]+/).filter(Boolean)
  return `<div class=stack><h2>${esc(r.label)} · outcome mapping</h2>${r.co_printed ? '<div class="note ok">CO code printed on the original paper is preserved.</div>' : r.co_suggested ? '<div class=note>Suggested automatically. Faculty can override.</div>' : ''}
  <div class=chips>${st.map(x => `<span class="chip ${sel.includes(x.code) ? 'on' : ''}" title="${esc(x.text)}" onclick="toggleCo('${x.code}')">${esc(x.code)}</span>`).join('') || '<p>No course outcomes found. Add them in the Outcomes step.</p>'}</div>
  <table class=tbl>${st.filter(x => sel.includes(x.code)).map(x => `<tr><td style="width:60px"><b>${esc(x.code)}</b></td><td>${esc(x.text)}</td></tr>`).join('')}</table>
  ${field('CO codes (override)', r.co, "row().co=this.value.toUpperCase();row().co_printed=false;row().co_suggested=false;dirty(['rows']);drawPreview()")}
  <div class=row>${btn('Suggest outcome', 'suggestCo()', 'sparkles')}</div><div id=cosug></div>
  <h3>Connected PO / PSO (approved matrix only)</h3>${!s.approved ? '<div class="note warn">The mapping matrix is not approved. Approve it in the Outcomes step to retrieve PO and PSO links.</div>' : (r.po || []).length ? `<div class=badges>${r.po.map(x => `<span class="badge b-blue">${esc(x.code)} · strength ${esc(x.strength)}</span>`).join('')}</div>` : '<p>No PO/PSO links for the selected CO in the approved matrix.</p>'}
  ${field('PO / PSO override (optional)', r.po_override || '', "row().po_override=this.value;dirty(['rows']);drawPreview()")}</div>`
}
function toggleCo(c) { const r = row(); const a = new Set((r.co || '').split(/[ ,]+/).filter(Boolean)); a.has(c) ? a.delete(c) : a.add(c); r.co = [...a].sort((x, y) => parseInt(x.slice(2)) - parseInt(y.slice(2))).join(', '); r.co_printed = false; dirty(['rows']); saveNow().then(() => { renderLeft(); drawPreview() }) }
async function suggestCo() {
  await flush()
  const a = await api(`/api/p/${s.id}/suggest_co/${cur}`, {})
  $('cosug').innerHTML = a.suggestions.length ? `<div class=note>${a.suggestions.map(x => `<span class=chip onclick="row().co='${x.code}';row().co_printed=false;dirty(['rows']);saveNow().then(()=>{renderLeft();drawPreview()})">${x.code} · score ${x.score}</span>`).join('')}<br><small>Based on the question, topic, Bloom level and outcome statements. Click to apply.</small></div>` : '<div class=note>No outcome statement overlaps this question. Choose manually.</div>'
}

/* ------------------------------------------------------------ preview */
function vars() { const L = s.layout; return `--pf:'${(L.font_family || 'Times New Roman').replace(/'/g, '')}';--ps:${+L.font_size || 12}pt;--pm:${+L.margin_mm || 15}mm;--qh-leading:${lineHeight()};--pa:${L.align || 'center'}` }
function paperStyle() {
  const style=s.layout.paper_style
  if ((!style || style==='exam') && (s.template?.artwork?.panel || s.layout.custom_panel)) return 'original'
  if(style==='exam')return 'traditional'
  return style || (s.rows.some(r => r.choice_kind) ? 'traditional' : 'table')
}
function usnCount() {
  return s.layout.show_usn ? Math.max(0, Math.min(20, Math.trunc(+s.layout.usn_boxes || 0))) : 0
}
function usnBoxes() {
  const count = usnCount()
  return count ? `<span class=usn>USN <span>${'<i></i>'.repeat(count)}</span></span>` : ''
}
function examHeader() {
  const p = s.paper, art = s.template?.artwork || {}
  const image = a => a ? `<img style="display:block;width:100%;max-width:none;max-height:none;height:auto;aspect-ratio:${a.width}/${a.height}" src="${esc(a.src)}">` : ''
  const banner = paperStyle()==='original' && art.banner && art.code === p.code && s.layout.use_banner !== false
  const version = p.version_label ? '<div class=hd><b>'+esc(p.version_label)+'</b></div>' : p.version_label==null && art.version && languageCode() === 'en' ? '<div class=hd><b>ENGLISH VERSION</b></div>' : ''
  return `<div class=hd>${banner ? image(art.banner) : esc(p.code)}
    ${headerLogo()}
    ${[p.university,p.college,p.heading,p.subject,p.semester&&!p.heading?.includes(p.semester)?p.semester:'',p.date,s.other_sets?'Set '+s.active_set:''].filter(Boolean).map(t=>`<div><b>${esc(t)}</b></div>`).join('')}</div>
    ${extraIdentity()}${usnCount() ? `<div class=usnrow>${usnBoxes()}</div>` : ''}
    <div class=tm><b>${p.duration ? 'Time: '+esc(p.duration) : ''}</b><b>Total Marks: ${esc(p.max_marks)}</b></div>
    ${s.layout.use_panel !== false && paperStyle()==='original' ? image(s.layout.custom_panel || art.panel) : ''}
    ${p.instructions ? `<div class=ins>${paperText(p,'instructions',esc(p.instructions))}</div>` : ''}${version}`
}
function examBlocks() {
  const totals = new Map(audit().out.map(x => [x.g,x.got]))
  const code = languageCode()
  return s.rows.map((r,i) => {
    const prev = s.rows[i-1], first = prev?.q !== r.q, newGroup = prev?.group !== r.group
    const title = newGroup && r.prompt_title ? paperText(r,'prompt_title',esc(r.prompt_title)) : ''
    const choice = newGroup && r.choice_kind === 'any' ? choiceHeading(r) : ''
    const label = [title,choice].filter(Boolean).join(' · ')
    const or = {gu:'અથવા',hi:'अथवा'}[code]
    const separator = r.after_or ? `<div style="text-align:center;font-weight:bold">${or ? or + (s.paper.language.endsWith('-en')?' / OR':'') : 'OR'}</div>` : ''
    const q = first ? esc(s.layout.prefix??'Q-')+esc(r.q)+'.' : ''
    const sub = r.part ? esc(r.part)+')' : ''
    const line = (num,part,body,marks) => `<div class=examline style="line-height:${lineHeight()}"><b>${num}</b><span>${part}</span><div>${body}</div><b>${s.layout.hide_marks?'':marks}</b></div>`
    return `<div class="examitem q ${i === cur ? 'cur' : ''}" data-i="${i}">${r.section&&r.section!==prev?.section?'<center><b>'+paperText(r,'section',esc(r.section))+'</b></center>':''}${separator}${label ? line(q,'','<b>'+label+'</b>',totals.get(r.group) ?? '') : ''}${line(label?'':q,sub,qtext(r),r.prompt_title || r.choice_kind === 'any' ? '' : r.marks)}</div>`
  })
}
function header() {
  if (view === 0 && paperStyle() !== 'table') return examHeader()
  const P = s.paper, L = s.layout
  const usn = usnBoxes() || '<span></span>'
  return `<div class=hd>${headerLogo()}</div>${s.other_sets?'<b>Set '+esc(s.active_set)+'</b>':''}${extraIdentity()}<div class=usnrow>${usn}<b>${esc(P.code)}</b></div>
  <div class=hd>${P.college?'<div>'+esc(P.college)+'</div>':''}${P.university ? `<div class=h1>${esc(P.university)}</div>` : ''}${P.heading ? `<div class=h1>${esc(P.heading)}</div>` : ''}${P.subject ? `<div class=h2>${esc(P.subject)}</div>` : ''}${P.semester && !(P.heading || '').toLowerCase().includes((P.semester || '').toLowerCase()) ? `<div>${esc(P.semester)}</div>` : ''}${[P.date,P.version_label].filter(Boolean).map(x=>`<div>${esc(x)}</div>`).join('')}</div>
  <div class=tm><b>Time: ${esc(P.duration)}</b><b>Max. Marks: ${esc(P.max_marks ?? '')}</b></div>${P.instructions ? `<div class=ins>Note: ${paperText(P,'instructions',esc(P.instructions))}</div>` : ''}`
}
function qtext(r) {
  if (!r.question) return `<span class=pending>${r.status === 'failed' ? '[Generation failed]' : ['queued', 'retrieving', 'generating'].includes(r.status) ? '[' + STATUS[r.status][0] + '...]' : r.figure ? '[Figure question - enter manually]' : '[Question pending]'}</span>`
  const body = r.rich && !/<(?!\/?(b|i|u|sup|sub|div|br|strong|em|ol|ul|li|span)\b)/i.test(r.rich) ? r.rich : esc(r.question).replace(/\n/g, '<br>')
  return paperText(r, 'question', body) + (r.formula ? `<div>${tex(r.formula)}</div>` : '') + (r.image ? `<img class=fig src="${r.image}">` : '')
}
function choiceHeading(r) {
  const n = s.attempts?.[r.group] || 1
  const size = groups().get(r.group)?.size || 1
  if (size <= 1 || !['any','set'].includes(r.choice_kind)) return ''
  const sets = r.choice_kind === 'set' && [...groups().get(r.group).values()].some(xs => xs.length > 1)
  const en = `Answer ${n} of ${size} ${sets ? 'complete sets' : 'questions'}`
  const code = view === 0 || (view===1 && s.paper.translate_key) ? languageCode() : 'en'
  if (code === 'en') return en
  const local = code === 'gu' ? `${size} ${sets ? 'સેટ' : 'પ્રશ્નો'}માંથી ${n}ના જવાબ આપો` : `${size} ${sets ? 'सेट' : 'प्रश्नों'} में से ${n} के उत्तर दें`
  return local + (s.paper.language.endsWith('-en') ? ' / ' + en : '')
}
function blocks() {
  if (view === 0 && paperStyle() !== 'table') return examBlocks()
  const v = VKEY[view], C = s.layout.columns || { m: 'M', l: 'L', c: 'C' }
  const out = []
  if (v === 'mapping') {
    const st = s.catalog?.statements || [], m = mappingTable()
    out.push(`<div class=doc-title>COURSE OUTCOMES</div><table class=qt>${st.map(x => `<tr><td style="width:12%"><b>${esc(x.code)}</b></td><td>${esc(x.text)}</td></tr>`).join('')}</table>`)
    if (m) out.push(`<div class=doc-title>CO-PO-PSO MAPPING ${s.approved ? '' : '(NOT APPROVED)'}</div><table class="qt grid"><tr><th>CO</th>${m.columns.map(c => `<th>${esc(c)}</th>`).join('')}</tr>${m.rows.map(r => `<tr><td><b>${esc(r.co)}</b></td>${m.columns.map(c => `<td>${esc(r.values[c] || '-')}</td>`).join('')}</tr>`).join('')}</table>`)
    out.push(`<div class=doc-title>QUESTION-WISE MAPPING</div><table class=qt><tr><th style="width:14%">Question</th><th style="width:9%">Marks</th><th style="width:9%">Bloom</th><th style="width:16%">CO</th><th>PO / PSO (strength)</th></tr>${s.rows.map((r, i) => `<tr class="q ${i === cur ? 'cur' : ''}" data-i=${i}><td>${esc(r.label)}</td>${academicColumns().map(x=>'<td class=c>'+esc(x[2](r))+'</td>').join('')}<td>${esc(r.po_override || (r.po || []).map(x => x.code + '(' + x.strength + ')').join(', '))}</td></tr>`).join('')}</table>`)
    return out
  }
  if (v === 'refs') { s.rows.forEach((r, i) => out.push(`<table class=qt><tr class="q ${i === cur ? 'cur' : ''}" data-i=${i}><td><b>${esc(r.label)}</b> · ${esc(r.topic)}${(r.refs || []).slice(0, 3).map(([a, t]) => `<div class=ref><b>${esc(a)}</b> ${esc(t.slice(0, 700))}</div>`).join('') || '<div class=pending>No sources yet</div>'}</td></tr></table>`)); return out }
  if (v === 'scheme') {
    s.rows.forEach((r, i) => { const st = r.steps || []; out.push(`<table class=qt><tr class="q ${i === cur ? 'cur' : ''}" data-i=${i}><td colspan=3><b>${esc(r.label)}</b> (${r.marks} marks, ${esc(r.bl)}, ${esc(r.co)}) ${qtext(r)}</td></tr><tr><th style="width:8%">Step</th><th>Expected answer</th><th style="width:10%">Marks</th></tr>${st.map((x, k) => `<tr><td class=c>${k + 1}</td><td>${esc(x.answer)}${x.formula ? tex(x.formula) : ''}</td><td class=c>${x.marks}</td></tr>`).join('') || '<tr><td colspan=3 class=pending>No marking steps yet</td></tr>'}${st.length ? `<tr><td></td><td><b>Total</b></td><td class=c><b>${st.reduce((a, x) => a + (+x.marks || 0), 0)}</b></td></tr>` : ''}</table>`) })
    return out
  }
  const cols = `<colgroup><col style="width:7%"><col style="width:5%"><col>${academicColumns().map(()=>'<col style="width:8%">').join('')}</colgroup>`
  out.push({ thead: `<tr><th colspan=2>Q.No</th><th>${v === 'key' ? 'Question and model answer' : ''}</th>${academicColumns().map(x=>'<th>'+esc(x[1])+'</th>').join('')}</tr>`, cols })
  let pm = null, pq = null
  s.rows.forEach((r, i) => {
    let pre = ''
    for (const [field,boundary] of [['section','section'],['prompt_title','group']]) {
      if (r[field] && r[boundary]!==s.rows[i-1]?.[boundary]) pre += `<tr class=mod><td colspan=${3+academicColumns().length}>${paperText(r,field,esc(r[field]))}</td></tr>`
    }
    const heading = r.group !== s.rows[i-1]?.group && choiceHeading(r)
    if (heading) pre += `<tr class=mod><td colspan=${3+academicColumns().length}>${esc(r.group)} · ${esc(heading)}</td></tr>`
    if (!r.choice_kind && !r.module_inferred && r.module && r.module !== pm) pre += `<tr class=mod><td colspan=${3+academicColumns().length}>Module - ${esc(r.module)}</td></tr>`
    else if (r.after_or && (r.choice_kind || r.q !== pq)) {
      const or = (view === 0 || (view===1 && s.paper.translate_key)) && ({gu:'અથવા',hi:'अथवा'})[languageCode()]
      pre += `<tr class=or><td colspan=${3+academicColumns().length}>${or ? or + (s.paper.language.endsWith('-en') ? ' / OR' : '') : 'OR'}</td></tr>`
    }
    const ans = v === 'key' ? (r.steps || []).map((x, k) => `<div class=step>${r.qtype==='MCQ'?'Correct answer:':(k+1)+'.'} ${paperText(x,'answer',esc(x.answer))} ${x.formula ? tex(x.formula) : ''} <b>[${x.marks}]</b>${r.qtype==='MCQ'&&x.explanation?'<div>'+esc(x.explanation)+'</div>':''}${sourceLine(x)}</div>`).join('') || '<div class="step pending">Answer pending</div>' : ''
    out.push({ tr: pre + `<tr class="q ${i === cur ? 'cur' : ''}" data-i=${i}><td>${r.q !== pq ? esc(s.layout.prefix??'Q.') + esc(r.q) : ''}</td><td class=c>${r.part ? esc(r.part) + '.' : ''}</td><td>${qtext(r)}${ans}${v==='key'?keyFigure(r):''}</td>${academicColumns().map(x=>'<td class=c>'+esc(x[2](r))+'</td>').join('')}</tr>` })
    pm = r.module; pq = r.q
  })
  return out
}
function paginate() {
  const bl = blocks(), pages = []
  const meas = document.createElement('div'); meas.className = 'paper'; meas.style.cssText = vars() + ';position:absolute;left:-9999px;top:0;visibility:hidden'
  meas.innerHTML = '<div class=inner></div>'; document.body.append(meas)
  const inner = meas.firstChild, limit = inner.clientHeight
  const tableBlocks = !!bl[0]?.thead
  const head = view === 0 || view === 1 ? header() + (view === 1 ? '<div class=doc-title>ANSWER KEY - FACULTY ONLY</div>' : '') : header() + `<div class=doc-title>${VIEWS[view].toUpperCase()} - FACULTY ONLY</div>`
  if (tableBlocks) {
    const { thead, cols } = bl.shift()
    let curRows = [], first = true
    const html = rows => (first ? head : '') + `<table class=qt>${cols}${thead}${rows.join('')}</table>`
    for (const b of bl) {
      inner.innerHTML = html([...curRows, b.tr])
      if ((inner.scrollHeight > limit || forceBreak(b.tr)) && curRows.length) { pages.push(html(curRows)); first = false; curRows = [b.tr] } else curRows.push(b.tr)
    }
    pages.push(html(curRows))
  } else {
    let acc = head
    for (const b of bl) { inner.innerHTML = acc + b; if ((inner.scrollHeight > limit || forceBreak(b)) && acc !== head) { pages.push(acc); acc = b } else acc += b }
    pages.push(acc)
  }
  function forceBreak(html){return s.rows[html.match(/data-i="(\d+)"/)?.[1]]?.page_break}
  const overflow=pages.some(content=>{inner.innerHTML=content;return inner.scrollHeight>limit+1||inner.scrollWidth>inner.clientWidth+1})
  meas.remove()
  if(overflow)toast('Page overflow detected. Reduce font size or split the question.')
  return pages
}
function footerText(n, t) { const L = s.layout; return esc((n<t && L.continuation ? L.continuation+'  ':'')+(L.footer || '')) + (L.page_numbering ? '  ' + esc(L.page_numbering).replace('{n}', n).replace('{total}', t) : '') }
let pageEls = []
function drawPreview(scrollTo) {
  const vp = $('vp'); if (!vp) return
  const pages = paginate()
  const w = vp.clientWidth - 32
  const z = fit || !zoom ? Math.min(1.6, w / 794) : zoom
  if (fit || !zoom) zoom = z
  $('zl').textContent = Math.round(z * 100) + '%'
  vp.innerHTML = pages.map((p, i) => `<div class=paper style="${vars()};zoom:${z}"><div class=inner>${p}</div><div class=foot>${footerText(i + 1, pages.length)}</div></div>`).join('')
  pageEls = [...vp.querySelectorAll('.paper')]
  vp.querySelectorAll('.q[data-i]').forEach(tr => tr.onclick = () => { cur = +tr.dataset.i; if (tab < 2 || tab > 5) tab = 2; renderLeft(); vp.querySelectorAll('.q.cur').forEach(x => x.classList.remove('cur')); tr.classList.add('cur') })
  if (scrollTo) { const t = vp.querySelector(`.q[data-i="${cur}"]`); if (t) t.scrollIntoView({ block: 'center' }) }
  pageLabel()
}
function pageLabel() { const vp = $('vp'); if (!vp || !pageEls.length) return; const top = vp.scrollTop + 40; let n = 0; pageEls.forEach((p, i) => { if (p.offsetTop <= top) n = i }); $('pgl').textContent = (n + 1) + ' / ' + pageEls.length; vp._page = n }
function pageBy(d) { const vp = $('vp'); const n = Math.max(0, Math.min(pageEls.length - 1, (vp._page || 0) + d)); pageEls[n]?.scrollIntoView({ block: 'start' }) }
function zoomBy(d) { fit = false; zoom = Math.max(.3, Math.min(2.5, (zoom || 1) + d)); drawPreview() }
function fullscreen() { const vp = $('vp'); vp.classList.toggle('full'); let b = document.querySelector('.fsclose'); if (vp.classList.contains('full')) { b = document.createElement('button'); b.className = 'fsclose blue'; b.textContent = 'Exit fullscreen'; b.onclick = fullscreen; document.body.append(b) } else b?.remove(); fit = true; drawPreview() }
async function downloadPdf(draft = false) {
  await flush()
  const pages = paginate()
  const html = pages.map((p, i) => `<div class=paper style="${vars()}"><div class=inner>${p}</div><div class=foot>${footerText(i + 1, pages.length)}</div></div>`).join('')
  toast('Rendering PDF...', true)
  try { saveBlob(await api(`/api/p/${s.id}/export/pdf`, { html, view: VKEY[view], draft }), (s.paper.code || 'paper') + (s.other_sets?'_Set'+s.active_set:'') + '_' + (s.paper.language||'en') + '_' + VKEY[view] + '.pdf'); toast('PDF downloaded.') }
  catch (e) { if (/Resolve before export/.test(e.message) && confirm(e.message + '\n\nDownload a DRAFT copy anyway?')) return downloadPdf(true); toast(e.message) }
}
async function downloadWord(draft = false) {
  await flush()
  try { saveBlob(await api(`/api/p/${s.id}/export/docx?view=${VKEY[view]}&draft=${draft}`), (s.paper.code || 'paper') + (s.other_sets?'_Set'+s.active_set:'') + '_' + (s.paper.language||'en') + '_' + VKEY[view] + '.docx'); toast('Word document downloaded.') }
  catch (e) { if (/Resolve before export/.test(e.message) && confirm(e.message + '\n\nDownload a DRAFT copy anyway?')) return downloadWord(true); toast(e.message) }
}
window.addEventListener('resize', () => { if (step === 'editor' && fit) drawPreview() })
document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('vp')?.classList.contains('full')) fullscreen() })

refreshHealth(); render()
