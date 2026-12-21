const $ = s => document.querySelector(s)
const put = (s,t) => $(s).textContent=t
const element=(name,text)=>{const e=document.createElement(name);e.textContent=text;return e}
const file=$('#file'), q=$('#q'), picker=$('#picker')
const phases=['R','Y','B'], colors=['#cd473e','#b78000','#326dcc']
const fields=k=>phases.map(p=>k+p.toLowerCase())
const installed=r=>phases.filter(p=>(d.connections?.[r.meter_id]?.connected_phase||'RYB').includes(p))
const values=(r,k)=>fields(k).map(c=>r[c])
const num=v=>Number(v.toFixed(3)).toLocaleString('en-US',{maximumFractionDigits:3})
const pct=x=>x>0.999&&x<1?'>99.9%':(100*x).toFixed(1)+'%'
const stamp=r=>r.timestamp.slice(0,16)
const time=r=>Date.parse(r.timestamp.replace(' ','T')+'Z')
const label=l=>d.demo?({reference:'Unchanged', 'voltage dip':'Voltage dip','current spike':'Current spike'}[l]||l):l
let chosen,d,rows,action,pos,mode,series
const source=$('#source'), menu=$('#capabilities')
let readingSample=false
function configureMenu(f){
 const fields=new Set(d.fields)
 const available={
  connections:['declared_use','connection_type','sanctioned_kw'].some(k=>fields.has(k)),summer:!f,overload:fields.has('phase_limit_a'),upgrade:fields.has('sanctioned_kw')&&fields.has('kwh'),missing:!f,maximum:!f,registered:fields.has('declared_use'),daytime:fields.has('kwh'),
  usage:fields.has('declared_use')&&fields.has('kwh'),single_status:!f,single_replacements:!f,maintenance:!f,replaced:!f,history_energy:fields.has('kwh'),
  predict:d.blank>0&&d.classes.includes('reference')&&d.classes.length>1,
 }
 available.prioritize=available.predict
 available.dips=available.predict&&d.classes.includes('voltage dip')
 available.spikes=available.predict&&d.classes.includes('current spike')
 for(const option of menu.options)option.disabled=!!f&&available[option.value]===false
 $('#readingTasks').label=f?'Check uploaded readings':'Reading checks · Separate sample'
}
const thread=$('#thread'),messages=$('#messages')
let pending=null,busy=false,currentTurn,overview
const scrollEnd=()=>{thread.scrollTop=thread.scrollHeight}
function message(text,kind){
 const el=element('div','')
 el.className=kind
 el.append(element('p',text))
 messages.append(el)
 $('#intro').hidden=true
 scrollEnd()
 return el
}
function setSource(){
 const f=file.files[0]
 source.textContent=f?f.name:readingSample?'Reading sample':''
 $('#reset').hidden=!f&&!readingSample
 $('#permission').hidden=!f
}
function remember(){
 if(!currentTurn)return
 currentTurn.index=pos
 currentTurn.mode=mode
 currentTurn.slot=action==='summer'?summerSlot:series?.indexOf(chosen)
}
function highlight(turn){
 messages.querySelectorAll('[aria-current]').forEach(b=>b.removeAttribute('aria-current'))
 if(turn?.button)turn.button.setAttribute('aria-current','true')
}
function show(turn){
 remember()
 d=turn.result
 readingSample=turn.lab
 setSource()
 renderResult(file.files[0])
 if(turn.index!=null){
  pos=turn.index
  mode=turn.mode
 }
 currentTurn=turn
 highlight(turn)
 if(!rows.length){$('#output').scrollTop=0;return}
 if(action==='summer')plotSeries(0,turn.slot??undefined)
 else{
  const selected=turn.slot>=0?d.history.filter(s=>s.meter_id===rows[pos].meter_id)[turn.slot]:undefined
  inspect(pos,selected)
 }
 $('#output').scrollTop=0
}
function reply(text,turn){
 const el=message(text,'assistant')
 if(turn){
  const button=element('button','View '+(action==='summer'?'forecast':$('#route').textContent.toLowerCase())+' ↖')
  button.onclick=()=>{if(!busy)show(turn)}
  el.append(button)
  turn.button=button
  if(turn.result.rows[0]?.meter_id){
   const list=element('div','')
   list.className='matches'
   el.append(list)
   const page=start=>{
    list.replaceChildren()
    const items=turn.result.rows
    items.slice(start,start+5).forEach((r,j)=>{
     const b=element('button',r.meter_id+'  ·  '+detail(turn.result,r))
     b.onclick=()=>{if(!busy){show(turn);inspect(start+j);if(innerWidth<761)$('#output').scrollIntoView()}}
     list.append(b)
    })
    for(const [delta,label] of [[-5,'← Back'],[5,'More →']]){
     if(start+delta<0||start+delta>=items.length)continue
     const b=element('button',label)
     b.onclick=()=>page(start+delta)
     list.append(b)
    }
   }
   if(turn.result.trace?.action==='single_status'){
    for(const signal of ['Idle','Shared outage','Register check']){
     const idx=turn.result.rows.findIndex(r=>r.signal===signal)
     if(idx<0)continue
     const b=element('button',signal+' · '+turn.result.rows[idx].meter_id)
     b.onclick=()=>{if(!busy){show(turn);inspect(idx);if(innerWidth<761)$('#output').scrollIntoView()}}
     list.append(b)
    }
   }else page(0)
  }
  highlight(turn)
 }
 scrollEnd()
}
function newChat(){
 pending=null
 messages.replaceChildren()
 $('#intro').hidden=false
 q.value=''
 put('#error','')
 $('#connection').hidden=true
 if(overview)show(overview)
}
function starters(){
 const box=$('#starters')
 box.replaceChildren()
 const options=file.files.length?['imbalance','zero','daytime','predict']:['single_status','upgrade','summer','single_replacements']
 for(const key of options){
  const op=menu.querySelector('[value="'+key+'"]')
  if(op.disabled)continue
  const b=element('button',op.textContent)
  b.onclick=()=>{menu.value=key;menu.onchange()}
  box.append(b)
 }
}
function findingText(){
 const title=$('#headline').textContent.trim()
 const body=$('#answer').textContent.trim()
 return [title&&title+(/[.!?]$/.test(title)?'':'.'),body].filter(Boolean).join(' ')
}
function selectedAnswer(){
 if(d.chart||action==='dynamic')return rows[pos].meter_id?rows[pos].meter_id+' · '+detail(d,rows[pos]):d.answer

 const r=rows[pos]
 if(d.chart||['upgrade','overload'].includes(action))return $('#answer').textContent
 if(action==='connections')return r.meter_id+' · '+detail(d,r)
 if(action==='daytime'||action==='usage')return r.meter_id+' used '+num(r.day_kwh)+' kWh between 08:00 and 18:00, or '+pct(r.business_share)+' of the daily total.'
 return r.meter_id+' at '+stamp(chosen)+'. '+$('#finding').innerText.replaceAll('\n',' ')
}
// Follow-ups about the displayed result use the numbers already returned by the tool.
function followUp(question){
 if(!currentTurn||!rows.length)return ''
 const text=question.toLowerCase().trim().replace(/[?.!]+$/,'')
 if(/^(why|why this one|why this meter|why was (it|this meter) flagged|why was this flagged|explain( this| that| the result)?|what does (this|that) mean)$/.test(text)){
  if(d.chart||action==='dynamic')return $('#method').textContent||d.answer
  return selectedAnswer()
 }
 if(/^(what (should i do|next|should i check)( next)?|next steps|what do you recommend)$/.test(text)){
  if(action==='summer')return 'Compare the predicted peak time with the supply schedule, reserve and network constraints. This chart alone cannot justify shedding load.'
  if(d.chart)return selectedAnswer()
  return selectedAnswer()
 }
 if(action==='summer')return ''
 const match=text.match(/^(?:show|open|what about|switch to|show me)(?: meter)?\s+(m-\d+|f-\d+|lab)$/)
 if(match||/^(?:show (?:me )?(?:the )?)?(?:next|previous)(?: one| meter| reading)?$/.test(text)){
  const j=match?Array.from(picker.options).findIndex(o=>rows[o.value].meter_id.toLowerCase()===match[1]):picker.selectedIndex+(text.includes('next')?1:-1)
  if(!picker.options[j])return 'That meter or reading is outside the current results. All meters opens the overview.'
  inspect(Number(picker.options[j].value))
  return selectedAnswer()
 }
 if(/^(what about (this one|this meter|it)|tell me (more )?about this meter|show this meter|what about the selected meter)$/.test(text))return selectedAnswer()
 if(/^(?:show (?:me )?)?(?:the )?(?:phase )?(?:voltages?|currents?)(?: on this meter| for this meter)?$/.test(text)){
  const volts=text.includes('volt'),k=volts?'v':'i'
  if(d.chart)return 'Open All meters to check recorded phases.'
  mode=k;inspect(pos,chosen)
  return chosen.meter_id+' at '+stamp(chosen)+' recorded '+installed(chosen).map(p=>p+' '+num(chosen[k+p.toLowerCase()])+(volts?' V':' A')).join(', ')+'.'
 }
 const top=text.match(/^(?:show|give|list)(?: me)? (?:the )?(?:first|top) (\d{1,2})(?: meters| results| readings)?$/)
 if(top&&Number(top[1])&&['usage','upgrade','overload','imbalance','daytime'].includes(action)){
  const subset=rows.slice(0,Math.min(20,Number(top[1])))
  return 'First '+subset.length+' in this list\n'+subset.map((r,i)=>(i+1)+'. '+r.meter_id+' · '+(r.business_share!=null?pct(r.business_share):action==='imbalance'?num(r.imbalance_pct)+'%':action==='daytime'?pct(r.business_share):num(r.observed)+(action==='overload'?' A':' kW'))).join('\n')
 }
 return ''
}
let summerSlot
async function run(ask,fromMenu=false){
 if(busy)return
 const data=new FormData(),f=file.files[0],question=ask?q.value.trim():''
 if(ask&&!question)return
 put('#error','')
 $('#connection').hidden=true
 if(ask){
  message(question,'user')
  q.value=''
  if(!fromMenu){
   remember()
   const answer=followUp(question)
   if(answer){
    const turn={result:d,lab:readingSample,index:pos,mode}
    currentTurn=turn
    reply(answer,turn)
    return
   }
  }
  const continuation=pending&&!fromMenu&&/^(?:for |the |next |over |in |yes|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|a |\d)/i.test(question)
  data.append('q',continuation?pending+' '+(/^yes/i.test(question)?'Next month':question):question)
  pending=null
  if(!fromMenu&&action)data.append('previous',action)
 }else{
  $('#hosted').checked=false
  currentTurn=overview=null
  newChat()
  $('#output').hidden=true
 }
 setSource()
 if($('#hosted').checked)data.append('hosted','yes')
 if(f)data.append('file',f)
 data.append('source',readingSample?'lab':'sample')
 busy=true
 $('#waiting').hidden=false
 scrollEnd()
 document.querySelectorAll('button,input,select,textarea').forEach(b=>b.disabled=true)
 try{
  const response=await fetch('/api',{method:'POST',headers:{'X-MeterLens':'1'},body:data})
  if(!response.headers.get('content-type')?.includes('json'))throw Error(response.status===413?'File exceeds 8 MB.':'Analysis failed.')
  const result=await response.json()
  $('#connection').hidden=!result.connect
  if(result.connect)q.value=data.get('q')
  if(!response.ok)throw Error(result.error)
  const turn={result,lab:readingSample}
  pending=result.pending
  if(!result.rows.length&&ask){
   if(result.trace?.decision){show(turn);reply(result.answer,turn)}
   else reply(result.answer)
   return
  }
  show(turn)
  if(!ask){
   overview=turn
   starters()
  }else{
   let text=findingText()
   if(action==='inspection')text+=' Start with '+rows[0].meter_id+', phase '+rows[0].phase+'. It recorded zero current for '+rows[0].intervals/2+' hours.'
   if(action==='phase_check')text+=' Start with '+rows[0].meter_id+' on phase '+rows[0].phase+'.'
   if(action==='registered')text+=' '+rows.slice(0,3).map(r=>r.meter_id).join(', ')+(rows.length>3?' are examples.':'.')
   reply(text,turn)
  }
 }catch(e){
  if(ask){
   reply(e.message)
   q.value=data.get("q")||question
   if(currentTurn){readingSample=currentTurn.lab;setSource()}
  }else put('#error',e.message)
 }finally{
  busy=false
  $('#waiting').hidden=true
  document.querySelectorAll('button,input,select,textarea').forEach(b=>b.disabled=false)
  if(action!=='summer'&&rows?.length){
   $('#prev').disabled=picker.selectedIndex<=0
   $('#next').disabled=picker.selectedIndex>=picker.options.length-1
  }
  scrollEnd()
 }
}

function renderResult(f){
  configureMenu(f)
  $('#viewData').hidden=!d.fleet_days
  $('#viewData').href='/data'
  $('#contract').hidden=true
  $('#daySummary').hidden=true
  $('#model').hidden=d.trace?.route!=='prediction'
  $('#model').open=false
  rows=d.rows;action=d.trace?.action||'preview';pos=0
  if(action==='summer')$('#viewData').href='/data?sheet=network'
  const demand=action==='upgrade'||(action==='dynamic'&&rows[0]?.sanctioned_kw!=null)
  mode=demand?'load':action==='voltage'?'v':['preview','connections','single_status'].includes(action)?'all':'i'
  $('#load').hidden=!demand
  $('#why').hidden=true
  if(action==='predict'){
    const index=rows.findIndex(r=>r.prediction!=='reference')
    if(index>=0)pos=index
  }
  $('.switch').hidden=!!d.chart||action==='summer'


  $('#output').hidden=false
  explain();handoff(d.trace)
  if(!rows.length&&d.trace?.route==='prediction'){
   put('#modelTitle','Readings used')
   put('#method','No readings matched the requested pattern.')
   put('#featureTitle','')
   $('#inputs').replaceChildren()
  }
  if(action==='summer')return
  const seen=new Set()
  const choices=[]
  rows.forEach((r,i)=>{
   if(action==='preview'&&seen.has(r.meter_id))return
   seen.add(r.meter_id)
   if(action==='single_status'){choices.push(new Option(r.meter_id+' · '+r.signal,i));return}
   choices.push(new Option(action==='preview'||d.chart?r.meter_id:(i+1)+'  ·  '+r.meter_id+'  ·  '+stamp(r),i))
  })
  picker.replaceChildren(...choices)
}
function explain(){
 const n=rows.length
 $('#plot').hidden=$('#data').hidden=!n
 $('#inspector').hidden=!n||action==='summer'
 $('#phasePanel').hidden=!!d.chart||!n
 $('#home').hidden=action==='preview'
 $('#evidence').hidden=action==='preview'
 $('#evidence').open=false
 $('#route').hidden=action==='preview'
 put('#viewName',action==='summer'?'Network overview':'Meter overview')
 put('#focus',action==='summer'?'All meters':'')
 put('#route',({single_status:'Single-phase checks',single_replacements:'Replacement review',connections:'Connection details',dynamic:d.chart?'Consumption forecast':'Forecast',maintenance:'Replacement outlook',replaced:'Service history',history_energy:'Recorded consumption',overload:'Phase loading',upgrade:'Sanctioned load',phase_check:'Phase checks',summer:'Summer planning',maximum:'Evening maximum demand',missing:'Missing consumption',registered:'Registration lookup',daytime:'Energy calculation',preview:'Meter overview',usage:'Usage review',inspection:'Inspection checks',dips:'Voltage dips',spikes:'Current spikes',zero:'Measured current',voltage:'Measured voltage',imbalance:'Calculated imbalance',predict:'Predicted changes',prioritize:'Review shortlist',clarify:'One more detail'})[action])
 put('#sample',d.trace?.batch?(d.chart||action==='summer'?'Forecast or estimate':'Inspection support'):d.trace?.route==='lookup'?'Recorded readings':'')
 const counts=$('#counts');counts.replaceChildren()
 const chip=t=>counts.append(element('span',t))
 let title,answer
 if(!n){title='';answer=d.answer;chip('No matches')}
 else if(d.chart||action==='dynamic'||action==='usage'||action==='connections'||action==='single_status'){
  title='';answer=d.answer
 }else if(['phase_check','inspection'].includes(action)){
  const lost=rows.filter(m=>m.issue.startsWith('Voltage')).length
  const meters=new Set(rows.map(r=>r.meter_id)).size
  title=meters+(meters===1?' meter needs':' meters need')+' a phase check'
  const cases=[]
  if(lost)cases.push('Both voltage and current dropped to zero in '+lost+(lost===1?' case.':' cases.'))
  if(n>lost)cases.push('Voltage was present but the meter recorded no current in '+(n-lost)+(n-lost===1?' case.':' cases.'))
  answer=cases.join(' ')+' Each case lasted at least two hours on a three-phase connection. These readings alone can’t confirm a fault or theft.'
 }else if(['overload','upgrade'].includes(action)){
  title=n+' connections for '+(action==='overload'?'phase loading':'sanctioned load')+' review'
  answer=n?'':'No qualifying exceedances in the available records.'
 }else if(action==='preview'||d.chart){
  title='';answer=''
 }else if(action==='registered'){
  title=d.answer
  answer='Each meter is counted once using its declared category. This check tells you how a connection is registered, regardless of its load pattern.'
  rows.slice(0,12).forEach(r=>chip(r.meter_id))
 }else if(action==='daytime'){
  title=rows[0].meter_id+' has the highest daytime share at '+pct(rows[0].business_share)
  answer='Between 08:00 and 18:00, it used '+num(rows[0].day_kwh)+' kWh out of '+num(rows[0].daily_kwh)+' kWh for the day. I compared this share across '+n+' meters.'

 }else if(['dips','spikes'].includes(action)){
  title=n+' likely '+(action==='dips'?'voltage dips':'current spikes')
  answer=n?'The strongest match is '+rows[0].meter_id+' at '+stamp(rows[0])+', with a '+pct(rows[0]['p_'+rows[0].prediction])+' score. I checked '+d.blank+' readings awaiting review.':'I compared '+d.blank+' readings with labelled examples. None had this as its most likely class.'
 }else if(action==='clarify'){
  title='What would you like to check?'
  answer=d.answer
 }else if(action==='zero'||action==='voltage'){
  const zero=action==='zero'
  const groups=d.history.map(r=>{
   const wired=installed(r)
   return values(r,zero?'i':'v').map((v,i)=>wired.includes(phases[i])&&(zero?v===0:v<d.volts))
  })
  const matches=groups.filter(g=>g.some(Boolean)).length
  title=matches+' of '+d.total+' readings '+(zero?'show zero current on a connected phase':'fall below '+d.volts+' V on a connected phase')
  answer='Unused phases are excluded. '+(zero?'Zero current alone can mean the load was switched off.':'Each reading counts once, even if multiple phases fall below the threshold.')
  phases.forEach((p,i)=>chip(p+' · '+groups.filter(g=>g[i]).length+' matches'))
 }else if(action==='imbalance'){
  title=n?'The largest current imbalance is '+num(rows[0].imbalance_pct)+'%':'No readings have measurable current'
  answer=(n?rows[0].meter_id+' recorded this at '+stamp(rows[0])+'. ':'')+'This compares the largest phase deviation with the average current. Single-phase connections are excluded.'
 }else{
  const hist=new Map()
  rows.forEach(r=>hist.set(r.prediction,(hist.get(r.prediction)||0)+1))
  const flagged=n-(hist.get('reference')||0)
  title=action==='prioritize'?n+' readings to review first':(d.demo?'I found signs of a simulated change in '+flagged+' of '+n+' readings':flagged+' of '+n+' predictions differ from the reference pattern')
  answer=action==='prioritize'?
   'Start with '+rows[0].meter_id+' at '+stamp(rows[0])+'. Its score for a change from the reference pattern is '+pct(rows[0].review_score)+'. I ranked '+d.blank+' individual readings, so a meter can appear more than once.':
   'I compared the six phase measurements with '+(d.total-d.blank)+' earlier labelled examples. These are the predicted categories for '+n+' readings.'+(d.demo?' A predicted change refers to the simulation, not a field inspection.':'')
  hist.forEach((count,l)=>chip(label(l)+' · '+count))
 }
 put('#headline',title);put('#answer',answer)
 $('#headline').hidden=!title;$('#counts').hidden=!counts.children.length
 $('.answer').classList.toggle('overview',action==='preview')
}
function showContract(id){
 const info=d.connections?.[id]||{}
 const facts=[]
 if(info.declared_use)facts.push(info.declared_use)
 if(info.connection_type)facts.push(info.connection_type+(info.connected_phase?.length===1?' · '+info.connected_phase:''))
 if(info.sanctioned_kw&&$('#daySummary').hidden)facts.push('Sanctioned load · '+num(info.sanctioned_kw)+' kW')
 if(info.phase_limit_a)facts.push('Phase limit · '+num(info.phase_limit_a)+' A')
 $('#contract').hidden=!facts.length
 $('#loadHelp').hidden=!info.sanctioned_kw
 $('#contractFacts').replaceChildren(...facts.map(text=>element('span',text)))
}
function currentExplanation(r){
 const amps=values(r,'i'),volts=values(r,'v')
 const average=amps.reduce((total,a)=>total+a,0)/3
 if(!average)return volts.every(v=>v===0)
  ?'All three phases show zero voltage and current. Check the supply record for this time.'
  :'No current was recorded on any phase. There is no load to compare at this time.'
 if(amps.every(a=>a===amps[0]))return 'Each phase carries '+num(average)+' A. The load is evenly split.'
 const differences=amps.map(a=>Math.abs(a-average))
 const j=differences.indexOf(Math.max(...differences))
 const imbalance=differences[j]/average*100
 const direction=amps[j]>average?'above':'below'
 const other=phases.flatMap((p,i)=>i===j?[]:[p+' at '+num(amps[i])+' A'])
 const gap=imbalance<.1?'less than 0.1':num(+imbalance.toFixed(1))
 const comparison='Phase '+phases[j]+' carries '+num(amps[j])+' A, '+gap+'% '+direction+' the three-phase average of '+num(average)+' A.'
 const idle=phases.filter((p,i)=>amps[i]===0)
 if(idle.length){
  const missing=idle.filter(p=>volts[phases.indexOf(p)]===0)
  if(missing.length)return comparison+' '+missing.join(' and ')+' show zero voltage and current. Check for a supply interruption or a sensing problem.'
  return comparison+' Voltage is present on '+idle.join(' and ')+', but no current is flowing there. The connected equipment may be off.'
 }
 const note=amps[j]>average?'More equipment may be running on this phase.':'Less equipment may be running on this phase.'
 return comparison+' Compare '+other.join(' and ')+'.'+(action==='imbalance'?' '+note+' Check nearby readings to see if the difference persists.':'')
}
function readingExplanation(r){
 const wired=installed(r)
 const v=values(r,'v'),a=values(r,'i')
 if(wired.length===1){
  const j=phases.indexOf(wired[0])
  const reading='Phase '+wired[0]+' recorded '+num(v[j])+' V and '+num(a[j])+' A. '
  if(!v[j]&&!a[j])return reading+'Check whether nearby meters lost supply at the same time.'
  if(v[j]>0&&!a[j])return reading+'Voltage is present. The household may simply be using no electricity.'
  return reading+'The other two phases are not connected.'
 }
 if(action==='imbalance')return currentExplanation(r)
 if(mode==='v'||r.prediction==='voltage dip'){
  const low=Math.min(...v),high=Math.max(...v)
  if(low===high)return 'All three phases show '+num(low)+' V. There is no voltage difference between them.'
  const lowPhase=phases.filter((p,j)=>v[j]===low).join(' and ')
  const highPhase=phases.filter((p,j)=>v[j]===high).join(' and ')
  const limit=d.volts!=null&&low<d.volts?' This is '+num(d.volts-low)+' V below the '+d.volts+' V threshold.':''
  return 'Voltage is lowest on '+lowPhase+' at '+num(low)+' V and highest on '+highPhase+' at '+num(high)+' V.'+limit
 }
 return currentExplanation(r)
}
function daySummary(id,date,energy,peak){
 const limit=d.connections?.[id]?.sanctioned_kw
 const recorded=Number.isFinite(peak)
 const above=recorded&&limit&&peak>limit
 $('#daySummary').hidden=false
 put('#energyDay',num(+energy.toFixed(2))+' kWh')
 put('#peakDay',recorded?num(+peak.toFixed(3))+' kW':'Not forecast')
 put('#approvedDay',limit?num(limit)+' kW':'Unavailable')
 $('#dayNote').classList.toggle('above',Boolean(above))
 const comparison=!limit?'':above?' exceeded the sanctioned load':peak===limit?' matched the sanctioned load':' stayed below the sanctioned load'
 put('#dayNote',date+' · '+(recorded?(limit?'The highest 30-minute average'+comparison:'Peak demand is the highest 30-minute average')+'.':'Estimated energy for the day. Peak demand requires half-hour readings.'))
 showContract(id)
}
function inspect(i,selected){
 $('#daySummary').hidden=true
 showContract(rows[i].meter_id)
 if(d.fleet_days){
  const params=new URLSearchParams({meter:rows[i].meter_id})
  if(['maintenance','single_replacements'].includes(action))params.set('sheet','monthly')
  else if(action==='replaced')params.set('sheet','service')
  else if(!d.chart&&rows[i].timestamp)params.set('day',rows[i].timestamp.slice(0,10))
  $('#viewData').href='/data?'+params
 }
 pos=i;picker.value=i
 if(action==='preview'){
  picker.selectedIndex=Array.from(picker.options).findIndex(o=>o.text===rows[i].meter_id)
 }
 if(!selected&&rows[i].prediction==='voltage dip')mode='v'
 if(!selected&&rows[i].prediction==='current spike')mode='i'
 let r=selected||rows[i]
 const itemIndex=picker.selectedIndex
 $('#prev').disabled=itemIndex===0;$('#next').disabled=itemIndex===picker.options.length-1
 put('#index',(itemIndex+1)+' / '+picker.options.length)
 series=d.history.filter(x=>x.meter_id===r.meter_id)
 if(d.chart){plotSeries(i);return}
 if(['phase_check','inspection'].includes(action)&&!selected)mode=rows[i].issue.startsWith('Voltage')?'v':'i'
 const date=r.timestamp.slice(0,10)
 const day=series.filter(s=>s.timestamp.startsWith(date)).sort((a,b)=>time(a)-time(b))
 const midnight=Date.parse(date+'T00:00:00Z')
 const wired=installed(r)
 const complete=day.length===48&&day.every((s,k)=>time(s)===midnight+k*1800000&&Number.isFinite(s.kwh)&&s.kwh>=0)
 const canCompare=complete&&wired.length>0
 const compare=canCompare&&mode==='all'
 $('#combined').hidden=!canCompare
 $('#why').hidden=true
 for(const [button,key] of [['combined','all'],['load','load'],['current','i'],['voltage','v']]){
  $('#'+button).setAttribute('aria-pressed',key===(mode==='all'&&!canCompare?'i':mode))
 }
 if(compare&&!selected&&action==='preview')r=day.find(s=>registerGap(s,wired))||r
 chosen=r
 if(complete){
  daySummary(r.meter_id,date,day.reduce((total,s)=>total+s.kwh,0),2*Math.max(...day.map(s=>s.kwh)))
 }
 put('#readingTime',stamp(r))
 put('#focus',r.meter_id)
 if(d.trace?.route==='prediction')modelDetails(r)
 if(action==='dynamic'){
  $('#counts').hidden=false
  $('#counts').replaceChildren(element('span',detail(d,rows[i])),element('span','Next '+d.trace.plan.horizon_days+' days'))
 }
 const bars=$('#bars');bars.replaceChildren()
 for(const k of ['v','i']){
  const unit=k==='v'?' V':' A'
  const vals=values(r,k),max=Math.max(...series.flatMap(s=>values(s,k)))||1
  bars.append(element('h4',(k==='v'?'Voltage':'Current')+' · scale 0–'+num(max)+(k==='v'?' V':' A')))
  vals.forEach((v,j)=>{
   const line=element('div','');line.className='bar'
   if(!wired.includes(phases[j])){
    line.classList.add('unused')
    line.append(element('strong',phases[j]),element('span',''),element('span','Unused'))
    bars.append(line)
    return
   }
   const track=element('div','');track.className='track'
   const fill=element('div','');fill.style.width=(100*v/max)+'%';fill.style.background=colors[j]
   track.append(fill);line.append(element('strong',phases[j]),track,element('b',num(v)+unit))
   bars.append(line)
  })
 }
 const finding=$('#finding');finding.replaceChildren()
 const description=readingExplanation(r)
 if(compare){
  comparisonChart(day,r,wired)
  if(action==='preview'){
   finding.append(element('p',description))
   return
  }
 }
 if(action==='single_status'){
  const m=rows[i]
  const evidence={
   'Idle':m.idle_days+' days without consumption while voltage was present. No register check needed for inactivity alone.',
   'Shared outage':m.area+' lost voltage on several meters for '+m.shared_intervals/2+' hours. Check the supply record.',
   'Register check':m.stalled_intervals+' half-hours with current but no recorded energy, plus '+m.self_checks+' diagnostic alerts. Verify the meter on site.'
  }
  finding.append(element('strong',m.meter_id+' · '+m.signal),element('p',evidence[m.signal]),element('p',description))
  if(!compare)chart(r)
  return
 }
 if(['phase_check','inspection','overload','upgrade'].includes(action)){
  const m=rows[i], phase=action==='overload'
  if(['phase_check','inspection'].includes(action)){
   const lost=m.issue.startsWith('Voltage')
   finding.append(element('strong',m.meter_id+' · '+m.phase+' phase · '+m.timestamp.slice(11,16)+'–'+m.end_time.slice(11,16)),element('p',m.issue+' for '+m.intervals/2+' hours. '+(lost?'Check supply interruptions and voltage sensing records.':'Check whether the load was idle, then review the current measurement channel.')+' Confirm the cause in the field before considering meter replacement.'))
  }else{
   const detail=phase?'Phase '+m.phase+' reached '+num(m.observed)+' A against a '+m.phase_limit_a+' A limit.':'Peak half-hour demand reached '+num(m.observed)+' kW against '+m.sanctioned_kw+' kW sanctioned.'
   put('#answer',m.meter_id+' exceeded its '+(phase?'phase current limit':'sanctioned load')+' on '+m.days_over+' days. '+detail)
   finding.append(element('strong',stamp(m)+' · '+num(m.excess_pct)+'% above limit'),element('p',phase?'Check phase allocation and the service rating. A single heavily loaded phase may call for balancing.':'Verify billing demand and the applicable agreement before discussing a load increase with the customer.'))
  }
  const kw=r.kw??m.observed
  const selectedNote=action==='upgrade'?'Demand was '+num(kw)+' kW, '+num(Math.abs(kw-m.sanctioned_kw))+' kW '+(kw>m.sanctioned_kw?'above':'below')+' the sanctioned load.':description
  finding.append(element('p',stamp(r)+' · '+selectedNote))
  if(!compare)chart(r)
  return
 }
 if(action==='daytime'||action==='usage'){
  const m=rows[i]
  finding.append(element('strong',m.meter_id+' · '+pct(m.business_share)+' during 08:00–18:00'))
  finding.append(element('p',num(m.day_kwh)+' of '+num(m.daily_kwh)+' kWh'))
 }else if(r.prediction){
  finding.append(element('strong',label(r.prediction)+' · '+pct(r['p_'+r.prediction])+' estimated likelihood'))
  if(action==='prioritize')finding.append(element('p','Review score '+pct(r.review_score)+' · combined probability of all non-reference classes.'))
 }else finding.append(element('strong','What this reading shows'))
 finding.append(element('p',description))
 if(!compare)chart(r)
}
// Same thresholds as single_status. Only the installed phase can supply evidence.
function registerGap(s,wired){
 return s.kwh===0&&wired.some(p=>s['v'+p.toLowerCase()]>180&&s['i'+p.toLowerCase()]>.05)
}
function comparisonChart(day,r,wired){
 const slot=day.findIndex(s=>s.timestamp===r.timestamp)
 const step=100/day.length
 const spans=[]
 day.forEach((s,k)=>{
  if(!registerGap(s,wired))return
  if(spans.at(-1)?.end===k)spans.at(-1).end++
  else spans.push({start:k,end:k+1})
 })
 const clock=k=>k===48?'midnight':day[k].timestamp.slice(11,16)
 const at=k=>clock(k)+'–'+clock(k+1)
 const box=$('#chart')
 box.replaceChildren()
 put('#chartTitle',(wired.length===1?'Phase '+wired[0]:'Three-phase')+' · '+r.timestamp.slice(0,10))
 put('#legend','Selected half hour')
 put('#range',at(slot))
 put('#chartHint','Select a time on any graph to compare all three readings.')
 const bands=spans.map(({start,end})=>'<rect x="'+start*step+'" width="'+(end-start)*step+'" height="60" fill="#ffe8b6"/>').join('')
 const tracks=[['Voltage','v','V'],['Current','i','A'],['Recorded energy','kwh','kWh']]
 const summary=[]
 const multi=wired.length>1
 for(const [label,key,unit] of tracks){
  const title=element('div','')
  title.className='measure'
  title.append(element('span',label))
  const readings=element('div','')
  readings.className='channelValues'
  const fields=key==='kwh'?['kwh']:wired.map(p=>key+p.toLowerCase())
  const samples=day.flatMap(s=>fields.map(field=>s[field]))
  const peak=Math.max(...samples)
  const floor=key==='v'&&Math.min(...samples)>180?Math.floor((Math.min(...samples)-2)/5)*5:0
  const y=v=>55-50*(v-floor)/((peak-floor)||1)
  const track=element('div','')
  track.className='intervalTrack'
  const paths=[],labels=[]
  fields.forEach((field,j)=>{
   const phase=multi&&key!=='kwh'?wired[j]:''
   const color=phase?colors[phases.indexOf(phase)]:'#00705f'
   const value=Number(day[slot][field].toFixed(4)).toLocaleString('en-US',{maximumFractionDigits:4})+' '+unit
   const item=element('strong',value)
   if(phase){
    const badge=element('b',phase)
    badge.style.background=color
    item.prepend(badge)
   }
   readings.append(item)
   labels.push((phase?phase+' ':'')+value)
   const path=day.map((s,k)=>(k?'V':'M0 ')+y(s[field])+'H'+(k+1)*step).join('')
   paths.push('<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="2" vector-effect="non-scaling-stroke"/>')
   const dot=element('i','')
   dot.style.background=color
   dot.style.left=(slot+.5)*step+'%'
   dot.style.top=y(day[slot][field])*100/60+'%'
   track.append(dot)
  })
  const text=label+' '+labels.join(', ')
  summary.push(text)
  title.append(readings)
  track.insertAdjacentHTML('afterbegin','<svg viewBox="0 0 100 60" preserveAspectRatio="none" role="img" aria-label="'+at(slot)+', '+text+'">'+bands+
   '<path d="M0 55H100" stroke="#c1d1cd"/>'+paths.join('')+
   '<path d="M'+(slot+.5)*step+' 0V60" stroke="#213d39" vector-effect="non-scaling-stroke"/></svg>')
  if(floor)title.firstChild.append(element('small',' · from '+floor+' V'))
  track.onclick=e=>{
   const rect=track.getBoundingClientRect()
   select(Math.floor((e.clientX-rect.left)*day.length/rect.width))
  }
  box.append(title,track)
 }
 const axis=element('div','')
 axis.className='intervalAxis'
 for(const t of ['00:00','06:00','12:00','18:00','24:00'])axis.append(element('span',t))
 box.append(axis)
 const slider=element('input','')
 slider.type='range';slider.min=0;slider.max=47;slider.value=slot
 slider.className='intervalSlider'
 slider.setAttribute('aria-label','Select a half-hour reading')
 slider.setAttribute('aria-valuetext',at(slot)+' · '+summary.join(', '))
 slider.onchange=()=>{select(Number(slider.value));$('#chart .intervalSlider').focus({preventScroll:true})}
 box.append(slider)
 function select(k){inspect(pos,day[Math.max(0,Math.min(47,k))])}
 if(!spans.length)return
 const duration=spans.reduce((n,s)=>n+s.end-s.start,0)/2
 const period=spans.length===1?'From '+clock(spans[0].start)+' to '+clock(spans[0].end):'During the highlighted intervals'
 const why=$('#why')
 const supported=action==='single_status'&&rows[pos].signal==='Register check'
 const advice=supported?'Arrange a meter inspection.':duration>=2?'Check the meter’s diagnostic alerts.':'Check whether this happens again.'
 why.hidden=false
 why.replaceChildren(element('strong',duration>=2?'Possible meter registration issue':'Brief gap in recorded energy'),
  element('p',period+', voltage and current were present, but the meter recorded 0 kWh for '+duration+(duration===1?' hour':' hours')+'. '+advice))
}
function chart(r=rows[pos]){
 const k=mode==='all'?'i':mode,load=k==='load',unit=load?' kW':k==='i'?' A':' V'
 const wired=installed(r)
 const channels=load?['kw']:wired.map(p=>k+p.toLowerCase()),palette=load?['#00705f']:wired.map(p=>colors[phases.indexOf(p)])
 put('#chartTitle',load?'Demand and sanctioned load':(k==='i'?'Current':'Voltage')+' over time')
 put('#range',stamp(series[0])+' – '+stamp(series.at(-1)))
 put('#chartHint',r.meter_id+(wired.length===1?' · Phase '+wired[0]+' only. Select a point to see the reading.':' · Select a point to compare phases.'))
 const first=time(series[0]),last=time(series.at(-1))
 const x=t=>first===last?320:66+(t-first)/(last-first)*545
 const threshold=load?Number(rows[pos].sanctioned_kw):k==='v'?d.volts:action==='overload'?rows[pos].phase_limit_a:null
 const max=Math.max(...series.flatMap(s=>channels.map(c=>s[c])),threshold||0)||1
 const y=v=>166-148*v/max
 let svg='<svg viewBox="0 0 630 188" role="img" aria-label="'+(load?'Demand and sanctioned load':'Connected phase measurements over time')+'">'
 for(let i=0;i<=3;i++){
  const val=max*i/3,h=y(val)
  svg+='<path d="M66 '+h+'H611" stroke="#dfe8e3"/><text x="58" y="'+(h+5)+'" font-size="13" text-anchor="end" fill="#506a67">'+num(val)+unit+'</text>'
 }
 if(threshold!==null)svg+='<path d="M66 '+y(threshold)+'H611" stroke="#263333" stroke-dasharray="5 4"/>'
 if(action==='usage' && series.length===48)svg+='<rect x="'+x(time(series[16]))+'" y="12" width="'+(20*545/47)+'" height="154" fill="#fff1ce"/>'
 if(['phase_check','inspection'].includes(action)){
  const event=rows[pos],left=x(time(event))
  svg+='<rect x="'+left+'" y="12" width="'+Math.min(611-left,event.intervals*545/47)+'" height="154" fill="#fff1ce"/>'
 }
 channels.forEach((field,j)=>{
  svg+='<polyline fill="none" stroke="'+palette[j]+'" stroke-width="1.6" opacity=".85" points="'+series.map(s=>x(time(s))+','+y(s[field])).join(' ')+'"/>'
 })
 const cursor=x(time(r))
 const point=load?series.find(s=>s.timestamp===r.timestamp):r
 svg+='<path stroke="#153c36" stroke-width="1.5" d="M'+cursor+' 9V172"/>'
 channels.forEach((field,j)=>svg+='<circle cx="'+cursor+'" cy="'+y(point[field])+'" r="5" fill="'+palette[j]+'" stroke="white" stroke-width="1.5"/>')
 $('#chart').innerHTML=svg+'</svg>'
 $('#chart svg').onclick=e=>{
  const rect=e.currentTarget.getBoundingClientRect()
  const px=(e.clientX-rect.left)*630/rect.width
  if(['imbalance','voltage','zero','single_status','connections','overload','upgrade','phase_check','inspection','usage','dynamic'].includes(action)||action==='preview'||action==='registered'||action==='daytime'){
    const point=series.reduce((a,b)=>Math.abs(px-x(time(a)))<Math.abs(px-x(time(b)))?a:b)
    inspect(pos,point);return
  }
  let nearest=Infinity,idx=pos
  rows.forEach((s,j)=>{const delta=Math.abs(px-x(time(s)));if(s.meter_id===r.meter_id&&delta<nearest){idx=j;nearest=delta}})
  inspect(idx)
 }
 $('#legend').replaceChildren(...(load?['Demand']:wired).map((p,j)=>{const el=element('span',p),dot=element('i','');dot.className='dot';dot.style.background=palette[j];el.prepend(dot);return el}))
 if(threshold!==null)$('#legend').append(element('span','┄ '+(load?'Sanctioned ':'')+threshold+unit))
}
function predictionSteps(t){
 const predicting=t.route==='prediction'
 $('#predictionSteps').hidden=!predicting
 put('#predictionLabel',predicting?'':'TabPFN MCP')
 if(!predicting)return
 const targets={daily_kwh:'daily consumption per meter (kWh)',replacement:'meter replacement next month',
  'peak_mw + energy_mwh':'daily peak (MW) and energy (MWh)',interval_kw:'half-hour demand (kW)',
  interval_kwh:'half-hour consumption (kWh)',anomaly_type:'reading category'}
 const names={idle_days:'idle days',shared_intervals:'shared outage intervals',stalled_intervals:'intervals with unrecorded energy',age_months:'meter age',self_checks:'self-check alerts',dropouts:'communication gaps',kwh:'energy use',
  high_c:'temperature outlook',month_number:'month',prior_peak:'previous month’s peak',prior_energy:'previous month’s energy',
  slot:'time of day',last_week:'same slot last week',week_mean:'weekly average',week_max:'weekly peak',
  weekday:'weekday',lead_days:'days ahead',vr:'R voltage',vy:'Y voltage',vb:'B voltage',ir:'R current',iy:'Y current',ib:'B current'}
 const readable=k=>{
  const m=k.match(/^(.+)_(max|min|sum|mean|std)_(\d+)d$/)
  if(!m)return names[k]||k.replaceAll('_',' ')
  const unit={kw:'demand',kwh:'consumption',load_ratio:'share of sanctioned load',phase_ratio:'share of phase limit'}[m[1]]||m[1].replaceAll('_',' ')
  const stat={max:'peak',min:'minimum',sum:'total',mean:'average',std:'variation in'}[m[2]]
  return m[3]+'-day '+stat+' '+unit
 }
 const target=targets[t.target]||t.description||t.target.replaceAll('_',' ')
 put('#targetLabel','Target · '+target)
 const inputs=t.features.slice(0,2).map(readable)
 put('#featureLabel','Features · '+inputs.join(', ')+(t.features.length>inputs.length?' + '+(t.features.length-inputs.length)+' more':''))
 put('#csvLabel','Training features · Known outcomes · New inputs')
 const reused=t.cached&&!t.mcp.some(c=>c.tool==='fit')
 put('#mcpLabel',(reused?'Reuses the fitted model':'Fits the model')+' and predicts '+num(t.batch)+' rows'+(t.action==='summer'?' per target':''))
}
function handoff(t){
 const steps=$('#steps')
 steps.replaceChildren()
 const flow=$('#flow')
 flow.hidden=!t?.decision||!['lookup','prediction'].includes(t.route)
 if(!flow.hidden){
  flow.dataset.route=t.route
  predictionSteps(t)
  for(const branch of flow.querySelectorAll('.branches > div')){
   branch.setAttribute('aria-current',String(branch.classList.contains(t.route)))
  }
  put('#routeReason',t.decision.reason)
 }
 $('#trace').hidden=!t
 $('#trace').open=false
 if(!t)return
 const log=element('details','')
 log.append(element('summary','Execution log'))
 const line=(tag,body)=>{
  const row=element('div','')
  row.append(element('b','['+tag+']'),element('span',body))
  log.append(row)
 }
 if(t.decision)log.append(element('pre',JSON.stringify(t.decision,null,2)))
 steps.append(log)
 line('source',t.source?'Three years of fleet summaries':d.fleet_days?d.meters+' simulated meters · '+d.fleet_days+' days of half-hour readings':d.demo?'demo.csv · '+d.total+' readings':'Uploaded CSV · '+d.total+' rows')
 if(t.source)line('tables',t.source)
 if(t.train_end)line('history','Through '+t.train_end)
 if(t.plan)line('plan',JSON.stringify(t.plan))
 if(t.aggregation)line('combine',t.aggregation)
 const proposed={forecast_meters:'prediction',predict_tabpfn:'prediction',lookup:'lookup',clarify:'other'}[t.function]
 line('router=LLM',proposed+' · '+num(t.router_ms)+' ms')
 if(t.proposed!==t.action)line('input check',proposed+' → '+t.route)
 if(t.route==='other'){
  line('tool','None · clarify')
  return
 }
 const args={action:t.action}
 if(t.target)args.target=t.target
 line('tool',t.function+'('+JSON.stringify(args)+')')
 if(t.route==='lookup')line('pandas','Local · '+num(t.tool_ms)+' ms')
 else{
  line('model','TabPFN '+t.task+' · '+(t.cached?'reused fit':'new fit'))
  line('inputs',t.features.join(', '))
  line('rows',t.context.toLocaleString('en-US')+' training · '+t.batch.toLocaleString('en-US')+' to predict')

  for(const call of t.mcp)line('Prior Labs',call.tool+' · '+call.ms+' ms')
 }
 line('total',num(t.total_ms)+' ms · '+rows.length+' result rows')
}
$('#upload').onclick=()=>file.click()
file.onchange=()=>{
 if(!file.files.length)return
 readingSample=false;q.value='';run(false)
}
$('#reset').onclick=()=>{file.value='';readingSample=false;q.value='';run(false)}
$('form').onsubmit=e=>{e.preventDefault();run(true)}
menu.onchange=()=>{
 const option=menu.selectedOptions[0]
 if(!option.value)return
 readingSample=!file.files.length&&option.parentElement.id==='readingTasks'
 q.value=option.dataset.q
 menu.value=''
 run(true,true)
}
$('#combined').onclick=()=>{mode='all';inspect(pos,chosen)}
$('#load').onclick=()=>{mode='load';inspect(pos,chosen)}
$('#current').onclick=()=>{mode='i';inspect(pos,chosen)}
$('#voltage').onclick=()=>{mode='v';inspect(pos,chosen)}
$('#prev').onclick=()=>inspect(Number(picker.options[picker.selectedIndex-1].value))
$('#next').onclick=()=>inspect(Number(picker.options[picker.selectedIndex+1].value))
picker.onchange=()=>inspect(Number(picker.value))
$('#clear').onclick=newChat
$('#home').onclick=()=>{if(overview)show(overview)}
q.onkeydown=e=>{
 if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();run(true)}
}
$('#save').onclick=()=>{
 const cols=Object.keys(rows[0])
 const grid=[cols,...rows.map(r=>cols.map(k=>r[k]))]
 const csv=grid.map(row=>row.map(v=>'"'+String(v).replace(/^[=+@\-\t\r]/,"'$&").replaceAll('"','""')+'"').join(',')).join('\n')
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));a.download='meterlens.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),500)}
run(false)

function detail(data,r){
 if(data.trace?.action==='connections')return [r.declared_use,r.connection_type,r.sanctioned_kw?num(r.sanctioned_kw)+' kW':''].filter(Boolean).join(' · ')||'Details unavailable'
 if(r.imbalance_pct!=null)return num(+r.imbalance_pct.toFixed(1))+'% imbalance · '+r.timestamp.slice(11,16)
 if(r.estimate!=null){
  if(data.trace?.task==='classification')return (r.estimate>.999?'>99.9%':pct(r.estimate))+' likelihood'
  return num(r.estimate)+' '+(data.chart?.unit||data.trace.unit)
 }
 if(r.end_time)return r.phase+' phase · '+r.timestamp.slice(11,16)+'–'+r.end_time.slice(11,16)
 if(r.business_share!=null)return pct(r.business_share)+' daytime'
 if(r.observed!=null)return num(r.observed)+(r.phase?' A':' kW')
 return stamp(r)
}
function modelDetails(r){
 const t=d.trace
 const info={
  single_replacements:'TabPFN estimates next-month replacement risk from past technician findings. Review requires at least 50% risk, four half-hours of current without energy and two diagnostic alerts.',
  maintenance:'Past service records show which warning signs came before a meter replacement.',
  summer:'Past demand and the weather outlook help estimate daily peaks and monthly energy use.',
  maximum:'Readings through 14:00 help estimate the highest evening demand.',
  missing:'Past readings and readings around the gap help estimate missing consumption.',
  dynamic:d.chart?'Each day’s estimate uses past readings and the day of the week.':t.task==='classification'?'Past readings help estimate how likely this event is.':'Past readings help estimate the requested value.'
 }
 put('#method',info[action]||'TabPFN checks whether the reading resembles earlier examples of dips or spikes.')
 put('#featureTitle','')
 $('#inputs').replaceChildren(...t.features.filter(k=>typeof r[k]==='number').flatMap(k=>[element('dt',k.replaceAll('_',' ')),element('dd',num(r[k]))]))
}
function plotSeries(i,selected){
 const c=d.chart,r=rows[i],network=action==='summer',pred=d.trace.route==='prediction'
 const counts=$('#counts'),chartBox=$('#chart')
 counts.hidden=false
 counts.replaceChildren()
 const chip=text=>counts.append(element('span',text))
 put('#focus',r.meter_id||'All meters')
 put('#method','')
 if(pred)modelDetails(r)
 if(c.kind==='service'){
  put('#chartTitle',pred?'Replacement outlook · June':'Confirmed replacement')
  chartBox.replaceChildren()
  if(pred){
   if(action==='single_replacements')chip('For review · '+rows.length+' of '+d.trace.batch)
   else chip('Expected replacements · '+Math.round(rows.reduce((n,m)=>n+m.estimate,0)))
   chip(r.meter_id+' · '+pct(r.estimate)+' chance')
   const list=element('div','')
   list.className='service'
   for(const [k,v] of [['Age of meter',r.age_months+' months'],['Current without recorded energy',r.stalled_intervals/2+' h'],['Idle days',r.idle_days],['Shared outage',r.shared_intervals/2+' h'],['Communication gaps',r.dropouts],['Self-check alerts',r.self_checks],['Repairs',r.repairs],['Energy recorded',num(r.kwh)+' kWh']]){
    const line=element('div','')
    line.append(element('span',k),element('strong',v))
    list.append(line)
   }
   chartBox.append(list)
  }else chip(r.meter_id+' · '+r.timestamp)
  put('#legend',pred?'May service record':'Technician-confirmed defect')
  put('#range','')
  put('#chartHint',action==='single_replacements'?'Check the register and diagnostic history before deciding on replacement.':pred?'Use the fleet estimate for spare stock planning. Check individual meters before authorising replacement.':'Replacement recorded in the maintenance log.')
  return
 }
 const past=c.past?.[i]||[],future=c.values[i],vals=past.concat(future)
 const labels=(c.past_dates||[]).concat(c.dates)
 const j=selected??(past.length+future.indexOf(Math.max(...future)))
 if(network){
  summerSlot=j
  chip('June · '+num(rows.reduce((a,b)=>a+b.energy_mwh,0))+' MWh')
  chip('Peak · '+num(Math.max(...vals))+' MW')
  put('#chartTitle','Daily peak demand · June 2025')
 }else{
  chip(r.meter_id+' · '+detail(d,r))
  put('#chartTitle',c.kind==='daily'?'Daily consumption':action==='maximum'?'Evening demand':'Missing consumption')
 }
 if(c.kind==='daily'&&c.peak_kw){
  daySummary(r.meter_id,labels[j],vals[j],c.peak_kw[i][j])
 }
 const high=Math.max(...vals,0.001)*1.1
 const x=k=>74+536*k/Math.max(1,vals.length-1)
 const y=v=>196-174*v/high
 let svg='<svg class="forecast" viewBox="0 0 650 238" role="img" aria-label="Time series in '+c.unit+'">'
 for(let k=0;k<=4;k++){
  let v=k*high/4
  svg+='<path stroke="#dfe8e3" d="M74 '+y(v)+'H610"/><text x="66" y="'+(y(v)+4)+'" text-anchor="end">'+num(+v.toFixed(2))+'</text>'
 }
 for(const k of new Set([0,Math.floor((vals.length-1)/2),vals.length-1])){
  svg+='<text x="'+x(k)+'" y="220" text-anchor="middle">'+labels[k]+'</text>'
 }
 for(const forecast of [false,true]){
  const points=vals.flatMap((v,k)=>((pred&&k>=past.length)===forecast||forecast&&pred&&k===past.length-1)?[x(k)+','+y(v)]:[])
  svg+='<polyline points="'+points.join(' ')+'" fill="none" stroke="'+(forecast?'#b45618':'#00705f')+'" stroke-width="2.6" stroke-dasharray="'+(forecast?'6 4':'none')+'"/>'
 }
 svg+='<path stroke="#657b76" d="M'+x(j)+' 10V196"/>'
 vals.forEach((v,k)=>svg+='<circle cx="'+x(k)+'" cy="'+y(v)+'" r="'+(j===k?6:3)+'" fill="'+(pred&&k>=past.length?'#b45618':'#00705f')+'"><title>'+labels[k]+' · '+num(v)+' '+c.unit+'</title></circle>')
 chartBox.innerHTML=svg+'</svg>'
 $('#chart svg').onclick=e=>{
  const box=e.currentTarget.getBoundingClientRect()
  plotSeries(i,Math.max(0,Math.min(vals.length-1,Math.round(((e.clientX-box.left)*650/box.width-74)*(vals.length-1)/536))))
 }
 put('#range',labels[j]+' · '+num(vals[j])+' '+c.unit+(network?' · '+num(rows[j].energy_mwh)+' MWh':''))
 put('#legend',(past.length||!pred?'━ Recorded   ':'')+(pred?'┄ Estimated ':'')+' · '+c.unit)
 put('#chartHint',network?'Select a day to see peak demand and total energy.':(pred&&c.kind==='daily'?'The dotted line starts on '+c.dates[0]+'. ':'')+'Select a point to see its value.')
}
