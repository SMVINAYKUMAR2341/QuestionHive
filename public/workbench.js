'use strict'
function layoutOptions(){
  const l=s.layout
  const check=(k,label)=>`<label><input type=checkbox ${l[k]?'checked':''} onchange="s.layout.${k}=this.checked;dirty(['layout']);drawPreview()"> ${label}</label>`
  const setting=(k,label,value,type='text')=>field(label,l[k]??value,`s.layout.${k}=this.value;dirty(['layout']);drawPreview()`,type,type==='number'?(k==='spacing'?'min=1 max=3 step=0.05':k==='logo_width'?'min=8 max=80':'min=0 max=20 step=1'):'')
  return `<details open><summary>Student details, signatures and formatting</summary><div class="grid g3">
    ${field('College',s.paper.college,"s.paper.college=this.value;dirty(['paper']);drawPreview()")}
    ${setting('logo_width','Logo width (8–80 mm)',30,'number')}
    <label>Logo position<select onchange="s.layout.logo_align=this.value;dirty(['layout']);drawPreview()">${['center','left','right'].map(x=>`<option ${l.logo_align===x?'selected':''}>${x}</option>`).join('')}</select></label>
    <div style="grid-column:1/-1">Drag into print order<div class=row>${identityOrder().map((x,i)=>`<button draggable=true ondragstart="event.dataTransfer.setData('text/plain','${i}')" ondragover="event.preventDefault()" ondrop="moveIdentifier(event,${i})">↕ ${x}</button>`).join('')}</div></div>
    ${field('Language heading',s.paper.version_label,"s.paper.version_label=this.value;dirty(['paper']);drawPreview()")}
    ${['Seat','Roll','Registration'].map(k=>setting(k.toLowerCase(),k+' boxes (0 hides)',0,'number')).join('')}
    ${check('student_sign','Student signature')}${check('invigilator','Invigilator signature')}
    ${setting('prefix','Question prefix','Q-')}${setting('spacing','Line spacing',1.19,'number')}${setting('continuation','Continuation label','')}
    ${check('hide_marks','Hide marks column')}${paperStyle()==='table'?` ${check('hide_bl','Hide Bloom column')}${check('hide_co','Hide CO column')}${check('show_po','Show PO')}${check('show_pso','Show PSO')}`:''}
  </div><small>${paperStyle()==='original'&&l.use_panel!==false&&(l.custom_panel||s.template?.artwork?.panel)?'The scanned panel includes fixed text and boxes. Turn it off above to remove them.':''} ${paperStyle()!=='table'?'Choose Table to configure Bloom and outcome columns.':''}</small></details>`
}
function headerLogo(){
  const l=s.layout
  if(!l.logo)return ''
  const side=['left','center','right'].includes(l.logo_align)?l.logo_align:'center'
  const size='width:'+Math.max(8,Math.min(80,+l.logo_width||30))+'mm;max-height:none'
  return `<div style="text-align:${side}"><img style="${size}" src="${esc(l.logo)}"></div>`
}
function identityOrder(){
  const keys=['Seat','Roll','Registration']
  return [...new Set([...(s.layout.identity_order||[]),...keys])].filter(x=>keys.includes(x))
}
function moveIdentifier(event,i){
  event.preventDefault()
  const order=identityOrder(),from=Number(event.dataTransfer.getData('text/plain'))
  if(!order[from])return
  order.splice(i,0,order.splice(from,1)[0]);s.layout.identity_order=order
  dirty(['layout']);renderLeft();drawPreview()
  document.querySelectorAll('#left details').forEach(d=>{if(d.querySelector('[draggable]'))d.open=true})
}
function extraIdentity(){
  const l=s.layout
  const boxes=identityOrder().map(k=>{
    const n=Math.min(20,Math.max(0,Math.floor(+l[k.toLowerCase()]||0)))
    return n?`<div class=usnrow><span class=usn>${k} No. <span>${'<i></i>'.repeat(n)}</span></span></div>`:''
  }).join('')
  const signs=[l.student_sign?'Student':'',l.invigilator?'Invigilator':''].filter(Boolean)
  return boxes+(signs.length?`<div class=tm>${signs.map(x=>x+' signature ______________').join('<span></span>')}</div>`:'')
}
function academicColumns(){
  const l=s.layout,c=l.columns||{}
  const po=(r,k)=>(r.po||[]).map(x=>x.code).filter(x=>x?.startsWith(k)).join(', ')
  return [[!l.hide_marks,c.m||'M',r=>r.marks],[!l.hide_bl,c.l||'L',r=>r.bl],[!l.hide_co,c.c||'C',r=>r.co],[l.show_po,'PO',r=>po(r,'PO')],[l.show_pso,'PSO',r=>po(r,'PSO')]].filter(x=>x[0])
}
const types = ['Theory','Situation-based','MCQ','Numerical','Programming','Grammar','Problem / query','Case study','Derivation','Short answer','Fill in the blank','True or false','Matching','Essay','Dialogue','Short note','Language exercise','Practical task','Observation','Result','Viva']
const projectPath = path => '/api/p/'+s.id+'/'+path
const action = (label,fn) => btn(label,fn)
const doneButton = () => action('Close','closeModal()')
let libraryEntries=[], draftPattern, editingTemplate
function projectTools() {
  const j=s.job
  if(j?.running) {
    const elapsed=Math.round(Date.now()/1000-j.started_at), n=j.done+j.failed
    return `<div class=note>${action('Agent activity','agentPanel()')} Set ${esc(j.set||s.active_set||'A')} · ${esc(s.rows[j.current]?.label)} · ${esc(j.stage)} · ${n}/${j.total} · ${elapsed}s elapsed · ${n?Math.round(elapsed*(j.total-n)/n)+'s remaining':'Estimating'} · ${esc(s.rows[j.current]?.topic)} · ${esc(health?.gpu?.name||'Local AI')}</div>`
  }
  return `<div class=row style="margin-bottom:12px">
    ${action('Structure builder','openBuilder()')}${action('Template library','openLibrary()')}
    ${action('AI pattern review','inspectPattern()')}${action('Preflight','readiness()')}
    ${action('Quality report','qualityReport()')}${btn('Faculty tools','faculty()','layers','blue')}
    ${s.rows?.length ? ['A','B','C'].map(k=>btn('Set '+k,`switchSet('${k}')`,'',k===(s.active_set||'A')?'blue':'')).join('') : ''}
    ${[s.rows||[],...Object.values(s.other_sets||{})].some(rows=>rows.some(x=>x.pending_task))?action('Resume unfinished','resumeTasks()'):''}</div>`
}
async function saved() {
  await flush()
  if(pending.size) throw Error('Save changes before continuing.')
}
async function switchSet(set) {
  if(set===(s.active_set||'A')) return
  await saved()
  if(!s.other_sets?.[set] && !confirm('Create Set '+set+' using these topics and marks? Generate questions from its Editor.')) return
  s=await api(projectPath('sets'),{set})
  cur=0; tab=2; step='editor'; renderProject()
}
async function resumeTasks(){
  await saved()
  s.job=await api(projectPath('generation/resume'),{})
  step='editor';renderProject();watchJob()
}
async function readiness(){
  await saved()
  const r=await api(projectPath('generation/preflight'))
  panel('Generation readiness',`<p>${r.passages} indexed passages</p><p>${esc(r.errors.join(' · ')||'Structure checks passed')}</p>
    <p>Weak or missing references — ${esc(r.weak.join(', ')||'None')}</p>
    ${r.academic.map(x=>`<div class=row>${esc(x.message)} ${action('Review',`reviewSlot(${x.index})`)}</div>`).join('')}`)
}
function reviewSlot(i){closeModal();cur=i;tab=4;step='editor';renderProject()}
async function inspectPattern(){
  toast('Reviewing extracted lines with local AI…')
  const r=await api(projectPath('pattern/analyze'),{})
  modal(`<h2>Pattern suggestions</h2><p>Check each suggestion against the source. Apply edits in Structure builder.</p>${r.warnings.map(esc).join('<br>')}${r.suggestions.map(x=>`<blockquote>${esc(x.quote)}</blockquote><p>${esc(x.rule)}</p>`).join('')||'<p>No verifiable suggestions.</p>'}${doneButton()}`)
}
async function qualityReport(){
  await saved()
  const r=await api(projectPath('quality'))
  modal(`<div class=stack><div class="row between"><h2>Quality report · Set ${s.active_set||'A'}</h2>${doneButton()}</div>
    <b>${r.audit.total} attempted marks · ${r.covered} of ${r.topics} topics covered</b>
    ${r.audit.issues.concat(r.warnings).map(x=>`<div class="note warn">${esc(x.text||x)}</div>`).join('')}
    <details><summary>Uncovered topics</summary>${r.uncovered.map(esc).join('<br>')}</details>
    <small>Distribution counts offered marks including alternatives. Status counts slots.</small>
    ${Object.entries(r.distribution).map(([k,v])=>`<b>${esc(k)}</b><div>${Object.entries(v).map(([key,n])=>`${esc(key)} — ${n}`).join(' · ')}</div>`).join('')}
    <details><summary>Evidence and mappings</summary>${s.rows.map(x=>`<p>${esc(x.label)} · ${esc(x.co)} · ${(x.po||[]).map(y=>esc(y.code)).join(', ')}<br>${(x.refs||[]).map(([a,t])=>esc(a+' — '+t.slice(0,150))).join('<br>')}</p>`).join('')}</details></div>`)
}
async function openLibrary(){
  libraryEntries=await api('/api/templates')
  modal(`<div class=stack><div class="row between"><h2>Template library</h2>${doneButton()}</div>
    ${action('New blank pattern','openBuilder(-1)')}
    ${libraryEntries.map((t,i)=>`<div class="card stack"><b>${esc(t.name)} · v${t.version}</b>
    <small>${esc(t.university)} · ${esc(t.course)} · ${t.pattern.rows.length} slots · ${esc(t.pattern.maximum)} marks</small>
    <div class=row>${action('Preview / edit',`openBuilder(${i})`)}${action('Duplicate',`openBuilder(${i},true)`)}${action('Delete version',`deleteVersion(${i})`)}</div></div>`).join('')||'<p>Save an approved structure from the builder to reuse it here.</p>'}</div>`)
}
async function deleteVersion(i){
  const t=libraryEntries[i]
  if(!confirm('Delete this version from the library?')) return
  await api('/api/templates/'+encodeURIComponent(t.id)+'/'+t.version,undefined,'DELETE')
  openLibrary()
}
async function openBuilder(i,copy=false){
  await saved()
  const entry=libraryEntries[i]
  editingTemplate=entry&&!copy?entry.id:null
  draftPattern=entry?structuredClone(entry.pattern):await api(projectPath('pattern'))
  if(i===-1){draftPattern.rows=[];draftPattern.attempts={}}
  if(!draftPattern.rows.length) draftPattern.layout.paper_style='traditional'
  draftPattern.name=entry?.name||s.paper.heading||s.title
  draftPattern.course=entry?.course||s.paper.subject||s.title
  draftPattern.university=entry?.university||s.paper.university||''
  builder()
}
function addBlock(){
  const b=draftPattern, section=$('newSection').value.trim(), count=+$('offered').value, n=+$('attempt').value, mark=+$('each').value
  const mode=$('kind').value, type=$('newType').value
  if(![count,n,mark].every(x=>Number.isInteger(x)&&x>0)||count>100||n>count)return toast('Check the number offered, attempted and marks.')
  if(mode==='or'&&n!==1)return toast('An OR group requires one alternative.')
  const q=String(Math.max(0,...b.rows.map(x=>parseInt(x.q)||0))+1),g='Q'+q
  b.attempts[g]=mode==='all'?1:n
  for(let i=0;i<count;i++) b.rows.push({q,part:count===1?'':String(i+1),marks:mark,group:g,section,
    option:mode==='all'?g:g+'.'+(i+1),choice_kind:mode==='choose'?'any':'set',after_or:mode==='or'&&i>0,
    qtype:type,module:'',prompt_title:mode==='all'?'Answer all questions.':''})
  builder()
}
function moveSlot(i,d){
  const rows=draftPattern.rows
  if(d&& !rows[i+d])return
  const [r]=rows.splice(i,1)
  if(d)rows.splice(i+d,0,r)
  builder()
}
function builder(){
  const b=draftPattern
  const meta=(k,title)=>`<label>${title}<input value="${esc(b[k])}" onchange="draftPattern.${k}=this.value"></label>`
  const options=type=>types.map(t=>`<option ${t===type?'selected':''}>${t}</option>`).join('')
  modal(`<div class=stack id=blueprint><div class="row between"><h2>Structure builder</h2>${doneButton()}</div>
  <div class="grid g3">${meta('name','Examination')}${meta('university','University')}${meta('course','Course')}
  <label>Maximum marks<input type=number min=1 value="${esc(b.maximum)}" onchange="draftPattern.maximum=+this.value"></label>${meta('duration','Duration')}</div>
  <div class="card stack"><b>Add question or section</b><div class="grid g4"><label>Section<input id=newSection placeholder="Part A"></label>
  <label>Type<select id=newType>${options()}</select></label><label>Rule<select id=kind><option value=all>All parts</option><option value=choose>Any N</option><option value=or>OR</option></select></label>
  <label>Offered<input id=offered type=number value=1></label><label>Attempt<input id=attempt type=number value=1></label><label>Marks each<input id=each type=number value=1></label>${action('Add','addBlock()')}</div></div>
  <small>Rows with the same group and option are answered together. Give alternatives distinct options in the same group.</small>
  <div style="overflow:auto;max-height:38vh"><table class=tbl><tr>${['Q','Part','Section','Group','Option','Attempt','Marks','Type','OR','Order'].map(t=>`<th>${t}</th>`).join('')}</tr>
  ${b.rows.map((r,i)=>{
    const ref='draftPattern.rows['+i+']'
    const cell=k=>`<td><input style="width:${['q','part','marks'].includes(k)?55:100}px" value="${esc(r[k])}" onchange="${ref}.${k}=${k==='marks'?'+':''}this.value"></td>`
    return `<tr draggable=true ondragstart="event.dataTransfer.setData('text/plain','${i}')" ondragover="event.preventDefault()" ondrop="dropSlot(event,${i})">${['q','part','section','group','option'].map(cell).join('')}
    <td><input type=number style="width:56px" value="${esc(b.attempts[r.group]??1)}" onchange="draftPattern.attempts[${ref}.group]=+this.value;builder()"></td>
    ${cell('marks')}<td><select style="width:130px" onchange="${ref}.qtype=this.value">${options(r.qtype)}</select></td>
    <td><input type=checkbox ${r.after_or?'checked':''} onchange="${ref}.after_or=this.checked"></td>
    <td><div class=row>${[[-1,'↑'],[1,'↓'],[0,'×']].map(([d,t])=>action(t,`moveSlot(${i},${d})`)).join('')}</div></td></tr>`
  }).join('')}</table></div><div id=checks></div>
  <div class=row>${action('Validate','validateDraft()')}${action('Save version','saveVersion()')}${btn('Apply to paper','applyDraft()','check','blue')}</div></div>`)
  $('blueprint').parentElement.style.maxWidth='1100px'
}
async function validateDraft(){
  const b=draftPattern
  b.attempts=Object.fromEntries(b.rows.map(r=>[r.group,b.attempts[r.group]??1]))
  const a=await api(projectPath('pattern/validate'),b)
  $('checks').textContent=a.total+' attempted marks. '+a.issues.map(x=>x.text).join(' ')
  return !a.issues.length
}
async function saveVersion(){
  if(!await validateDraft())return
  const {name,course,university,...pattern}=draftPattern
  const t=await api('/api/templates',{id:editingTemplate,name,course,university,pattern})
  editingTemplate=t.id;toast('Saved version '+t.version)
}
async function applyDraft(){
  if(!await validateDraft())return
  if(s.rows.length&&!confirm('Replace the current slots, drafted questions and answers with this structure?'))return
  s=await api(projectPath('pattern/apply'),{pattern:draftPattern,replace:true})
  closeModal();cur=0;tplItems=null;step='pattern';renderProject()
}
