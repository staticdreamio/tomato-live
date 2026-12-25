import { icon } from './icons.js';
import { displayMap, resetMap } from './map.js';
import { connectChecks } from './bonus.js';

const $ = id => document.getElementById(id);
const menu = [
  { name: 'Margherita pizza', shop: 'Pali Pizza Co.', price: 349 },
  { name: 'Paneer burger', shop: 'Bandra Buns', price: 249 },
  { name: 'Chicken biryani', shop: 'Biryani House', price: 399 }
];
const currency = amount => '₹' + amount.toLocaleString('en-IN');
const stepNames = ['Placed','Paid','Ready','Assigned','Picked up','Delivered'];
const stepIcons = ['bag','payment','shop','helmet','box','house'];
const stages = { PLACED:0, ACCEPTED:1, READY:2, PICKED_UP:4, DELIVERED:5 };
const labels = {PLACED:'Placed', ACCEPTED:'Preparing', READY:'Ready', PICKED_UP:'In transit', DELIVERED:'Delivered', CANCELLED:'Cancelled'};
const logTitles = {...labels, ACCEPTED:'Restaurant accepted', paid:'Mock payment confirmed', offered:'Offer sent', assigned:'Rider assigned', expired:'Offer expired', no_candidate:'No eligible rider', PICKED_UP:'Picked up'};
const defaultState = () => ({item:0,quantity:1,scenario:'standard',messages:[],events:[],offer:null,first:null,key:crypto.randomUUID(),progress:0});
const storageKey='tomato-demo-v1';
function restore(){
  try { return JSON.parse(sessionStorage.getItem(storageKey)) || defaultState(); }
  catch { return defaultState(); }
}
let state=restore();
let auto=false, busy=false, nextAt=0, polling=false, asking=false, refreshing=false;
let connected=false, stream=null, timeOffset=0, awaitingRejection=false, unavailable=false;
let heartbeat;
let online=navigator.onLine, checkingOffers=false, serviceReady=false;
let healthMessage='', healthTimer, probe, failures=0, retryAt=0;
const transient=error=>error instanceof TypeError || error.name==='TimeoutError' ||
  [502,503,504].includes(error.status);
function connectionNote(){
  const text=healthMessage||(!online?'Offline. The server clock keeps running.':
    checkingOffers?'Checking for a new rider offer after a connection interruption…':'');
  $('recovery').hidden=!text;
  $('retry-health').hidden=(!healthMessage&&online)||Date.now()<retryAt;
  if($('recovery-message').textContent!==text)$('recovery-message').textContent=text;
}
const store=()=>{try {sessionStorage.setItem(storageKey, JSON.stringify(state));} catch {/* Storage may be disabled. */}};
const customer = () => state.group?.customers[0];
const riderIndex = () => state.group?.riders.findIndex(a=>a.id===state.order?.rider_id) ?? -1;
const orderPath = () => '/api/orders/'+state.order.id;
const riderPath = index => '/api/riders/'+state.group.riders[index].id;
const terminal = () => ['DELIVERED','CANCELLED'].includes(state.order?.status);
// The HTTP Date header has second precision. Keep the display within the actual offer window.
const secondsLeft = () => Math.min(30, Math.max(0, Math.ceil((Date.parse(state.offer.deadline) - Date.now() - timeOffset)/1000)));
const riderName = index => index===0?'Rider A':'Rider B';

function toast(message=''){
  $('error').textContent=message;
  $('error').hidden=!message;
}
function fail(error) {
  auto=false;
  if(state.group && [401,403,404].includes(error.status)){
    unavailable=true;
    connected=false;
    stream?.abort();
  }
  toast(error.message || 'Unable to reach the service. Retry the step or reset this demo.');
  render();
}

async function request(path, actor, body, headers={}, check=false) {
  const startup=path.startsWith('/demo/session');
  if (actor) headers.Authorization='Bearer '+actor.token;
  if (body!=null) headers['Content-Type']='application/json';
  // AbortSignal.timeout isn't present in some embedded browsers.
  const ctrl=new AbortController();
  const timeout=setTimeout(()=>ctrl.abort(),startup?90000:path.endsWith('/offers')?5000:16000);
  let response,result;
  try{
    response=await fetch(path,{
      method:body===undefined?'GET':'POST', headers, signal:ctrl.signal,
      body:body==null?undefined:JSON.stringify(body)
    });
    result=await response.json().catch(error=>{
      if(ctrl.signal.aborted||response.ok)throw error;
      return {};
    });
  }catch(error){
    if(ctrl.signal.aborted)throw new DOMException('Request timed out','TimeoutError');
    throw error;
  }finally{clearTimeout(timeout)}
  if(!response.ok){
    const text=response.status===429 ?
      'Limit reached. Try again in '+response.headers.get('Retry-After')+' seconds.' :
      [401,403,404].includes(response.status) ?
        'This demo session is unavailable. Reset to start a fresh order.' :
        (result.error?.message || 'Service unavailable')+'. Retry or reset the demo.';
    throw Object.assign(new Error(text),{status:response.status,retryAfter:response.headers.get('Retry-After')});
  }
  if(check && response.status!==200)throw new Error('Unexpected response from the checks service.');
  if(!check && path.endsWith('/offers') && response.headers.has('date')){
    timeOffset=Date.parse(response.headers.get('date'))+500-Date.now();
  }
  return result;
}
connectChecks((path,actor,body,headers)=>request(path,actor,body,headers,true));
function showConnection(label,message='',ready=false){
  $('connection').textContent=label;
  $('connection').className='connection'+(ready?' online':message?' offline':'');
  healthMessage=message;
  connectionNote();
}

// Only this anonymous read is retried. A manual check supersedes a hung read,
// and the old response may never change the state of a newer probe.
async function health(force=false){
  if(probe&&!force)return;
  clearTimeout(healthTimer);
  if(Date.now()<retryAt){
    healthTimer=setTimeout(health,retryAt-Date.now());
    return;
  }
  probe?.abort();
  const current=probe=new AbortController();
  if(!serviceReady)showConnection('Checking…');
  const wake=setTimeout(()=>{
    if(current===probe)showConnection('Waking up…','The service is taking a little longer to respond.');
  },3500);
  const timeout=setTimeout(()=>current.abort(),12000);
  let ready=false, message='Cannot reach the delivery service.', retryAfter=0;
  try{
    const response=await fetch('/health',{
      cache:'no-store',headers:{Accept:'application/json'},signal:current.signal
    });
    const status=await response.json().catch(error=>{
      if(current.signal.aborted)throw error;
      return null;
    });
    ready=response.status===200&&status?.worker===true&&status?.failed_jobs===0;
    if(response.status===429){
      retryAfter=Math.ceil(Number(response.headers.get('Retry-After')))||30;
      message='The service is limiting requests.';
    }else if(status?.worker===false||status?.failed_jobs>0||status?.error?.message==='Worker unhealthy'){
      message='The delivery worker is not ready.';
    }else if(status?.error?.message==='Database unavailable'){
      message='The order database is temporarily unavailable.';
    }else if(!ready){
      message=response.ok?'The service did not return a valid health check.':
        'The service is temporarily unavailable (HTTP '+response.status+').';
    }
  }catch{
    if(current.signal.aborted)message='The service did not respond in time.';
  }finally{clearTimeout(wake);clearTimeout(timeout)}
  if(probe!==current)return;
  probe=null;
  serviceReady=ready;
  let delay=30;
  if(ready){
    failures=0;online=true;
    showConnection('System online','',true);
  }else{
    delay=Math.max(retryAfter,Math.min(30,2**Math.min(++failures,5)));
    if(retryAfter>0)retryAt=Date.now()+retryAfter*1000;
    showConnection(online?'Not ready':'Offline',message+' Checking again in '+delay+' s.');
  }
  healthTimer=setTimeout(health,delay*1000);
  render();
}
$('retry-health').onclick=()=>health(true);

function openModal(title, html){
  $('modal-title').textContent=title;
  $('contents').innerHTML=html;
  $('modal').showModal();
}
$('close').onclick=()=>$('modal').close();
$('modal').onclick=e=>{if(e.target===$('modal'))$('modal').close()};
$('help').onclick=()=>openModal('How the demo works',`
  <p>Select a meal and run an automated delivery, or use the order button to advance one step at a time.</p>
  <p><b>Standard</b> assigns the closest rider. <b>Rider timeout</b> lets the first offer expire after 30 seconds before a second rider takes over. Offer clocks keep running while automation is paused.</p>
  <p>The map is a schematic of Bandra. Positions are simulated and sent to the live service. The ETA uses straight-line distances and a pickup allowance.</p>
  <p>After assignment, choose <b>Pause rider updates</b> to stop movement and location updates. Tracking stays connected. After 60 seconds without a location update, ask about the delay. Resume rider updates, then resume the demo.</p>
  <p>Open <b>Checks</b> to test surge dispatch, a two-stop route and customer support limits in a separate session.</p>
  <p>Each run has its own test accounts. No real payment or delivery occurs. Reset to start another order.</p>`);
$('menu').onclick=()=>{
  openModal('Choose a meal',menu.map((item,index)=>`
    <button class="menu-option ${state.item===index?'selected':''}">
      <span class="picture" style="background-position:${index*50}% center"></span>
      <span><b>${item.name}</b><small>${item.shop} · ${currency(item.price)}</small></span>
      ${state.item===index?icon('check'):''}
    </button>`).join(''));
  document.querySelectorAll('.menu-option').forEach((button,i)=>{
    button.onclick=()=>{state.item=i;state.quantity=1;$('modal').close();store();render()};
  });
};
$('more').onclick=()=>{state.quantity++;store();render()};
$('less').onclick=()=>{state.quantity--;store();render()};
$('scenario').onchange=e=>{state.scenario=e.target.value;store();render()};

function view(name){
  const demo=name==='demo';
  $('title').textContent=demo?'Delivery simulator':name==='checks'?'Live checks':'Activity';
  $('demo').hidden=!demo;
  $('activity').hidden=name!=='activity';
  $('checks').hidden=name!=='checks';
  $('run-checks').hidden=name!=='checks';
  document.querySelector('.actions').hidden=name==='checks';
  document.querySelectorAll('nav button').forEach(button=>{
    if(button.dataset.view===name)button.setAttribute('aria-current','page');
    else button.removeAttribute('aria-current');
  });
  if(name==='activity')refreshLog();
  if(demo){
    $('messages').scrollTop=$('messages').scrollHeight;
    render();
  }
  window.scrollTo({top:0,behavior:'instant'});
}
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view));

function dispatchSummary(){
  const panel=$('dispatch-summary');
  const ready=state.events.find(e=>e.kind==='READY');
  const offers=state.events.filter(e=>e.kind==='offered');
  const expired=state.events.filter(e=>e.kind==='expired');
  const winner=state.events.find(e=>e.kind==='assigned');
  panel.hidden=!ready;
  panel.replaceChildren();
  if(!ready)return;
  const who=e=>{
    const i=state.group.riders.findIndex(r=>r.id===e.detail?.r);
    return i<0?'A rider':riderName(i);
  };
  const text=document.createElement('p');
  const heading=document.createElement('h3');
  heading.textContent=winner?who(winner)+' accepted the delivery':'Dispatch decisions';
  const explanation=[];
  if(expired.length){
    explanation.push(who(expired[0])+' missed the 30-second window. The reservation was released.');
    if(state.lateCode===409)explanation.push('The server rejected the late acceptance (HTTP 409).');
  }
  const latest=offers.at(-1);
  const decision=latest?.detail;
  if(decision&&decision.pressure>decision.free&&decision.radius>offers[0].detail.radius){
    explanation.push('Demand exceeded available local slots, so dispatch widened the search to '+(decision.radius/1000)+' km.');
  }else if(winner)explanation.push(who(winner)+' kept the same slot on acceptance.');
  else if(terminal())explanation.push('Dispatch ended without an assignment.');
  else if(latest&&!expired.some(e=>e.detail.offer_id===latest.detail.offer_id))
    explanation.push('A slot is reserved for '+who(latest)+' until acceptance or expiry.');
  else explanation.push('Dispatch is looking for a nearby rider with a fresh location and a free slot.');
  text.textContent=explanation.join(' ');
  const stats=document.createElement('dl');
  const add=(label,value)=>{
    const cell=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=label;dd.textContent=value;cell.append(dt,dd);stats.append(cell);
  };
  add('Offers sent',offers.length);
  add('Expired',expired.length);
  if(offers.length){
    const ms=Date.parse(offers[0].at)-Date.parse(ready.at);
    add('Ready to first offer',ms<1000?ms+' ms':(ms/1000).toFixed(2)+' s');
  }
  if(latest?.detail.radius)add('Last search radius',(latest.detail.radius/1000)+' km');
  panel.append(heading,text,stats);
}

function drawLog(){
  dispatchSummary();
  $('log-info').textContent=state.order?
    'Order #'+state.order.id.slice(-6).toUpperCase()+' · Times in your time zone':
    'Start a delivery to see order, payment and dispatch events here.';
  const rows=state.events.map(event=>{
    const row=document.createElement('li');
    const stamp=document.createElement('time');
    stamp.textContent=new Date(event.at).toLocaleTimeString(undefined,{hour12:false});
    const details=document.createElement('div');
    const title=document.createElement('b');
    title.textContent=logTitles[event.kind] || event.kind;
    const rider=state.group.riders.findIndex(r=>r.id===event.detail?.r);
    const meta=document.createElement('small');
    if(rider!==-1){
      const m=event.detail.meters;
      meta.textContent=riderName(rider)+(m!=null?' · '+(m/1000).toFixed(2)+' km from pickup':'');
      if(event.kind==='offered'&&event.detail.slot!=null)
        meta.textContent+=' · Slot '+event.detail.slot+' reserved for up to 30 s';
      if(event.kind==='expired')meta.textContent+=' · Capacity released';
    }
    details.append(title,meta);
    row.append(stamp,details);
    return row;
  });
  $('events').replaceChildren(...rows.reverse());
}
async function refreshLog(){
  if(!state.order)return;
  const run=state;
  try{
    const {events}=await request('/demo/orders/'+run.order.id+'/events',customer());
    if(state!==run || events.length<run.events.length)return;
    run.events=events;
    store();drawLog();
  }catch(err){
    if(run===state&&!$('activity').hidden)$('log-info').textContent=err.message;
  }
}

function localStamp(value){
  if(!value || !Number.isFinite(Date.parse(value)))return null;
  const date=new Date(value);
  const stamp=document.createElement('time');
  stamp.dateTime=value;
  stamp.title=date.toLocaleString();
  stamp.textContent=date.toLocaleTimeString(undefined,{hour12:false});
  return stamp;
}

// A narrower transcript wraps the same reply onto more lines. Keep the end
// visible unless the reader scrolled back to inspect an earlier answer.
const transcript=$('messages');
const atBottom=()=>transcript.scrollHeight-transcript.scrollTop-transcript.clientHeight<20;
let followReplies=true;
transcript.onscroll=()=>{if(transcript.clientHeight)followReplies=atBottom()};
new ResizeObserver(()=>{
  if(followReplies)transcript.scrollTop=transcript.scrollHeight;
}).observe(transcript);

function drawMessages(){
  const box=transcript;
  const bottom=atBottom();
  const latest=state.messages.findLastIndex(m=>m.type==='reply');
  box.replaceChildren(...state.messages.map(({text,type,tools,reason,time,seen,expired},index)=>{
    const p=document.createElement('p');
    p.textContent=text;
    p.className=type;
    if(!tools?.length)return p;
    for(const [event,label,value] of [
      ['seen','Last rider update',seen],
      ['expired',reason==='OFFER_TIMEOUT'?'Offer expired':'Earlier offer expired',expired]
    ]){
      const stamp=localStamp(value);
      if(!stamp)continue;
      stamp.dataset.event=event;
      const line=document.createElement('small');
      line.append(label,stamp);
      p.append(line);
    }
    const group=document.createElement('div');
    if(index<latest){
      const prior=document.createElement('small');
      prior.className='prior-reply';
      prior.textContent='Earlier reply';
      const checked=localStamp(time);
      if(checked)prior.append(' · ',checked);
      group.append(prior);
    }
    const details=document.createElement('details');
    details.className='evidence';
    const summary=document.createElement('summary');
    summary.textContent='View evidence';
    const records=document.createElement('small');
    records.textContent='Tools used · '+tools.join(', ');
    details.append(summary,records);
    if(reason){
      const code=document.createElement('small');
      code.textContent='Delay reason · '+reason;
      details.append(code);
    }
    if(time){
      const date=document.createElement('small');
      date.textContent='Checked at '+new Date(time).toLocaleString();
      details.append(date);
    }
    details.ontoggle=()=>{
      if(details.open)box.scrollTop+=Math.max(0,details.getBoundingClientRect().bottom-box.getBoundingClientRect().bottom);
    };
    group.append(p,details);
    return group;
  }));
  $('mode').textContent=asking?'Checking…':(state.mode?state.mode[0].toUpperCase()+state.mode.slice(1)+' tools':'');
  $('ask').querySelector('button').disabled=asking;
  document.querySelectorAll('.prompts button').forEach(b=>b.disabled=asking);
  if(bottom||asking)box.scrollTop=box.scrollHeight;
}
function supportText({snapshot,reason,timeline=[],answer}) {
  if(!snapshot)return answer;
  const {status,rider_id,paid,stale,eta_seconds:eta}=snapshot;
  const rider=state.group.riders.findIndex(actor=>actor.id===rider_id);
  const name=rider<0?'Your rider':riderName(rider);
  const statusText={
    PLACED:paid?'Payment confirmed. Waiting for the restaurant to accept.':'Your order is waiting for payment.',
    ACCEPTED:'The restaurant is preparing your order.',
    READY:rider_id?name+' is assigned to collect your order.':'Your order is ready and waiting for a rider.',
    PICKED_UP:name+' has picked up your order.',
    DELIVERED:'Your order has been delivered.',
    CANCELLED:'Your order has been cancelled.'
  };
  if(!statusText[status])return answer;
  const details=[statusText[status]];
  if(stale)details.push(snapshot.location ?
    'Only the last known rider location is available. The ETA is unavailable.' :
    'Rider location and ETA are unavailable.');
  else if(eta!=null && status!=='DELIVERED'){
    if(eta===0)details.push('Your rider is at the drop-off.');
    else details.push('Estimated arrival in '+Math.ceil(eta/60)+' min.');
  }
  if(reason==='OFFER_TIMEOUT')details.push('A rider offer expired.');
  if(reason==='NO_ELIGIBLE_RIDER')details.push('No eligible rider was available in the last search.');
  if(reason==='PREPARATION_OVERDUE')details.push('Preparation has taken over 15 minutes.');
  if(reason==='UNKNOWN')details.push('There is no confirmed cause of delay right now.');
  if(reason!=='OFFER_TIMEOUT' && timeline.some(event=>event.kind==='expired'))
    details.push('An earlier rider offer expired.');
  return details.join(' ');
}
let pendingAssignment=false;
function assignmentReply(){
  // Let a customer's in-flight question finish first. The automatic update
  // uses a new authorized snapshot and adds no message in the customer's name.
  if(asking)pendingAssignment=true;
  else ask('Why is my order delayed?',true);
}

async function ask(question,followUp=false) {
  if(asking||!question.trim())return;
  if(!state.order){
    state.messages=[{text:'Place an order to ask about its location or delivery time.',type:'hint'}];
    drawMessages();
    return;
  }
  const run=state;
  state.messages=state.messages.filter(m=>m.type!=='hint').slice(-6);
  if(!followUp)state.messages.push({text:question,type:'user'});
  asking=true;
  drawMessages();
  try {
    const data=await request('/api/support/ask',customer(),{question,order_id:run.order.id});
    if(state!==run)return;
    run.messages.push({
      type:'reply',text:supportText(data),tools:data.selected_tools,reason:data.reason,time:data.as_of,
      seen:data.snapshot?.location?.seen,expired:data.timeline?.find(event=>event.kind==='expired')?.at
    });
    run.mode=data.mode;
  } catch(err) {
    if(run===state)run.messages.push({type:'hint',text:err.message});
  } finally {
    if(run===state){
      asking=false; store();drawMessages();
      $('messages').scrollTop=$('messages').scrollHeight;
      if(pendingAssignment){
        pendingAssignment=false;
        if(!terminal())assignmentReply();
      }
    }
  }
}
$('ask').onsubmit=event=>{
  event.preventDefault();
  if(asking)return;
  ask($('question').value.trim());
  $('question').value='';
};
document.querySelectorAll('.prompts button').forEach(b=>b.onclick=()=>ask(b.textContent));

function action(){
  const order=state.order;
  if(unavailable)return ['Session expired','Reset the demo to start a new order',true];
  if(!order)return ['Place order','Manual mode · Simulated payment'];
  if(terminal())return ['Start a new order','This simulation has ended.'];
  if(state.signalPaused)return ['Rider updates paused','Resume rider updates in Delivery progress',true];
  if(!order.paid)return ['Pay '+currency(order.total/100),'Simulated payment · No charge'];
  if(order.status==='PLACED')return ['Accept order','Restaurant · Confirm the order'];
  if(order.status==='ACCEPTED')return ['Mark ready','Restaurant · Send to dispatch'];
  const rider=riderIndex();
  if(rider<0){
    if(!state.offer)return ['Finding a rider…','Searching for an available rider',true];
    const remaining=secondsLeft();
    if(!remaining)return ['Reassigning…','Waiting for the next offer',true];
    if(state.offer.index===0 && state.scenario==='timeout' && !state.lateCode)
      return ['Rider A · '+remaining+'s left','Waiting for the first offer to expire',true];
    return ['Accept as '+riderName(state.offer.index),'Offer expires in '+remaining+'s'];
  }
  const label=riderName(rider)+' · ';
  if(state.progress<1){
    const where=order.status==='READY'?'pickup':'customer';
    return ['Move toward '+where,label+Math.round(100*state.progress)+'% of this leg'];
  }
  if(order.status==='READY')return ['Pick up order',label+'At the restaurant'];
  return ['Confirm delivery',label+'At the customer'];
}

function renderSignal(assigned){
  const panel=$('signal');
  panel.hidden=!assigned||terminal()||unavailable;
  if(panel.hidden)return;
  const {order,signalPaused}=state;
  const stamp=localStamp(order.location?.seen);
  const status=$('signal-status');
  if(stamp)status.replaceChildren(order.stale?'Last known · ':'Last update · ',stamp);
  else status.textContent=order.stale?'Location unavailable':'Waiting for location';
  panel.classList.toggle('paused',!!signalPaused);
  const button=$('rider-signal');
  button.disabled=busy;
  const text=signalPaused?'Resume rider updates':'Pause rider updates';
  if(button.textContent!==text)button.innerHTML=icon(signalPaused?'play':'pause')+text;
  const note=order.stale ? 'The ETA will return with the next location update.' :
    signalPaused?'Updates paused. The ETA clears 60 seconds after the last rider update.':'';
  if($('signal-note').textContent!==note)$('signal-note').textContent=note;
}

function render() {
  const order=state.order;
  const assigned=riderIndex()>=0;
  const locked=!!state.group||busy||auto;
  const item=menu[state.item];
  $('item-name').textContent=item.name;
  $('price').textContent=currency(item.price)+(locked?' each':'');
  $('photo').style.backgroundPosition=state.item*50+'% center';
  $('restaurant').textContent=item.shop;
  $('quantity').textContent=(locked?'× ':'')+state.quantity;
  $('quantity').parentNode.classList.toggle('locked',locked);
  $('menu').hidden=locked;
  $('less').disabled=state.quantity===1||locked;
  $('more').disabled=state.quantity>=9||locked;
  $('total').textContent=currency(order?order.total/100:item.price*state.quantity);
  $('scenario').value=state.scenario;
  $('scenario-label').textContent=$('scenario').selectedOptions[0].textContent;
  $('scenario').disabled=locked;
  const waiting=!online||!serviceReady||checkingOffers;
  $('run').disabled=unavailable||((busy||waiting)&&!auto)||!!state.signalPaused;
  const runLabel=auto?'Pause demo':terminal()?'Run again':order?'Resume demo':'Run live demo';
  if($('run').textContent.trim()!==runLabel)$('run').innerHTML=icon(auto?'pause':'play')+runLabel;
  $('reset').disabled=busy;
  $('order-title').textContent=order?'Order #'+order.id.slice(-6).toUpperCase():'Order details';
  $('status').className='pill'+(terminal()?' done':order?' running':'');
  $('status').textContent=!order?'Draft':order.status==='PLACED'&&order.paid?'Paid':
    order.status==='READY'?(assigned?'Assigned':state.offer?'Offered':'Ready'):labels[order.status];
  const [text,note,blocked]=action();
  const label=busy?'Working…':text;
  $('step').disabled=busy||auto||waiting||blocked===true;
  if($('step').textContent!==label)$('step').innerHTML=label+icon(blocked?'clock':terminal()?'reset':'arrow');
  $('next').textContent=note;
  const stage=order?(order.status==='READY'&&assigned?3:order.status==='PLACED'&&order.paid?1:stages[order.status]):-1;
  if($('steps').dataset.stage!==String(stage)){
    $('steps').dataset.stage=stage;
    $('steps').innerHTML=stepNames.map((name,i)=>{
      const done=stage>i||stage===5;
      return '<li class="'+(done?'complete':stage===i?'current':'')+'">'+icon(done?'check':stepIcons[i])+'<span>'+name+'</span></li>';
    }).join('');
  }
  $('stream').classList.toggle('online',connected&&!terminal());
  $('stream').textContent=terminal()?labels[order.status]:unavailable?'Session expired':connected?'Live tracking':order?'Connecting…':'Ready to start';
  $('progress-text').textContent=!order?'':terminal()?'':assigned?riderName(riderIndex())+' · '+(state.order.status==='READY'?'To restaurant':'To customer'):
    state.offer?riderName(state.offer.index)+' · '+secondsLeft()+'s left':labels[order.status];
  renderSignal(assigned);
  const expiry=state.lateCode?riderName(state.first.index)+' timed out · Late acceptance rejected (HTTP '+state.lateCode+')':'';
  $('expiry').hidden=!expiry;
  if($('expiry').textContent!==expiry)$('expiry').textContent=expiry;
  if(!$('demo').hidden)displayMap(state,riderIndex());
}


function applyOrder(incoming) {
  const current=state.order;
  if(terminal() && incoming.status!==current.status)return;
  if(current && (incoming.id!==current.id || (current.paid&&!incoming.paid) ||
    (current.rider_id&&!incoming.rider_id) || stages[incoming.status]<stages[current.status]))return;
  if(current?.location&&incoming.location&&Date.parse(incoming.location.seen)<Date.parse(current.location.seen))return;
  const newStage=!current || current.status!==incoming.status || current.rider_id!==incoming.rider_id || current.paid!==incoming.paid;
  if(current?.status==='READY'&&incoming.status==='PICKED_UP')state.progress=0;
  state.order={...current,...incoming};
  const rider=riderIndex();
  if(rider>=0 && !current?.rider_id)state.origin=state.group.positions[rider];
  // Reconcile the schematic route with the last server-confirmed location after a reconnect.
  if(rider>=0 && incoming.location && state.origin){
    const pickingUp=incoming.status==='READY';
    const start=pickingUp ? state.origin : state.group.shop;
    const end=pickingUp ? state.group.shop : state.group.dropoff;
    const {lat,lng}=incoming.location;
    const length=Math.hypot(end.lat-start.lat,end.lng-start.lng);
    const fraction=Math.hypot(lat-start.lat,lng-start.lng)/length;
    const progress=Math.min(1,Math.round(fraction*1000)/1000);
    if(progress>=state.progress){
      state.progress=progress;
      state.group.positions[rider]={lat,lng};
    }
  }
  if(terminal()){state.signalPaused=false; state.order.location=null; state.order.eta_seconds=0;}
  if(incoming.rider_id||terminal()){
    state.offer=null;
    checkingOffers=false;connectionNote();
  }
  if(newStage)refreshLog();
  store();render();
  if(state.lateCode && !current?.rider_id && incoming.rider_id && !terminal())assignmentReply();
}
async function track(run){
  stream?.abort();
  const ctrl=new AbortController();
  stream=ctrl;
  while(run===state && !terminal() && !ctrl.signal.aborted && !unavailable){
    // A quiet healthy stream still sends a heartbeat every ten seconds.
    const connection=new AbortController();
    const abort=()=>connection.abort();
    ctrl.signal.addEventListener('abort',abort,{once:true});
    let watchdog=setTimeout(abort,25000);
    let retry=1600;
    try{
      const response=await fetch(orderPath()+'/track',{
        headers:{Authorization:'Bearer '+customer().token,Accept:'text/event-stream'},signal:connection.signal
      });
      if(run!==state||ctrl.signal.aborted)return;
      if([401,403,404].includes(response.status)){
        fail({status:response.status,message:'This session is unavailable. Reset to start a fresh order.'});
        return;
      }
      if(response.status===429)retry=1000*(Number(response.headers.get('Retry-After'))||5);
      if(!response.ok)throw new Error('No stream');
      const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
      let pending='';
      while(!ctrl.signal.aborted){
        const msg=await reader.read();
        if(run!==state||msg.done)break;
        clearTimeout(watchdog);
        watchdog=setTimeout(abort,25000);
        pending+=msg.value;
        const frames=pending.split(/\r?\n\r?\n/);
        pending=frames.pop();
        for(const frame of frames){
          const content=frame.split(/\r?\n/).find(l=>l.startsWith('data:'));
          if(!content)continue;
          connected=true;
          applyOrder(JSON.parse(content.slice(5)));
        }
      }
    }catch{/* A fresh snapshot is returned on reconnect. */}
    finally{
      clearTimeout(watchdog);
      ctrl.signal.removeEventListener('abort',abort);
      abort();
    }
    if(ctrl.signal.aborted||state!==run)return;
    connected=false;render();
    if(!terminal())await new Promise(done=>setTimeout(done,retry));
  }
}

async function snapshot(){
  if(refreshing||!state.order)return;
  const run=state;
  refreshing=true;
  try {
    const data=await request(orderPath(),customer());
    if(run===state)applyOrder(data);
  } finally {refreshing=false;}
}

async function ping(i,point=state.group.positions[i]){
  const run=state;
  await request(riderPath(i)+'/location',run.group.riders[i],point);
  if(run===state){
    run.group.positions[i]=point;
    store();
  }
}
async function pingAll(){
  const run=state;
  if(!online||!run.order||terminal()||run.signalPaused||busy||heartbeat||unavailable)return;
  const i=riderIndex();
  try{
    heartbeat=i===-1 ? Promise.all([ping(0),ping(1)]) : ping(i);
    await heartbeat;
  }catch(err){
    // A later heartbeat reports the then-current position. Never replay a lost write.
    if(run===state&&!transient(err))fail(err);
  }
  finally{heartbeat=null;}
}
$('rider-signal').onclick=async()=>{
  const rider=riderIndex();
  if(rider<0||busy||terminal()||unavailable)return;
  auto=false;
  if(!state.signalPaused){
    state.signalPaused=true;
    store();render();
    return;
  }
  busy=true;toast();render();
  try{
    if(heartbeat)await heartbeat;
    await ping(rider);
    state.signalPaused=false;
    store();
    await snapshot();
  }catch(err){fail(err)}
  finally{busy=false;render();}
};
const acceptOffer=offer=>request(riderPath(offer.index)+'/offers/'+offer.offer_id+'/accept',state.group.riders[offer.index],null);

async function poll(){
  const run=state;
  if(!online||polling||busy||unavailable||run.order?.status!=='READY'||riderIndex()!==-1)return;
  polling=true;
  try{
    // Each rider owns a separate read. A missed response from A must not
    // conceal B's fresh offer or disable the running demonstration.
    const results=await Promise.allSettled(run.group.riders.map((person,i)=>request(riderPath(i)+'/offers',person)));
    if(run!==state||riderIndex()!==-1||busy)return;
    const failed=results.filter(result=>result.status==='rejected');
    const fatal=failed.find(result=>!transient(result.reason));
    if(fatal)throw fatal.reason;
    const offers=results.flatMap((result,index)=>result.status==='fulfilled'?
      result.value.offers.map(f=>({...f,index})):[]);
    const offer=offers.find(f=>f.order_id===state.order.id);
    checkingOffers=!offer&&failed.length>0;
    connectionNote();render();
    if (!offer) {
      if (state.offer && !secondsLeft()){state.offer=null;refreshLog();render();}
      return;
    }
    if(offer.offer_id===run.offer?.offer_id)return;
    if(!run.first){
      // A suspended tab may have missed the whole first window. Only use
      // the server's recorded expiry to identify an unseen previous offer.
      if(offer.index!==0&&run.scenario==='timeout'){
        await refreshLog();
        if(run!==state||riderIndex()!==-1)return;
        const first=run.events.find(e=>e.kind==='expired'&&e.detail.r===run.group.riders[0].id);
        if(first)run.first={offer_id:first.detail.offer_id,index:0};
      }
      run.first??=offer;
    }
    if(offer.offer_id!==run.first.offer_id&&!run.lateCode&&!run.lateAttempted){
      awaitingRejection=true;
      run.lateAttempted=true;
      store();
      try{
        const accepted=await acceptOffer(run.first);
        if(run===state)applyOrder(accepted);
        return;
      }catch(err){
        if(err.status!==409)throw err;
        if(run!==state)return;
        run.lateCode=err.status;
      }
      // The late 409 is definitive. Support must never consume B's deadline.
      ask('Why is my order delayed?');
    }
    run.offer=offer;
    nextAt=Date.now()+1800;
    refreshLog();store();render();
  }catch(err){if(state===run)fail(err)}
  finally{polling=false;awaitingRejection=false;}
}

async function move(status,actor){
  const next=await request(orderPath()+'/status',actor,{status});
  applyOrder(next);
}

async function advance(){
  if(!online||!serviceReady||checkingOffers||busy||awaitingRejection||action()[2])return;
  busy=true;toast();render();
  let delay=1750;
  const paying=state.order?.paid===false;
  try{
    // Never let a keep-alive overwrite a subsequent position update.
    if(heartbeat)await heartbeat;
    if(!state.group){
      state.group=await request('/demo/session',null,null);
      store();
    }
    const {group,order}=state;
    const shop=group.restaurants[0];
    const rider=riderIndex();
    if(!order){
      const data=await request('/api/orders',customer(),{
        restaurant_id:shop.id,
        items:[{quantity:state.quantity,unit_price:menu[state.item].price*100}],
        dropoff:group.dropoff
      },{'Idempotency-Key':state.key});
      state.messages=[];drawMessages();
      applyOrder(data);track(state);
    }else if(!order.paid){
      await request('/demo/orders/'+order.id+'/pay',customer(),null);
      await snapshot();
    }else if(order.status==='PLACED'){
      await move('ACCEPTED',shop);
    }else if(order.status==='ACCEPTED'){
      await Promise.all([ping(0),ping(1)]);
      await move('READY',shop);
      delay=700;
    }else if(rider===-1){
      const selected=state.offer;
      applyOrder(await acceptOffer(selected));
      const {stops}=await request(riderPath(selected.index)+'/route',group.riders[selected.index]);
      if(!stops.some(s=>s.order_id===order.id))throw new Error('The order has no active stop. Refresh before continuing.');
      if(!state.lateCode && state.messages.length===0)ask('Where is my order?');
    }else if(state.progress<1){
      const end=order.status==='READY'?group.shop:group.dropoff;
      const from=group.positions[rider];
      const progress=Math.min(1,state.progress+.25);
      const portion=(progress-state.progress)/(1-state.progress);
      await ping(rider,{
        lat:from.lat+(end.lat-from.lat)*portion,
        lng:from.lng+(end.lng-from.lng)*portion
      });
      state.progress=progress;
      delay=1250;
    }else if(order.status==='READY'){
      await move('PICKED_UP',group.riders[rider]);
      if(auto)ask('Where is my order?');
    }else{
      await move('DELIVERED',group.riders[rider]);
      auto=false;
      stream?.abort();connected=false;
      if(state.messages.length)ask('Where is my order?');
    }
  }catch(err){
    auto=false;
    if(state.order)await snapshot().catch(()=>{});
    if(err.status===409&&riderIndex()===-1&&state.order?.status==='READY')state.offer=null;
    if(paying&&state.order?.paid&&transient(err)){
      toast('The payment reply was interrupted. The order shows paid. Resume the demo to continue.');
    }else fail(err);
  }finally{
    nextAt=Date.now()+delay;busy=false;store();render();
  }
}

function fresh(repeat=false){
  stream?.abort(); connected=false;auto=false;asking=false;unavailable=false;
  checkingOffers=false;connectionNote();
  pendingAssignment=false;
  resetMap();
  timeOffset=0;
  const {item,quantity,scenario}=state;
  state=repeat?{...defaultState(),item,quantity,scenario}:defaultState();
  $('question').value='';
  toast();store();render();drawLog();drawMessages();view('demo');
}
$('reset').onclick=()=>{
  if(!state.order||terminal()||unavailable)return fresh();
  const inTransit=state.order.status==='PICKED_UP';
  openModal('Reset this delivery?',inTransit?
    '<p>The rider has picked up this order. Finish the simulated delivery before starting a fresh order.</p><button class="button dark" id="confirm-reset">Finish and reset</button>':
    '<p>The current order will be cancelled and the rider released.</p><button class="button dark" id="confirm-reset">Reset demo</button>');
  auto=false;render();
  $('confirm-reset').onclick=async()=>{
    $('modal').close();
    busy=true;render();
    try{
      if(heartbeat)await heartbeat;
      if(state.order.status==='PICKED_UP'){
        const rider=riderIndex();
        await ping(rider,state.group.dropoff);
        await move('DELIVERED',state.group.riders[rider]);
      }else if(!terminal())await move('CANCELLED',state.group.restaurants[0]);
    }catch(err){
      if(![401,403,404].includes(err.status))return fail(err);
    }finally{busy=false;render();}
    fresh();
  };
};
$('step').onclick=()=>terminal()?fresh():advance();
$('run').onclick=()=>{
  if(terminal())fresh(true);
  if(!auto&&!$('activity').hidden)view('demo');
  auto=!auto;
  nextAt=Date.now();
  toast();render();
  if(auto&&action()[2]!==true)advance();
};
setInterval(()=>{
  if(auto&&!busy&&!terminal()&&Date.now()>=nextAt)advance();
  if(state.offer)render();
},250);
setInterval(poll,850);
setInterval(pingAll,5000);
window.addEventListener('offline',()=>{
  online=false;serviceReady=false;connected=false;
  probe?.abort();probe=null;
  clearTimeout(healthTimer);
  showConnection('Offline','Check your connection. The server clock keeps running.');
  healthTimer=setTimeout(health,5000);
  render();
});
async function resync(force=false){
  if(navigator.onLine)online=true;
  const run=state;
  health(force);
  if(!run.order||terminal()||busy||unavailable)return;
  try{
    await snapshot();
    if(run!==state||terminal()||busy||unavailable)return;
    if(!connected)track(run);
    poll();refreshLog();
  }catch(error){if(run===state&&!transient(error))fail(error)}
}
window.addEventListener('online',()=>resync(true));
window.addEventListener('pageshow',event=>{if(event.persisted)resync(true)});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)resync()});
setInterval(()=>{
  const run=state;
  if(online&&!connected&&state.order&&!terminal()&&!busy&&!unavailable)
    snapshot().catch(error=>{if(run===state&&!transient(error))fail(error)});
},6000);
render();drawMessages();drawLog();health();
if(state.order&&!terminal()){
  const run=state;
  snapshot().then(()=>{if(run===state){track(run);pingAll();poll()}}).catch(error=>{
    if(run!==state)return;
    if(transient(error))track(run);
    else fail(error);
  });
}
