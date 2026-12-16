function mcqParts(r){
  const lines=(r.question||'').split(/\n(?=[A-D][.)]\s*)/)
  const valid=lines.length===5&&lines.slice(1).every((x,i)=>x[0]==='ABCD'[i])
  const options=valid?lines.slice(1).map(x=>x.slice(2).trim()):['','','','']
  const answer=r.steps?.[0]?.answer||''
  const correct=options.findIndex((x,i)=>x&&answer.trim()==='ABCD'[i]+') '+x)
  return {stem:valid?lines[0]:r.question||'',options,correct}
}
function mcqReady(r){
  const {stem,options,correct}=mcqParts(r)
  return stem.trim()&&correct>=0&&options.every(Boolean)&&new Set(options.map(x=>x.toLowerCase())).size===4
}
function mcqEditor(r){
  const {stem,options,correct}=mcqParts(r)
  return `<fieldset class="stack choices" ${r.locked||r.status==='validated'||s.job?.running?'disabled':''}>
    <legend>Multiple choice</legend>
    <label>Question stem<textarea id=stem oninput="editChoices()">${esc(stem)}</textarea></label>
    <small>Choose the correct answer for the faculty key.</small>
    ${options.map((x,i)=>`<div class=row><input type=radio name=correct aria-label="Correct answer ${'ABCD'[i]}" ${correct===i?'checked':''} onchange="editChoices()"><b>${'ABCD'[i]}</b><input class=choice aria-label="Option ${'ABCD'[i]}" value="${esc(x)}" oninput="editChoices()"></div>`).join('')}
    <div id=choiceStatus role=status>${choiceStatus(r)}</div></fieldset>`
}
function choiceStatus(r){
  return mcqReady(r)?'Correct answer · '+esc(r.steps[0].answer):'Generate an MCQ or fill four different options and select the correct one.'
}
function editChoices(){
  const r=row(),options=[...document.querySelectorAll('#left .choice')].map(el=>el.value.trim())
  const index=[...document.querySelectorAll('#left [name=correct]')].findIndex(x=>x.checked)
  const labeled=options.map((x,i)=>'ABCD'[i]+') '+x)
  r.question=[$('stem').value.trim(),...labeled].join('\n')
  r.rich='';r.edited=true;r.status='review'
  r.steps=index<0?[]:[{answer:labeled[index],marks:r.marks,quote:'',source:''}]
  delete r.answerDiagram
  $('choiceStatus').innerHTML=choiceStatus(r)
  dirty(['rows']);drawPreview()
}
function questionOptions(r){
  const disabled=r.locked||r.status==='validated'||s.job?.running?'disabled':''
  const scenario=r.qtype==='Situation-based'
  return `<div class=row>${btn('Increase difficulty',"rewriteSlot('harder')",'trending-up','',disabled||(r.difficulty==='Hard'?'disabled':''))}
  ${btn('Situation-based',"rewriteSlot('scenario')",'briefcase','',disabled)}</div>
  ${scenario?`<label>Situation or constraints (optional)<textarea maxlength=500 placeholder="A retailer must handle a holiday sales spike…" ${disabled} oninput="row().scenario=this.value;dirty(['rows'])">${esc(r.scenario)}</textarea></label>`:''}
  ${s.job?.running?'<div class=note role=status>Generating · '+esc(s.job.stage||'Queued')+' · '+esc(s.rows[s.job.current]?.label||'Preparing')+'</div>':disabled?'<small>Unlock this question before changing it.</small>':`<div class=row>${btn('Generate '+esc(r.difficulty||'Medium')+' '+esc(r.qtype||'Theory'), 'genOne(false)','sparkles','blue')}</div><small>Generation replaces this question and answer after confirmation. Settings apply to matching slots across sets.</small>`}`
}
function permitted(){
  const r=row()
  if(!r.locked&&r.status!=='validated'&&!s.job?.running)return true
  renderLeft();toast('Unlock the question or wait for generation to finish.')
  return false
}
function changeKind(kind){
  if(!permitted())return
  const r=row()
  r.qtype=kind
  if(r.question)r.status='review'
  dirty(['rows']);renderLeft()
}
function setDifficulty(level){
  if(!permitted())return
  const r=row()
  r.difficulty=level;r.difficulty_manual=true
  if(r.question)r.status='review'
  dirty(['rows']);renderLeft()
}
async function rewriteSlot(action){
  if(!permitted())return
  const r=row()
  const level=action==='harder'?(r.difficulty==='Easy'?'Medium':'Hard'):r.difficulty||'Medium'
  const kind=action==='scenario'?'Situation-based':r.qtype||'Theory'
  if(action==='scenario'){
    const text=prompt('Optional situation or constraints. Leave blank for Qwen to create a situation.',r.scenario||'')
    if(text===null)return
    if(!confirm('Generate a situation-based question and replace the current question and answer?'))return
    r.scenario=text.slice(0,500)
    changeKind(kind)
  }else{
    if(!confirm('Generate a '+level+' '+kind+' and replace the current question and answer?'))return
    setDifficulty(level)
  }
  await generate('rows',[cur],false,true)
}
function sourceLine(step){
  return step.source?`<div style="font-size:8pt;overflow-wrap:anywhere">Source · ${esc(step.source.split(' · ')[0])}</div>`:''
}
function keyFigure(r){
  const f=r.answerDiagram
  return f?`<div style="break-inside:avoid"><img class=fig style="width:${Number(f.width)||70}mm;object-fit:contain" src="${esc(f.image)}"><div style="font-size:8pt;overflow-wrap:anywhere">${esc(f.caption)}</div></div>`:''
}
function answerTools(r){
  const steps=r.steps||[],blocked=!steps.length||r.locked||r.status==='validated'||s.job?.running?'disabled':''
  return `<section class="card stack"><h3>Answer key only</h3>
  ${steps.map((x,i)=>`<div>Step ${i+1} · ${x.source?sourcePage(x.source)||esc(x.source):'No page linked'}<small style="display:block;overflow-wrap:anywhere">${esc(x.source?.split(' - page ')[0])}</small></div>`).join('')}
  <div class=row>${btn('Use textbook diagram','cropAnswer()','crop','',blocked)}${btn('Generate visual summary','summaryFigure()','network','',blocked)}</div>
  <small>Page numbers follow PDF order. Verify the evidence before approval.</small>
  ${r.answerDiagram?keyFigure(r)+btn('Remove answer diagram','saveAnswerFigure(null)','trash-2','',blocked):''}</section>`
}
function saveAnswerFigure(figure){
  const r=row()
  if(r.locked||r.status==='validated'||s.job?.running)return toast('Unlock the question and wait for generation to finish.')
  if(figure)r.answerDiagram=figure
  else delete r.answerDiagram
  r.status='review';dirty(['rows']);closeModal();renderLeft();drawPreview()
}
function summaryFigure(){
  const r=row(),steps=r.steps.filter(x=>x.answer?.trim())
  if(!steps.length)return toast('Generate an answer first.')
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d')
  canvas.width=1000;canvas.height=150+steps.length*155
  ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height)
  ctx.textAlign='center';ctx.fillStyle='#151515';ctx.font='bold 34px Arial'
  ctx.fillText(r.topic||r.label,500,58,940)
  ctx.strokeStyle='#454545';ctx.lineWidth=3
  ctx.beginPath();ctx.moveTo(42,90);ctx.lineTo(42,170+155*(steps.length-1));ctx.stroke()
  steps.forEach((x,i)=>{
    const y=110+i*155
    ctx.beginPath();ctx.moveTo(42,y+60);ctx.lineTo(85,y+60);ctx.stroke()
    ctx.strokeRect(85,y,880,120)
    ctx.font='30px Arial'
    const lines=['']
    for(const word of x.answer.trim().split(/\s+/)){
      if(ctx.measureText(lines.at(-1)+word).width>820&&lines.at(-1))lines.push('')
      lines[lines.length-1]+=word+' '
    }
    lines.slice(0,3).forEach((line,k)=>ctx.fillText(line+(k===2&&lines.length>3?'…':''),525,y+36+k*34,830))
  })
  saveAnswerFigure({image:canvas.toDataURL(),summary:true,caption:'Answer summary · key points',width:Math.min(95,Math.round(65000/canvas.height))})
}
function cropAnswer(){
  const r=row(),books=s.files.filter(f=>f.role==='source'&&/\.pdf$/i.test(f.name))
  if(!books.length)return toast('A PDF textbook or PDF notes are required.')
  const source=r.steps.find(x=>x.source)?.source||r.refs?.[0]?.[0]||''
  const idx=Math.max(0,books.findIndex(f=>source.startsWith(f.original+' - page ')))
  modal(`<div class=stack><h2>Textbook diagram</h2><select id=bookChoice style="width:100%">${books.map((f,i)=>`<option value="${i}" ${idx===i?'selected':''}>${esc(f.original)}</option>`).join('')}</select>
  <div class=row><label>PDF page<input id=bookNumber type=number min=1 value="${Number(source.match(/ - page (\d+)/)?.[1])||1}"></label>${btn('Show page','','book-open','','id=showPage')}${btn('Close','closeModal()')}</div>
  <p id=bookHint>Loading page…</p><canvas id=bookCanvas style="width:100%;display:block;touch-action:none;cursor:crosshair"></canvas>
  ${btn('Add to answer key','','check','blue','id=addCrop disabled')}</div>`)
  const canvas=$('bookCanvas'),ctx=canvas.getContext('2d'),add=$('addCrop'),hint=$('bookHint'),choice=$('bookChoice'),number=$('bookNumber')
  let start,box,img,caption,version=0
  function reset(){version++;start=box=img=null;add.disabled=true;canvas.height=0;hint.textContent='Choose Show page to load the selection.'}
  async function show(){
    reset()
    const id=version,book=books[choice.value],page=Number(number.value)
    if(!Number.isInteger(page)||page<1)return hint.textContent='Enter a positive page number.'
    hint.textContent='Loading page…'
    try{
      const meta=await api(projectPath('pages/'+book.name))
      if(id!==version)return
      if(page>meta.count)return hint.textContent='This PDF has '+meta.count+' pages.'
      const image=new Image()
      image.src=projectPath('page/'+book.name+'/'+(page-1))+'?dpi=150'
      await image.decode()
      if(id!==version)return
      img=image;caption=book.original+' · PDF page '+page
      canvas.width=img.width;canvas.height=img.height;ctx.drawImage(img,0,0)
      hint.textContent='Drag over the diagram and its labels, then add the selection.'
    }catch(e){if(id===version)hint.textContent='Unable to load page. '+e.message}
  }
  const point=e=>{
    const b=canvas.getBoundingClientRect()
    return [Math.max(0,Math.min(canvas.width,(e.clientX-b.left)*canvas.width/b.width)),Math.max(0,Math.min(canvas.height,(e.clientY-b.top)*canvas.height/b.height))]
  }
  canvas.onpointerdown=e=>{if(img){start=point(e);canvas.setPointerCapture(e.pointerId);add.disabled=true}}
  canvas.onpointermove=e=>{
    if(!start)return
    const [x,y]=point(e),[a,b]=start
    box=[Math.min(x,a),Math.min(y,b),Math.abs(x-a),Math.abs(y-b)]
    ctx.drawImage(img,0,0);ctx.lineWidth=5;ctx.strokeStyle='#16833b';ctx.strokeRect(...box)
    add.disabled=box[2]<20||box[3]<20
  }
  canvas.onpointerup=canvas.onpointercancel=()=>{start=null}
  add.onclick=()=>{
    if(!box||r!==row())return
    const c=document.createElement('canvas'),scale=Math.min(1,1250/Math.max(box[2],box[3]))
    c.width=box[2]*scale;c.height=box[3]*scale
    c.getContext('2d').drawImage(img,...box,0,0,c.width,c.height)
    saveAnswerFigure({image:c.toDataURL('image/jpeg',.92),caption,width:Math.min(95,Math.round(65*c.width/c.height))})
  }
  choice.onchange=number.oninput=reset
  $('showPage').onclick=show
  show()
}
