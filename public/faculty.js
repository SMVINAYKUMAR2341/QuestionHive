// Faculty actions share the current project's autosave and validation.
function panel(title, content) {
  modal(`<div class=stack><div class="row between"><h2>${esc(title)}</h2>${doneButton()}</div>${content}</div>`)
}
const notes = items => items.map(x=>`<div class=note>${esc(x)}</div>`).join('')
function faculty() {
  const r=row()
  panel('Faculty tools',`<div class=row>${action('Coverage','coveragePanel()')}${action('Similar templates','matchesPanel()')}${action('Generation history','jobHistory()')}${action('Revisions','revisions()')}${action('Question bank','questionBank()')}${action('Glossaries','termsPanel()')}</div>
  <div class=row>${action('Agent activity','agentPanel()')}${action('University rubric','rubricPanel()')}${action('Textbook browser','bookPanel()')}${action('Duplicate paper','duplicatePaper()')}</div>
  <label>Paper status<select onchange="changeWorkflow(this)">${['Draft','Under review','Approved','Finalized'].map(x=>`<option ${s.paper.workflow===x?'selected':''}>${x}</option>`).join('')}</select></label>
  ${r?`<h3>${esc(r.label)} · Set ${s.active_set||'A'}</h3><div class=row>
  ${action('Save to bank','bankCurrent()')}${action(r.locked?'Unlock generation':'Lock generation','toggleLock()')}
  ${action('Generate A, B and C','batchSets()')}${action('Compare sets','compareSets()')}${action('Final audit','finalAudit()')}${action('Download ZIP','bundlePanel()')}</div>
  <label>Prefer textbook chapter or title<input value="${esc(s.paper.preferred_chapter)}" onchange="s.paper.preferred_chapter=this.value;dirty(['paper'])"></label>
  <label><input type=checkbox ${r.page_break?'checked':''} onchange="row().page_break=this.checked;dirty(['rows']);drawPreview()"> Start this question on a new PDF page</label>`:''}
  ${action('Previous paper analysis','previousPanel()')}
  <label><input type=checkbox ${s.paper.ai_reviewer!==false?'checked':''} onchange="s.paper.ai_reviewer=this.checked;dirty(['paper'])"> Ask Qwen to review each draft after writing it (slower)</label>
  <small>Scanned header text is fixed. Turn off the original panel to replace printed identifiers.</small>`)
}
async function toggleLock(){
  row().locked=!row().locked
  dirty(['rows']);await saved();faculty()
}
async function batchSets(){
  await saved()
  const pre=await api(projectPath('generation/preflight'))
  if(!pre.passages)return toast('Upload textbook evidence before generating.')
  if((pre.academic.length||pre.weak.length||pre.errors.length)&&!confirm('Preflight found issues. Generate eligible slots anyway? Cancel to inspect.'))return readiness()
  if(!confirm('Create missing sets and fill empty questions sequentially? Existing questions are retained.')) return
  s.job=await api(projectPath('sets/generate'),{})
  closeModal();step='editor';renderProject();watchJob()
}
async function jobHistory(){
  const jobs=await api(projectPath('generation/jobs'))
  panel('Generation history',jobs.map(j=>`<details><summary>${new Date(j.started_at*1000).toLocaleString()} · ${j.interrupted?'Interrupted':j.running?'Running':'Stopped'} · ${j.done}/${j.total} complete · ${j.failed} failed</summary><pre style="white-space:pre-wrap">${esc(j.log.join('\n'))}</pre></details>`).join('')||'No jobs yet.')
}
async function revisions(body){
  if(body?.restore&&!confirm('Restore this revision? The current version will also be saved.')) return
  await saved()
  const list=await api(projectPath('revisions'),body)
  if(body?.restore){closeModal();return openProject(s.id,'editor')}
  panel('Paper revisions',action('Save current revision','revisions({save:true})')+list.map(x=>`<div class=row>${new Date(x.created*1000).toLocaleString()} ${action('Restore',`revisions({restore:${x.id}})`)}</div>`).join(''))
}
async function agentPanel(){
  const a=await api(projectPath('agents')),j=a.job,events=j.agents||[]
  panel('Agent activity',`<div class=row>${action('Refresh','agentPanel()')}<b>${esc(j.model||'No generation yet')}</b> ${j.running?'Running':j.interrupted?'Interrupted':''}</div>
    <small>Events below include deterministic checks, skipped steps and local model calls. Expand a role to see the recorded activity.</small>
    ${a.roles.map(role=>{
      const entries=events.filter(x=>x.role===role)
      const tip=j.memory?.[role]
      return `<details><summary>${esc(role)} · ${entries.length} events</summary>
        ${tip?.quote?`<blockquote>${esc(tip.quote)}</blockquote><p>${esc(tip.recommendation)}</p>`:''}
        ${notes(entries.map(e=>new Date(e.time*1000).toLocaleTimeString()+' · '+(e.slot==null?'':e.set+' / '+(s.rows[e.slot]?.label||e.slot)+' · ')+e.detail))}</details>`
    }).join('')}
    ${Object.entries(j.audit||{}).map(([name,issues])=>`<details><summary>Set ${esc(name)} · ${issues.length} export issues at generation time</summary>${notes(issues)}</details>`).join('')}`)
}
async function rubricPanel(){
  const {defaults}=await api(projectPath('agents'))
  panel('University rubric',`<p>Save the structure as a template to reuse these instructions. Printed totals stay unchanged.</p>
    ${Object.entries(defaults).map(([k,d])=>`<label>${k} marks<input value="${esc(s.layout.mark_guidance?.[k]||d)}" onchange="(s.layout.mark_guidance??={})['${k}']=this.value;dirty(['layout'])"></label>`).join('')}
    <label>Maximum repair rounds<select onchange="s.paper.repair_limit=+this.value;dirty(['paper'])">${[0,1,2].map(n=>`<option ${(s.paper.repair_limit??1)===n?'selected':''}>${n}</option>`).join('')}</select></label>`)
}
let coverageTopics=[],chapterChoices=[]
async function bookPanel(topicIndex=-1){
  const books=await api(projectPath('textbook'))
  chapterChoices=[]
  panel('Textbook browser',Object.entries(books).map(([book,chapters])=>`<details><summary>${esc(book)}</summary>
    ${Object.entries(chapters).map(([chapter,sections])=>{
      const n=chapterChoices.push(chapter==='Unclassified'?book:chapter)-1
      return `<details><summary>${esc(chapter)}</summary>${action('Prefer for retrieval',`preferChapter(${topicIndex},${n})`)}
        ${Object.entries(sections).map(([section,kinds])=>`<details><summary>${esc(section)}</summary>${Object.entries(kinds).map(([kind,list])=>`<details><summary>${esc(kind)} · ${list.length}</summary>${list.map(x=>`<p>${sourcePage(x.source)} ${esc(x.excerpt)}<br><small>${esc(x.concepts.join(" · "))}</small></p>`).join('')}</details>`).join('')}</details>`).join('')}</details>`
    }).join('')}</details>`).join('')||'No indexed passages.')
}
async function preferChapter(i,n){
  const t=coverageTopics[i]
  if(t)(s.paper.topic_preferences??={})[t.module+'|'+t.topic]=chapterChoices[n]
  else s.paper.preferred_chapter=chapterChoices[n]
  dirty(['paper']);await saved();await coveragePanel()
}
async function attachNotes(i,input){
  if(!input.files.length)return
  await saved()
  const fd=new FormData(),t=coverageTopics[i]
  fd.append('file',input.files[0]);fd.append('module',t.module);fd.append('topic',t.topic)
  toast('Indexing additional notes…',true)
  try{
    s=await api(projectPath('coverage/notes'),fd)
    toast('Notes indexed. Check the updated match.');renderProject();await coveragePanel()
  }catch(e){toast(e.message)}
}
async function previousPanel(){
  await saved()
  const h=await api(projectPath('history/analysis'))
  panel('Previous paper analysis',`<small>${h.records.length} extracted questions or lines. Topic matches use shared words and need review.</small>
    ${Object.entries(h.papers).map(([name,p])=>`<details><summary>${esc(name)} · ${p.count} items</summary>
    ${['marks','levels','types','choices','wording'].map(k=>`<p>${k} · ${Object.entries(p[k]).map(([v,n])=>esc(v)+' × '+n).join(', ')||'No recorded values'}</p>`).join('')}</details>`).join('')}
    <details><summary>Repeated wording across papers</summary>${notes(Object.entries(h.repeated).map(([q,files])=>q+' · '+files.join(', ')))||'None detected'}</details>
    <details><summary>Topic frequency by year or source</summary>${Object.entries(h.years).map(([year,counts])=>`<b>${esc(year)}</b>${notes(Object.entries(counts).map(([t,n])=>t+' × '+n))}`).join('')}</details>
    ${Object.entries(h.distributions||{}).map(([year,fields])=>`<details><summary>${esc(year)} · marks, levels, types and choices</summary>${notes(Object.entries(fields).map(([key,counts])=>key+' · '+(Object.entries(counts).map(([v,n])=>v+' × '+n).join(', ')||'No recorded values')))}</details>`).join('')}
    ${(h.trends||[]).map(t=>`<details><summary>${esc(t.previous)} → ${esc(t.current)} · matched topics</summary>${notes(['Recurring (vary the task) — '+t.recurring.join(', '),'Newly seen — '+t.added.join(', '),'Absent (consider for coverage) — '+t.absent.join(', ')])}</details>`).join('')}
    ${Object.entries(h.frequency).sort((a,b)=>b[1]-a[1]).map(([t,n])=>`<details><summary>${esc(t)} · ${n}</summary>${notes(h.records.filter(r=>r.topic===t).map(r=>r.source+' · '+r.text))}</details>`).join('')}
    <details><summary>Unassigned material</summary>${notes(h.records.filter(r=>!r.topic).map(r=>r.source+' · '+r.text))}</details>
    <details><summary>Topics without a match</summary>${notes(h.unmatched)}</details>`)
}
function sourcePage(name){
  const match=name.match(/^(.*) - page (\d+)/)
  const file=match&&s.files?.find(f=>f.role==='source'&&f.original===match[1]&&f.name.endsWith('.pdf'))
  return file?`<a target="_blank" rel="noopener" href="${projectPath('page/'+encodeURIComponent(file.name)+'/'+(+match[2]-1))}">View textbook page ${+match[2]}</a>`:''
}
async function showEvidence(){
  await saved()
  const d=await api(projectPath('evidence/'+cur)),g=d.trace,p=g.plan||d.plan,q=g.quality
  panel('Generation evidence · '+row().label,`
    ${d.stale?notes(['The question, marking scheme or academic plan has changed. This record describes the earlier draft.']):''}
    ${d.error?notes([d.error]):''}
    ${g.job?`<b>Examiner · ${g.examiner?.passed?'Passed':'Review needed'}</b><p>${esc(g.examiner?.reason)}</p>
      <details><summary>Repair history · ${g.rounds?.length||0} rounds including original</summary>
      ${notes((g.rounds||[]).map(x=>x.error||`Round ${x.round+1} · ${x.score}/100 · ${x.faults.join(' · ')||'No repair requested'}`))}</details>`:''}
    <div class=row>${action('Agent activity','agentPanel()')}${action('Previous papers','previousPanel()')}
    ${row().question&&!s.job?.running?action('Validate','closeModal();validateRow()'):''}
    ${!row().locked&&!row().edited&&row().status!=='validated'&&!s.job?.running?action('Regenerate','closeModal();generate("selected",[cur])'.replaceAll('"',"'")):''}</div>
    ${p?`<b>Unit ${esc(p.module)} · ${esc(p.topic)}</b><small>${esc(p.kind)} · ${p.marks} marks · ${esc(p.level)} · ${esc(p.difficulty)}</small>
      ${notes(Object.entries(p.outcomes).map(([k,v])=>k+' · '+v))}
      <small>${p.suggested?'Suggested outcome · ':''}${p.approved_mapping?'Mapping approved':'Mapping unapproved'} · ${esc(JSON.stringify(d.links))}</small>`:''}
    <details><summary>Current syllabus unit</summary><p style="white-space:pre-wrap">${esc(d.syllabus)}</p></details>
    ${q?`<b>${q.score}/100 · ${esc(q.decision)}</b><small>Screening score only. Verify factual correctness and difficulty.</small>
      <table class=tbl>${q.checks.map(x=>`<tr><td>${esc(x.name)}</td><td>${x.passed?x.weight:0} / ${x.weight}</td></tr>`).join('')}</table>
      <details><summary>Previous paper examples and closest match</summary>${notes(g.examples)}<p>Closest similarity ${Math.round(g.closest[0]*100)}% · ${esc(g.closest[1])}</p></details>`:'<small>No recorded generation checks for this slot.</small>'}
    <b>Textbook excerpts · ${d.refs.length}</b>
    ${d.refs.map(([name,text],i)=>`<details><summary>${esc(name)}</summary>${sourcePage(name)}<p>${esc(text)}</p>
      <small>Ranking points · ${Object.entries(g.ranking?.[i]?.factors||{}).map(([k,v])=>esc(k)+' '+v).join(' · ')}</small></details>`).join('')}
    ${d.steps.map((x,i)=>`<details><summary>Step ${i+1} · ${Math.round((x.support||0)*100)}% text overlap</summary><p>${esc(x.answer)}</p><blockquote>${esc(x.quote)}</blockquote>${esc(x.source)}</details>`).join('')}`)
}
async function coveragePanel(){
  await saved()
  const a=await api(projectPath('coverage'))
  coverageTopics=a.topics
  const modules=[...new Set(a.topics.map(x=>x.module))]
  panel('Textbook coverage',`<b>${a.passages} passages · ${a.topics.filter(x=>x.best).length} of ${a.topics.length} topics with a keyword match</b>
    <table class=tbl><tr><th>Unit</th><th>Matched</th><th>Missing</th><th>Coverage</th></tr>${modules.map(m=>{
      const items=a.topics.filter(x=>x.module===m),n=items.filter(x=>x.best).length
      return `<tr><td>${esc(m)}</td><td>${n} / ${items.length}</td><td>${items.length-n}</td><td>${Math.round(100*n/items.length)}%</td></tr>`
    }).join('')}</table>
    ${a.documents.map(x=>`<details><summary>${esc(x.name)} · ${x.indexed} / ${x.total||'unknown'} pages indexed</summary>${x.missing.length?'Unindexed pages '+x.missing.join(', '):'Check excerpt quality before use.'}</details>`).join('')}
    ${a.topics.map((x,i)=>`<details><summary>${esc(x.module)} · ${esc(x.topic)} · ${esc(x.best?.source||'Missing evidence')}</summary>${x.best?sourcePage(x.best.source):''}<p>${esc(x.best?.text)}</p>
      ${action('Choose chapter',`bookPanel(${i})`)}<label>Additional notes<input type=file accept=".txt,.pdf,.docx,.png,.jpg,.jpeg" onchange="attachNotes(${i},this)"></label></details>`).join('')}`)
}
async function matchesPanel(){
  await saved()
  libraryEntries=await api(projectPath('pattern/match'))
  panel('Similar university patterns',libraryEntries.map((x,i)=>`<div class=row>${esc(x.name)} · ${x.score}% structural match ${action('Review',`openBuilder(${i})`)}</div>`).join('')||'No close matches. Confirm the pattern and save a version in the library.')
}
async function finalAudit(){
  await saved()
  const a=await api(projectPath('audit/final'))
  panel('Final paper audit',`<b>${a.audit.total} attempted marks · ${a.errors.length} blocking issues</b>${notes(a.errors)}<h3>Review</h3>${notes(a.warnings)}`)
}
async function compareSets(){
  await saved()
  const data=await api(projectPath('sets/compare'))
  panel('Set comparison',Object.entries(data).map(([k,x])=>`<h3>Set ${k} · ${x.complete} drafted · ${x.audit.total} marks</h3>${notes(x.warnings)}${Object.entries(x.ranges).map(([field,values])=>`<details><summary>${esc(field)} · attempted range / offered</summary>${Object.entries(values).map(([name,v])=>`<p>${esc(name)} <meter min=0 max="${Math.max(1,x.audit.total,v.offered)}" value="${v.maximum}"></meter> ${v.minimum}–${v.maximum} / ${v.offered}</p>`).join('')}</details>`).join('')}`).join(''))
}
function bundlePanel(){
  const options=(name,items)=>`<div class=row>${items.map((v,i)=>`<label><input name="${name}" type=checkbox value="${v}" ${i===0?'checked':''}> ${v}</label>`).join('')}</div>`
  panel('Documents and analysis',options('sets',[s.active_set||'A',...Object.keys(s.other_sets||{})])+options('languages',['en','gu','hi','gu-en','hi-en'])+options('views',VKEY)+`<div class=row><label><input type=checkbox id=wordZip checked> Word</label><label><input type=checkbox id=pdfZip> PDF</label></div>
    <label><input type=checkbox id=evidenceZip> Include faculty-only generation evidence and previous papers (JSON)</label>
    <label><input type=checkbox id=draftZip> Draft with warning files</label>`+action('Download ZIP','bundleDownload()'))
}
async function bundleDownload(){
  await saved()
  const body={draft:$('draftZip').checked,facultyEvidence:$('evidenceZip').checked}
  for(const name of ['sets','languages','views']){
    body[name]=[...document.querySelectorAll(`#modal input[name="${name}"]:checked`)].map(x=>x.value)
    if(!body[name].length)return toast('Select '+name)
  }
  body.word=$('wordZip').checked;body.pdf=$('pdfZip').checked
  if(!body.pdf&&!body.word)return toast('Choose Word or PDF.')
  if(body.pdf){
    const original=s,previous=view
    body.pages={}
    try{
      for(const name of body.sets)for(const lang of body.languages)for(const key of body.views){
        s={...original,active_set:name,rows:name===(original.active_set||'A')?original.rows:original.other_sets[name],paper:{...original.paper,language:lang}}
        view=VKEY.indexOf(key)
        const pages=paginate()
        body.pages[`${name}/${lang}/${key}`]=pages.map((p,i)=>`<div class=paper style="${vars()}"><div class=inner>${p}</div><div class=foot>${footerText(i+1,pages.length)}</div></div>`).join('')
      }
    }finally{s=original;view=previous}
  }
  saveBlob(await api(projectPath('export/bundle'),body),'QuestionHive.zip')
}
let bankRows=[], importedRows=[], savedTerms=[]
async function questionBank(){
  bankRows=await api('/api/question-bank')
  panel('Question bank',`<input placeholder="Search subject, topic, marks or question" oninput="filterBank(this.value)">
  <label>Import CSV or DOCX<input type=file accept=".csv,.docx" onchange="bankPreview(this)"></label><div id=bankList></div>`)
  filterBank('')
}
function filterBank(q){
  $('bankList').innerHTML=bankRows.map((r,i)=>JSON.stringify(r).toLowerCase().includes(q.toLowerCase())?`<div class="card stack"><b>${esc(r.question)}</b><small>${esc(r.subject)} · ${esc(r.topic)} · ${r.uses} uses · ${r.approved?'Approved':'Draft'}</small><div class=row>${['Reuse','Edit','Approve','Archive'].map((name,k)=>action(name,`bankAction(${i},${k})`)).join('')}</div></div>`:'').join('')
}
async function bankSave(entries){
  await api('/api/question-bank',{entries});await questionBank()
}
function bankCurrent(){
  if(!row().question)return toast('Enter a question first.')
  const {university,subject,semester,course}=s.paper
  return bankSave([{...row(),university,subject,semester,course,approved:false}])
}
async function bankAction(i,k){
  const r=bankRows[i]
  if(k===0){
    if(!row()||!confirm('Replace the current question and marking steps?'))return
    await saved()
    s=await api(projectPath('reuse'),{uid:r.uid,index:cur})
    closeModal();renderProject();return
  }
  if(k===1){
    const question=prompt('Question',r.question)
    if(!question)return
    if(!confirm('Changing the question clears its old answer, references and translations. Continue?'))return
    Object.assign(r,{question,approved:false,translations:{},steps:[],refs:[]})
  }
  if(k===2)r.approved=true
  if(k===3)r.archived=true
  await bankSave([r])
}
async function bankPreview(input){
  if(!input.files.length)return
  const fd=new FormData();fd.append('file',input.files[0])
  importedRows=await api('/api/question-bank/import',fd)
  panel('Review import',notes(importedRows.map(x=>x.question||'Missing question'))+action('Save all','bankSave(importedRows)'))
}
async function termsPanel(save=false){
  const lang=s.paper.language?.split('-')[0]
  if(!['gu','hi'].includes(lang))return toast('Choose Hindi or Gujarati first.')
  const body=save?{name:prompt('Dictionary name'),terms:s.paper.glossary?.[lang]||''}:{}
  const data=await api(projectPath('translations/review'),body)
  savedTerms=Object.entries(data.glossaries)
  panel('Subject dictionaries',action('Save active terms','termsPanel(true)')+savedTerms.map(([n],i)=>action(esc(n),`useTerms(${i})`)).join(''))
}
function useTerms(i){
  (s.paper.glossary??={})[s.paper.language.split('-')[0]]=savedTerms[i][1]
  dirty(['paper']);languageDialog()
}
function dropSlot(e,i){
  e.preventDefault()
  const j=Number(e.dataTransfer.getData('text/plain'))
  if(!Number.isInteger(j)||!draftPattern.rows[j])return
  draftPattern.rows.splice(i,0,draftPattern.rows.splice(j,1)[0]);builder()
}
function uploadCache(form,clear=false){
  const req=indexedDB.open('qh-uploads',1)
  req.onupgradeneeded=()=>req.result.createObjectStore('files')
  req.onsuccess=()=>{
    const db=req.result
    const store=db.transaction('files','readwrite').objectStore('files')
    if(clear)store.clear()
    else for(const input of form.querySelectorAll('input[type=file][name],#ptitle')){
      const key=input.name||'title'
      const read=store.get(key)
      read.onsuccess=()=>{
        if(!read.result||input.value)return
        if(key==='title')input.value=read.result
        else{
          const dt=new DataTransfer()
          read.result.forEach(x=>dt.items.add(x))
          input.files=dt.files
          showFiles(input)
        }
      }
      input.addEventListener('change',()=>db.transaction('files','readwrite').objectStore('files').put(input.files?[...input.files]:input.value,key))
    }
  }
}
function switchTheme(){
  localStorage.qhDark=document.documentElement.dataset.theme==='dark'?'0':'1'
  syncTheme()
}
function editDetected(i,merge){
  const a=tplItems[i],b=tplItems[i+1]
  if(merge){
    if(!b)return toast('Select a row with a following question.')
    if(!confirm('Merge the following text? Keep the first marks value and review the result.'))return
    a.text+=' '+b.text
    tplItems.splice(i+1,1)
  }else{
    const text=prompt('Insert | where the second question starts',a.text)
    if(!text)return
    const parts=text.split('|').map(x=>x.trim())
    if(parts.length!==2||!parts.every(Boolean))return toast('Separate two questions with one | character.')
    a.text=parts[0]
    tplItems.splice(i+1,0,{...a,text:parts[1],marks:null,part:'',after_or:false})
  }
  renderTemplate();icons()
}
function syncTheme(){
  document.documentElement.dataset.theme=localStorage.qhDark==='1'?'dark':'light'
  rail()
  icons()
}
window.addEventListener('storage',e=>{if(e.key==='qhDark')syncTheme()})
function setupGuide(){
  panel('First paper',notes(['Check System Status and run the local model test.','Upload a syllabus and textbook. Add a previous paper if available.','Confirm numbering and printed marks. Check coverage in Faculty tools.','Generate, review answers and translations, then run Final audit.']))
}
async function duplicatePaper(){
  await saved()
  if(!confirm('Copy this paper and all uploaded files to a new project?'))return
  const copy=await api(projectPath('duplicate'),{})
  closeModal();await openProject(copy.id)
}
async function changeWorkflow(control){
  await saved()
  if(['Approved','Finalized'].includes(control.value)){
    const report=await api(projectPath('audit/final'))
    if(report.errors.length||s.rows.some(x=>x.status!=='validated')){
      control.value=s.paper.workflow||'Draft'
      return panel('Review required',notes([...report.errors,'Validate each question and answer first.']))
    }
  }
  s.paper.workflow=control.value;dirty(['paper'])
}
