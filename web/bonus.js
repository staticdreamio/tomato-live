// This session has its own actors, route and counters. The main delivery can stay live.
const $ = id => document.getElementById(id);
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const verify = (ok, message) => { if (!ok) throw new Error(message); };

function result(name, value) {
  const block = $(name + '-result');
  block.dataset.result = value;
  block.querySelector('.pill').textContent = {
    ready: name==='limit' ? 'Optional' : 'Ready',
    running: 'Checking…', pass: 'Passed', failed: 'Failed'
  }[value];
}

function resetResults() {
  $('check-limit').firstChild.textContent='Check support limit';
  for (const name of ['surge','batch','limit']) result(name,'ready');
  for (const field of ['free-slots','rider-distance','search-radius','route-a','route-b',
    'customer-a','customer-b','limit-a','limit-b']) $(field).textContent='—';
  $('order-a').textContent='First drop-off';
  $('order-b').textContent='Second drop-off';
  $('route-outcome').querySelector('span').textContent='Waiting for the two orders';
  $('limit-status').textContent='Waiting for both deliveries.';
  $('checks-status').classList.remove('failed');
}

export function connectChecks(request) {
  const start=$('run-checks'), limit=$('check-limit'), status=$('checks-status');
  const routeMessage=$('route-outcome').querySelector('span');
  let session, orders=[];
  const riderPath=()=>'/api/riders/'+session.riders[0].id;
  const read = order => request('/api/orders/'+order.id, order.customer);
  const move = (order, actor, status) => request('/api/orders/'+order.id+'/status', actor, {status});
  const route = () => request(riderPath()+'/route', session.riders[0]);
  const ping = point => request(riderPath()+'/location', session.riders[0], point);

  async function release() {
    // A lost HTTP response may have committed. Read the server's state before cleanup.
    const outcomes=await Promise.allSettled(orders.map(async order=>{
      const {status}=await read(order);
      if (status==='PICKED_UP') await move(order,session.riders[0],'DELIVERED');
      else if (!['DELIVERED','CANCELLED'].includes(status))
        await move(order,session.restaurants[0],'CANCELLED');
    }));
    return outcomes.every(outcome=>outcome.status==='fulfilled');
  }

  async function assign(index, dropoff) {
    const customer=session.customers[index], shop=session.restaurants[0], rider=session.riders[0];
    const label=index===0?'A':'B';
    status.textContent='Placing and paying for Customer '+label+'’s sample order…';
    const {id}=await request('/api/orders', customer, {
      restaurant_id:shop.id, items:[{quantity:1,unit_price:34900}], dropoff
    }, {'Idempotency-Key':crypto.randomUUID()});
    const order={id, customer, dropoff};
    orders.push(order);
    $('order-'+label.toLowerCase()).textContent='Order #'+id.slice(-6).toUpperCase();
    await request('/demo/orders/'+id+'/pay', customer, null);
    await move(order,shop,'ACCEPTED');
    await ping(session.positions[0]);
    await move(order,shop,'READY');
    status.textContent='Finding a rider for Customer '+label+' outside the local area…';
    const end=performance.now()+20000;
    while (performance.now()<end) {
      const {offers}=await request(riderPath()+'/offers',rider);
      const offer=offers.find(item=>item.order_id===id);
      if (offer) {
        const assigned=await request(riderPath()+'/offers/'+offer.offer_id+'/accept',rider,null);
        verify(assigned.rider_id===rider.id && assigned.id===id,'Unexpected rider assignment.');
        return offer;
      }
      await pause(400);
    }
    throw new Error('No offer arrived in 20 seconds.');
  }

  async function dispatch() {
    result('surge','running');
    status.textContent='Starting a separate session for two customers and one rider…';
    session=await request('/demo/session?preset=bonus',null,null);
    const first=await assign(0,session.dropoff);
    const {events}=await request('/demo/orders/'+first.order_id+'/events',orders[0].customer);
    const evidence=events.find(e=>e.kind==='offered' && e.detail.offer_id===first.offer_id)?.detail;
    verify(evidence,'The offer is missing from the dispatch log.');
    const {free,meters,radius,pressure}=evidence;
    $('free-slots').textContent=free;
    $('rider-distance').textContent=(meters/1000).toFixed(2)+' km';
    $('search-radius').textContent=(radius/1000)+' km';
    verify(free===0 && pressure>free && radius===6000 && meters>3000 && meters<=radius,
      'The offer did not meet the surge criteria.');
    result('surge','pass');
    result('batch','running');
    await assign(1,{lat:19.067,lng:72.833});
    const rider=session.riders[0];
    await ping(session.shop);
    status.textContent='Comparing the rider’s route with the two customer estimates…';
    const [{stops},a,b]=await Promise.all([route(),...orders.map(read)]);
    verify(stops.length===2,'The rider route must contain two stops.');
    for (const [i,stop] of stops.entries()) {
      const snapshot=i===0?a:b, key=i===0?'a':'b';
      verify(stop.order_id===orders[i].id && snapshot.id===stop.order_id && snapshot.rider_id===rider.id
        && stop.batch && snapshot.batch && stop.stop===i+1 && snapshot.stop===stop.stop,
        'The customer and rider stop sequences differ.');
      $('route-'+key).textContent=stop.eta_seconds==null?'Unavailable':stop.eta_seconds+' s';
      $('customer-'+key).textContent=snapshot.eta_seconds==null?'Unavailable':snapshot.eta_seconds+' s';
      verify(Number.isInteger(stop.eta_seconds) && stop.eta_seconds>0 && stop.eta_seconds===snapshot.eta_seconds,
        'The customer and rider estimates differ.');
    }
    routeMessage.textContent='Both estimates match. Delivering in route order…';
    status.textContent='Picking up both orders and finishing the route…';
    for (const order of orders) await move(order,rider,'PICKED_UP');
    for (const order of orders) {
      await ping(order.dropoff);
      const delivered=await move(order,rider,'DELIVERED');
      verify(delivered.status==='DELIVERED' && delivered.id===order.id,'Delivery was not confirmed.');
    }
    verify((await route()).stops.length===0,'The rider still has active stops.');
    routeMessage.textContent='Both orders delivered · 0 stops remaining';
    status.textContent='Dispatch checks passed. Both customers saw the same estimates as their rider.';
    result('batch','pass');
    limit.disabled=false;
    $('limit-status').textContent='Optional · Sends up to 42 support requests for these sample accounts.';
  }

  start.onclick=async()=>{
    if (start.disabled) return;
    start.disabled=limit.disabled=true;
    start.querySelector('span').textContent='Running checks…';
    resetResults();
    orders=[];
    try {
      await dispatch();
    } catch (err) {
      const stage=$('surge-result').dataset.result==='pass'?'batch':'surge';
      result(stage,'failed');
      const message=err.message || 'The dispatch check was interrupted.';
      status.classList.add('failed');
      status.textContent=message+' Checking for unfinished deliveries…';
      const released=await release();
      status.textContent=message+' Run the checks again to retry.';
      routeMessage.textContent=released?'No active stops on confirmed orders.':'Could not confirm cleanup. The session is isolated.';
      $('limit-status').textContent='Complete both deliveries to unlock the support check.';
    } finally {
      start.disabled=false;
      start.querySelector('span').textContent='Run dispatch checks again';
    }
  };

  limit.onclick=async()=>{
    if (limit.disabled) return;
    limit.disabled=start.disabled=true;
    result('limit','running');
    const note=$('limit-status');
    async function ask(order) {
      const reply=await request('/api/support/ask',order.customer,{
        order_id:order.id, question:'Where is my order?'
      });
      verify(reply.snapshot?.id===order.id,'Unexpected support response.');
    }
    try {
      // Straddling a minute boundary allows another 20 successes. Reserve one request for B.
      let accepted=0, retry=0;
      for (let i=1;i<=41;i++) {
        if (i===1) note.textContent='Checking Customer A’s limit…';
        if (i===22) note.textContent='Checking for a new one-minute window…';
        try {
          await ask(orders[0]);
          $('limit-a').textContent=(++accepted)+' answered';
        } catch (err) {
          if (err.status!==429) throw err;
          $('limit-a').textContent='HTTP 429';
          retry=Number(err.retryAfter);
          break;
        }
      }
      verify(accepted>=20 && Number.isInteger(retry) && retry>0 && retry<=60,
        'Could not confirm the 20-per-minute limit and retry time.');
      await ask(orders[1]);
      $('limit-b').textContent='HTTP 200';
      result('limit','pass');
      limit.firstChild.textContent='Support limit checked';
      note.textContent='Customer A received HTTP 429 on request '+(accepted+1)+
        ' with a retry time of '+retry+' s. Customer B still got a reply. Run dispatch checks again for fresh accounts.';
    } catch (err) {
      result('limit','failed');
      note.textContent=(err.message || 'Support check interrupted.')+' Run dispatch checks again for new accounts.';
    } finally {
      start.disabled=false;
    }
  };
}
