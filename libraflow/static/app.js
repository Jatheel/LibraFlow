const $=id=>document.getElementById(id);let state={},tab='borrow',selected='',catalogSet=false;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pendingCommands=new Map();
let commandError='',submitting=false;
function showError(message){$('error').hidden=!message;$('error').textContent=message;}
async function cmd(kind,args={}){
  commandError='';
  try{
    const command_id=crypto.randomUUID();
    const response=await fetch('/api/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,args,command_id})});
    const data=await response.json();
    if(!response.ok)throw Error(data.error||response.statusText);
    const receipt=await new Promise(resolve=>pendingCommands.set(data.command_id,resolve));
    if(receipt.status==='failed')throw Error(receipt.error);
  }catch(e){
    commandError=e.message;
    showError(commandError);
  }
}
document.querySelectorAll('[data-cmd]').forEach(b=>b.onclick=()=>cmd(b.dataset.cmd));document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;document.querySelectorAll('.tab').forEach(s=>s.hidden=s.id!==tab);document.querySelectorAll('[data-tab]').forEach(n=>n.classList.toggle('selected',n===b));$('heading').textContent=b.textContent.trim();draw()});$('speed').onchange=e=>cmd('speed',{speed:+e.target.value});$('speed').oninput=e=>$('speedValue').textContent=e.target.value;$('resetBase').onclick=()=>cmd('reset',{baseline:true});
async function borrowCommand(kind,args){
  if(submitting)return;
  submitting=true;drawBorrow();
  await cmd(kind,args);
  submitting=false;drawBorrow();
}
$('request').onsubmit=e=>{
  e.preventDefault();
  const preferred=+$('preferred').value,minimum=+$('minimum').value;
  if(minimum>preferred){showError('Minimum acceptable days must be within the requested loan period.');return;}
  borrowCommand('borrow',{book:$('book').value,preferred,minimum,wait:+$('wait').value,interactive:true});
};
function borrowDecision(action){
  const reader=state.agents.find(agent=>agent.name===state.last_borrow);
  if(reader?.availability)borrowCommand('borrow-decision',{action,run_id:state.run_id,name:reader.name,choice:reader.availability.id});
}
$('acceptBorrow').onclick=()=>borrowDecision('accept');
$('searchBorrow').onclick=()=>borrowDecision('alternatives');
$('cancelBorrow').onclick=()=>borrowDecision('cancel');
$('pauseBorrow').onclick=()=>cmd('pause');$('resumeBorrow').onclick=()=>cmd('play',{resume_borrow:true});$('returnBorrow').onclick=()=>cmd('return-flow');$('showEvidence').onclick=()=>{document.querySelector('[data-tab="messages"]').click();$('filter').value=state.last_borrow||'';drawMessages();};
$('loadScenario').onclick=()=>cmd('reset',{scenario:$('scenario').value,baseline:state.baseline});
$('runMilestone').onclick=()=>cmd('milestone',{name:$('milestone').value});
function drawScenario(){
  if(!$('scenario').options.length){
    $('scenario').add(new Option('Manual','manual'));
    for(const name of Object.keys(state.presets))$('scenario').add(new Option(name.replaceAll('-',' '),name));
    for(const [key,label] of Object.entries(state.milestones))$('milestone').add(new Option(label,key));
  }
  $('scenarioStatus').textContent=[state.scenario_status,state.milestone_result].filter(Boolean).join(' · ');
}
$('benchmark').onclick=()=>cmd('benchmark');$('filter').oninput=drawMessages;$('performative').onchange=drawMessages;
$('failSpecific').onclick=()=>{if($('failTarget').value)cmd('fail',{name:$('failTarget').value})};$('delaySpecific').onclick=()=>{if($('borrowerTarget').value)cmd('delay',{name:$('borrowerTarget').value,hours:48})};$('extendSpecific').onclick=()=>{if($('borrowerTarget').value)cmd('extend',{name:$('borrowerTarget').value})};
function options(el,items,placeholder){let prev=el.value,html=`<option value="">${esc(placeholder)}</option>`+items.map(a=>`<option value="${esc(a.name)}">${esc(a.name)}</option>`).join('');if(el.innerHTML!==html){el.innerHTML=html;if(items.some(a=>a.name===prev))el.value=prev}}
function draw(){if(!state.agents)return;let a=state.agents,m=state.metrics;$('transport').textContent=(state.transport==='spade'?'SPADE / XMPP':'Local async transport')+(state.baseline?' · Baseline':' · MAS');$('clock').textContent=`Day ${Math.floor(state.hour/24)+1} · ${String(state.hour%24).padStart(2,'0')}:00`;$('runStatus').textContent=state.running?'RUNNING':'PAUSED';showError(commandError||state.error||state.errors.join('; '));if(!catalogSet){$('book').innerHTML=Object.entries(state.catalog).map(([k,v])=>`<option value="${esc(k)}">${esc(k+' · '+v)}</option>`).join('');catalogSet=true}if(tab==='overview'){drawScenario();$('stats').innerHTML=[['Active agents',m.active],['Requests fulfilled',m.fulfilled+' / '+m.requests],['Average wait',m.average_wait+'h'],['Reservation conflicts',m.conflicts]].map(([k,v])=>`<div class="stat"><span>${k}</span><b>${esc(v)}</b></div>`).join('');$('floor').innerHTML=a.filter(x=>x.role==='section').map(s=>{let copies=Object.values(s.copies),available=copies.filter(b=>b.status==='available').length;return `<div class="section"><div class="sectiontop">${esc(s.name.toUpperCase())}<span>${s.online?esc(s.demand)+' demand':'OFFLINE'}</span></div><div class="shelves">${copies.map(b=>`<div title="${esc(b.title+' · '+b.status)}" class="shelf ${b.status==='on-loan'?'loan':b.status==='returned'?'return':''} ${s.online?'':'offline'}"><i></i><i></i><i></i></div>`).join('')}</div><div class="sectionmeta"><span>${available}/${copies.length} physically available</span><span>${Object.values(s.reservations).filter(r=>r.status==='reserved').length} reserved</span></div></div>`}).join('');$('desks').innerHTML=a.filter(x=>['lending','return'].includes(x.role)).map(x=>`<div class="desk"><b>${esc(x.name.replace('_',' '))}</b><small>${x.online?'Queue '+x.queue+' · Completed '+x.completed:'Offline'}</small></div>`).join('');$('workload').innerHTML=a.filter(x=>x.role==='librarian').map(x=>`<div class="desk"><b>${esc(x.name)}</b><small>${x.online?Math.round(x.workload*100)+'% · '+esc(x.state):'Offline'}</small><div class="bar"><i style="width:${Math.round(x.workload*100)}%"></i></div></div>`).join('');$('readers').innerHTML=a.filter(x=>x.role==='reader').map(x=>`<div class="reader ${esc(x.state)}"><b>${esc(x.name)} · ${esc(x.need.book)}</b>${esc(x.state)}${x.agreement?' · '+x.agreement.days+'d':''}</div>`).join('')||'<p>No readers yet. Load demo requests or add a reader.</p>';$('events').innerHTML=state.events.slice(-10).reverse().map(x=>`<div class="eventrow"><span>H${x.hour}</span><b>${esc(x.kind)}</b><div>${esc(x.detail)}</div></div>`).join('')||'<p>No events yet.</p>';options($('failTarget'),a.filter(x=>x.online&&['section','directory','librarian','lending','return'].includes(x.role)),'Choose agent');options($('borrowerTarget'),a.filter(x=>x.state==='borrowed'),'Choose borrower')}
if(tab==='borrow')drawBorrow();if(tab==='messages')drawMessages();if(tab==='agents')drawAgents();if(tab==='analytics')drawAnalytics()}
let messageRenderKey='';function drawMessages(){if(!state.messages)return;let key=state.output+'|'+state.metrics.messages+'|'+$('filter').value+'|'+$('performative').value;if(key===messageRenderKey)return;messageRenderKey=key;let f=$('filter').value.toLowerCase(),p=$('performative').value;let rows=state.messages.filter(m=>(!p||m.performative===p)&&JSON.stringify(m).toLowerCase().includes(f));$('messageCount').textContent=state.metrics.messages+' total';let open=new Set([...$('messagesBody').querySelectorAll('details[open]')].map(x=>x.querySelector('summary').textContent));$('messagesBody').innerHTML=rows.slice(-100).reverse().map(m=>`<tr><td>${m.time}</td><td>${esc(m.sender)} → ${esc(m.receiver)}${'<small>'+esc(m.status)+'</small>'}</td><td><b>${esc(m.performative.toUpperCase())}</b></td><td><details><summary>${esc(m.protocol)} · ${esc(m.thread)}</summary><code>${esc(JSON.stringify(m.content))}</code></details></td></tr>`).join('')||'<tr><td colspan="4">No matching messages.</td></tr>'; $('messagesBody').querySelectorAll('details').forEach(x=>{if(open.has(x.querySelector('summary').textContent))x.open=true})}
function drawAgents(){let a=state.agents;if(!selected||!a.some(x=>x.name===selected))selected=a[0].name;$('agentList').innerHTML=a.map(x=>`<button class="agentbtn ${x.name===selected?'selected':''}" data-agent="${esc(x.name)}">${esc(x.name)}<small>${esc(x.role)} · ${x.online?esc(x.state):'offline'}</small></button>`).join('');document.querySelectorAll('[data-agent]').forEach(b=>b.onclick=()=>{selected=b.dataset.agent;drawAgents()});let x=a.find(a=>a.name===selected);$('agentTitle').textContent=x.name;$('agentDescription').textContent=x.role+' · '+(x.online?x.state:'offline');$('agentSummary').textContent=x.reason;$('agentDetails').textContent=JSON.stringify(x,null,2)}
function drawAnalytics(){let m=state.metrics;$('metrics').innerHTML=Object.entries(m).map(([k,v])=>`<div class="metric"><span>${esc(k.replaceAll('_',' '))}</span><b>${esc(v)}</b></div>`).join('');$('benchmark').disabled=state.benchmark_running;$('benchmark').textContent=state.benchmark_running?'Experiments running…':'Run paired experiments';$('output').textContent='Run data: '+state.output;let r=state.comparison||[];$('comparison').innerHTML=r.length?'<h3>Measured paired results (local transport)</h3><div class="tablewrap"><table><thead><tr><th>Seed</th><th>Mode</th><th>Fulfilled %</th><th>Mean wait h</th><th>Messages</th><th>Conflicts</th></tr></thead><tbody>'+r.map(x=>`<tr><td>${x.seed}</td><td>${x.mode}</td><td>${x.fulfillment}</td><td>${x.average_wait}</td><td>${x.messages}</td><td>${x.conflicts}</td></tr>`).join('')+'</tbody></table></div>':'<p>No comparison data yet.</p>'}

function day(hour){
  return `Day ${Math.floor(hour/24)+1}, ${String(hour%24).padStart(2,'0')}:00`;
}
function loanDays(days){return `${days} ${days===1?'day':'days'}`;}
function title(book){return state.catalog[book]||book;}

function plain(message){
  const {content:c,performative:p,protocol,sender,receiver,status}=message;
  if(status==='failed')return `The message from ${sender} to ${receiver} failed`;
  if(protocol==='libraflow-directory'){
    return p==='query-ref'?`${sender} looks for ${c.role} agents`:`Directory reports available ${c.role} agents`;
  }
  if(protocol==='fipa-contract-net'){
    if(p==='cfp')return `${sender} asks ${receiver} to ${c.type==='shelve'?'reshelve':'retrieve'} the book`;
    if(p==='propose')return `${sender} submits a task bid (cost ${c.cost})`;
    if(p==='accept-proposal')return `${sender} awards the task to ${receiver}`;
    if(p==='inform')return `${sender} reports task completion`;
    if(p==='reject-proposal')return `${sender} declines a competing bid`;
  }
  if(protocol==='libraflow-loan-v1'){
    if(c.event==='availability'){
      if(p==='refuse')return `${sender} has no eligible copy with a known availability date`;
      return `${sender} offers ${title(c.book)} for ${loanDays(c.days)}. ${c.future?'Expected from '+day(c.start):'Available now'}`;
    }
    if(p==='cfp')return `${sender} asks ${receiver} for ${loanDays(c.preferred)}`;
    if(p==='propose')return `${sender} ${c.copy_id?'offers':'requests'} ${loanDays(c.days)}`;
    if(p==='accept-proposal')return `${sender} accepts the offer`;
    if(c.event==='reserved')return `${sender} confirms the reservation for ${day(c.start)}`;
    if(c.event==='ready')return 'The book is ready for checkout';
    if(p==='refuse')return `${sender} cannot supply an eligible offer`;
  }
  if(c.event==='borrow-decision'){
    return {accept:'You accepted the offer',alternatives:'You requested an alternative title',cancel:'You cancelled the request'}[c.action];
  }
  if(c.event==='checked-out')return `Checkout completed by ${sender}`;
  if(c.event==='returned')return `Book return confirmed by ${sender}`;
  if(c.event==='checkout')return `${sender} requests checkout`;
  return c.reason?`${sender} reports: ${c.reason}`:`${sender} → ${receiver}: ${p}`;
}

function borrowOutcome(reader){
  const {availability,agreement,need,state:phase}=reader;
  if(availability){
    const {offer,alternatives,notice}=availability;
    const update=notice?`<p>${esc(notice)}</p>`:'';
    if(!offer){
      return alternatives?`<b>No related title is currently available</b>${update}<p>Cancel this request to choose another title from the catalog.</p>`:
        `<b>Currently unavailable</b>${update}<p>The agents could not find a feasible availability date for this title.</p>`;
    }
    const short=offer.days<need.preferred;
    const heading=offer.future?'Expected availability: '+day(offer.start):short?'A shorter loan is available now':'Available now';
    const period=short?`${loanDays(offer.days)} offered · ${loanDays(need.preferred)} requested`:loanDays(offer.days);
    return `<b>${heading}</b>${update}<p>${esc(title(offer.book))} · ${period}</p>`;
  }
  if(phase==='cancelled')return '<b>Request cancelled</b>';
  if(phase==='unmet')return '<b>Checkout could not be completed</b>';
  if(agreement){
    if(phase==='borrowed')return `<b>Book borrowed</b><p>${esc(title(agreement.book))} · ${loanDays(agreement.days)} · Due ${day(agreement.end)}</p>`;
    if(phase==='completed')return '<b>Book returned</b>';
    if(phase==='returning')return '<b>Processing return</b>';
    const detail=state.hour<agreement.start?`Expected availability: ${day(agreement.start)}`:agreement.ready?'Ready for checkout':'Arranging retrieval';
    return `<b>Reservation confirmed</b><p>${esc(title(agreement.book))} · ${loanDays(agreement.days)} · ${detail}</p>`;
  }
  return phase==='accepting'?'<b>Confirming your offer</b><p>The section agent is rechecking availability.</p>':
    '<b>Checking availability</b>';
}

let traceKey='',outcomeHtml='';
function drawBorrow(){
  const reader=state.agents?.find(agent=>agent.name===state.last_borrow);
  const availability=reader?.availability,offer=availability?.offer,phase=reader?.state;
  const terminal=['borrowed','completed','unmet','cancelled'].includes(phase);
  const active=reader&&!terminal;
  $('submitBorrow').disabled=submitting||!!active||!state.agents;
  $('borrowSubtitle').textContent=reader?`${title(reader.need.book)} · ${loanDays(reader.need.preferred)} requested`:'';
  $('borrowStatus').textContent=availability?(offer?'APPROVAL NEEDED':'UNAVAILABLE'):
    ({borrowed:'BORROWED',completed:'RETURNED',unmet:'UNAVAILABLE',cancelled:'CANCELLED',reserved:'RESERVED'}[phase]||
      (active?'PROCESSING':'READY'));
  const html=reader?borrowOutcome(reader):submitting?'Checking availability…':'Select a book to check availability.';
  if(outcomeHtml!==html){outcomeHtml=html;$('borrowOutcome').innerHTML=html;}
  $('borrowOutcome').className='outcome '+(phase==='unmet'||(availability&&!offer)?'outcome-failed':phase==='borrowed'?'outcome-success':'');
  $('borrowChoices').hidden=!availability;
  $('acceptBorrow').hidden=!offer;
  $('acceptBorrow').textContent=offer?.future?'Reserve for this date':offer?.days<reader?.need.preferred?'Accept shorter loan':'Borrow now';
  $('searchBorrow').hidden=!availability||availability.alternatives;
  for(const id of ['acceptBorrow','searchBorrow','cancelBorrow'])$(id).disabled=submitting;
  $('pauseBorrow').hidden=!active||!state.running||!!availability;
  $('resumeBorrow').hidden=!active||state.running||!!availability;
  $('resumeBorrow').textContent=phase==='reserved'?'Continue to checkout':'Resume simulation';
  $('returnBorrow').hidden=phase!=='borrowed'||state.running;
  $('showEvidence').hidden=!reader;

  const messages=state.borrow_messages||[];
  const key=messages.map(m=>m.message_id+'|'+m.status).join(',');
  if(key===traceKey)return;
  traceKey=key;
  const trace=$('borrowTrace');
  const opened=new Set([...trace.querySelectorAll('details[open]')].map(item=>item.dataset.key));
  trace.innerHTML=messages.slice(-35).reverse().map(m=>`<details data-key="${esc(m.message_id)}"${opened.has(m.message_id)?' open':''}>
    <summary><span class="trace-hour">H${m.time}</span> ${esc(plain(m))}</summary>
    <code>${esc(`${m.status} · ${m.performative.toUpperCase()} · ${m.sender} → ${m.receiver} · ${m.protocol} · ${m.thread}\n${JSON.stringify(m.content)}`)}</code>
  </details>`).join('')||'<p>No messages yet.</p>';
}

async function poll(){
  try{
    state=await(await fetch('/api/state')).json();
    for(const [id,resolve] of pendingCommands){
      const receipt=state.commands?.[id];
      if(receipt && receipt.status!=='queued'){
        pendingCommands.delete(id);
        resolve(receipt);
      }
    }
    draw();
  }catch(e){showError('Connection lost: '+e.message);}
  setTimeout(poll,500);
}
poll();
