const $ = id => document.getElementById(id);
const geography = $('geography');
const clamp = (x, max) => Math.max(-max, Math.min(max, x));
let zoom = 1, x = 0, y = 0, drag;

function position() {
  x = clamp(x, geography.offsetWidth * (zoom - 1) / 2);
  y = clamp(y, geography.offsetHeight * (zoom - 1) / 2);
  geography.style.transform = 'translate(-50%, -50%) translate('+x+'px,'+y+'px) scale('+zoom+')';
  geography.classList.toggle('pannable', zoom > 1);
  $('zoom-in').disabled = zoom >= 2;
  $('zoom-out').disabled = zoom <= 1;
}
$('zoom-in').onclick = () => { zoom += .25; position() };
$('zoom-out').onclick = () => { zoom -= .25; position() };
export function resetMap(){
  if(drag && geography.hasPointerCapture(drag.id))geography.releasePointerCapture(drag.id);
  drag=null;
  geography.classList.remove('dragging');
  zoom=1;
  x=y=0;
  position();
}
$('fit').onclick = resetMap;
geography.onpointerdown = e => {
  if (zoom <= 1) return;
  geography.setPointerCapture(e.pointerId);
  geography.classList.add('dragging');
  drag = {x:e.clientX-x, y:e.clientY-y, id:e.pointerId};
};
geography.onpointermove = e => {
  if(e.pointerId !== drag?.id) return;
  x = e.clientX - drag.x;
  y = e.clientY - drag.y;
  position();
};
geography.onlostpointercapture = () => {
  drag = null;
  geography.classList.remove('dragging');
};
window.addEventListener('resize', position);
position();

const pickup = [$('pickup-a'),$('pickup-b')];
const courier = [$('rider-a'),$('rider-b')];
// Same straight-line distances used by the server for unbatched deliveries.
function kilometers(a,b){
  const rad=Math.PI/180;
  const h=Math.sin((b.lat-a.lat)*rad/2)**2+
    Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin((b.lng-a.lng)*rad/2)**2;
  return 2*6378.168*Math.asin(Math.min(1,Math.sqrt(h)));
}

function remaining(state,rider){
  const {group,order}=state;
  if(!group)return '1.7 km';
  if(order?.status==='DELIVERED')return '0 km';
  if(order?.status==='CANCELLED'||order?.stale)return '';
  const {positions,shop,dropoff}=group;
  const km=order?.status==='PICKED_UP' ? kilometers(positions[rider],dropoff) :
    kilometers(shop,dropoff)+(rider>=0 ? kilometers(positions[rider],shop) : 0);
  return km<1? Math.round(km*1000)+' m' : km.toFixed(1)+' km';
}

export function displayMap(state, riderIndex) {
  const { order, progress, offer } = state;
  const picked = order?.status === 'PICKED_UP';
  const done = order?.status === 'DELIVERED';
  const cancelled = order?.status === 'CANCELLED';
  const active = riderIndex >= 0 ? riderIndex : offer?.index;
  courier.forEach((marker,i) => {
    const assigned = riderIndex === i;
    const route = assigned && (picked || done) ? $('delivery') : pickup[i];
    const distance = assigned ? (done ? 1 : progress) : 0;
    const point = route.getPointAtLength(route.getTotalLength() * distance);
    marker.style.left = 100 * point.x / 900 + '%';
    marker.style.top = 100 * point.y / 540 + '%';
    marker.classList.toggle('moving', distance > 0 || (assigned && picked));
    marker.classList.toggle('near-bottom', point.y>381);
    marker.classList.toggle('active', !done && !cancelled && !order?.stale && active === i);
    marker.classList.toggle('inactive', done || cancelled || (riderIndex >= 0 && !assigned) || (assigned && order.stale && !order.location));
    pickup[i].classList.toggle('active', !cancelled && !picked && !done && active === i);
  });
  $('shop').classList.toggle('occupied', riderIndex >= 0 && !done && !cancelled && (picked ? !progress : progress === 1));
  $('home').classList.toggle('occupied', picked && progress === 1);
  const eta = order?.eta_seconds;
  $('eta').textContent = done ? 'Delivered' : cancelled ? 'Cancelled' :
    riderIndex < 0 ? 'Route preview' : order.stale || eta == null ? 'ETA unavailable' :
    eta === 0 && picked ? 'At drop-off' : 'ETA ' + Math.max(1,Math.ceil(eta / 60)) + ' min';
  $('distance').textContent = order?.stale && order.location ? 'Last known' : remaining(state,riderIndex);
}
