'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n/100);
const STATIC=window.EMBER_STATIC===true, KEY='ember-table-v1', times=['17:30','18:00','18:30','19:00','19:30','20:00','20:30','21:00'];
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const uid=()=>crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
const shortId=()=>uid().replaceAll('-','').slice(0,12).toUpperCase();
let data, menu=[], cart={}, filter='All', slot='', toastTimer, staff=false, busy=false, activeView='';
const modal=$('#drawer'), modalBody=$('#modal-body');
function notify(text){$('#toast').textContent=text;$('#toast').classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),3500)}
function fail(e){notify(e.message||'Something went wrong. Please retry.')}
function requireOk(condition,message){if(!condition)throw new Error(message)}
function maxDay(d){const x=new Date(d+'T12:00:00Z');x.setUTCDate(x.getUTCDate()+14);return x.toISOString().slice(0,10)}
function validDay(d){return /^\d{4}-\d{2}-\d{2}$/.test(d)&&d>=today()&&d<=maxDay(today())}
function available(day){requireOk(validDay(day),'Choose a date within 14 days.');const clock=new Intl.DateTimeFormat('en-GB',{timeZone:'America/New_York',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date());return times.map(time=>({time,remaining:day===today()&&time<=clock?0:20-data.bookings.filter(b=>b.day===day&&b.slot===time&&b.status==='confirmed').reduce((n,b)=>n+b.party,0)}))}
function persist(){localStorage.setItem(KEY,JSON.stringify(data))}
async function staticApi(path,d){
 if(!data){let saved;try{saved=JSON.parse(localStorage.getItem(KEY)||'null')}catch{};const seedResponse=await fetch('menu.json');const seed=seedResponse.ok?await seedResponse.json():null;requireOk(Array.isArray(seed),'Menu failed to load.');data=saved?.version===1&&Array.isArray(saved.menu)&&Array.isArray(saved.orders)&&Array.isArray(saved.bookings)?saved:{version:1,menu:seed.map(m=>({...m,enabled:1})),orders:[],bookings:[],requests:{}}}
 if(path==='/api/config')return {mode:'browser',today:today(),timezone:'America/New_York'};
 if(path==='/api/session')return {role:'guest'};
 if(path==='/api/menu')return data.menu;
 if(path.startsWith('/api/slots?'))return available(new URLSearchParams(path.split('?')[1]).get('day'));
 if(path==='/api/mine')return {orders:data.orders,bookings:data.bookings};
 if(path==='/api/admin/login'){staff=true;return {role:'admin'}}
 if(path==='/api/admin/logout'){staff=false;return {ok:true}}
 if(path.startsWith('/api/admin/'))requireOk(staff,'Open demo kitchen first.');
 const previous=JSON.stringify(data);
 try {
 let result;
 if(path==='/api/order'||path==='/api/reserve'){
 const req=path+':'+d.key, fp=JSON.stringify(d);
 if(data.requests[req]){requireOk(data.requests[req].fp===fp,'Request key already used.');return data.requests[req].result}
 if(path==='/api/order'){
 requireOk(['pickup','dine-in'].includes(d.mode)&&d.items.length>0&&d.items.length<=5,'Invalid cart');
 let total=0,seen=new Set(),items=[];
 for(const line of d.items){const m=data.menu.find(x=>x.id===line.id);requireOk(m&&m.enabled&&Number.isInteger(line.quantity)&&line.quantity>=1&&line.quantity<=10&&m.stock>=line.quantity&&!seen.has(line.id),'Item unavailable');seen.add(line.id);m.stock-=line.quantity;total+=m.price*line.quantity;items.push({item_id:m.id,quantity:line.quantity,price:m.price})}
 result={id:shortId(),mode:d.mode,status:'received',total,items,created:Date.now()/1000};data.orders.unshift(result)
 }else{
 requireOk(Number.isInteger(d.party)&&d.party>=1&&d.party<=8&&available(d.day).some(s=>s.time===d.slot&&s.remaining>=d.party),'Not enough seats available');
 result={id:shortId(),day:d.day,slot:d.slot,party:d.party,status:'confirmed',created:Date.now()/1000};data.bookings.unshift(result)
 } data.requests[req]={fp,result:structuredClone(result)};requireOk(Object.keys(data.requests).length<=300,'Demo limit reached; reset browser data.');
 }else if(path==='/api/cancel'){const b=data.bookings.find(x=>x.id===d.id);requireOk(b&&b.status==='confirmed','Reservation not found or already cancelled');b.status='cancelled';result=b}
 else if(path==='/api/admin/state')return {orders:data.orders,bookings:data.bookings,menu:data.menu}
 else if(path==='/api/admin/order'){const o=data.orders.find(x=>x.id===d.id);const allowed={received:['preparing','cancelled'],preparing:['ready','cancelled'],ready:['completed']};requireOk(o&&allowed[o.status]?.includes(d.status),'Invalid status change');if(d.status==='cancelled')for(const i of o.items)data.menu.find(m=>m.id===i.item_id).stock+=i.quantity;o.status=d.status;result=o}
 else if(path==='/api/admin/menu'){const m=data.menu.find(x=>x.id===d.id);requireOk(m&&Number.isInteger(d.price)&&d.price>=100&&d.price<=100000&&Number.isInteger(d.stock)&&d.stock>=0&&d.stock<=1000&&typeof d.enabled==='boolean','Invalid price or stock');Object.assign(m,{price:d.price,stock:d.stock,enabled:+d.enabled});result=data.menu}
 else throw Error('Unknown operation');
 persist();return result;
 }catch(e){data=JSON.parse(previous);throw e}
}
async function api(path,d){if(STATIC)return staticApi(path,d);const r=await fetch(path,{method:d===undefined?'GET':'POST',headers:d===undefined?{}:{'Content-Type':'application/json'},body:d===undefined?undefined:JSON.stringify(d),credentials:'same-origin',cache:'no-store'});let value;try{value=await r.json()}catch{throw Error('Backend unavailable. Please retry.')}if(!r.ok)throw Error(value.error||'Request failed');return value}
function count(){return Object.values(cart).reduce((n,x)=>n+x,0)}
function refreshCount(){$('#count').textContent=count()}
async function refreshMenu(){menu=await api('/api/menu');renderMenu()}
function renderMenu(){
 const list=menu.filter(m=>m.enabled&&(filter==='All'||m.category===filter));$('#menu-count').textContent=list.length+' dishes';
 $('#menu-grid').innerHTML=list.map(m=>'<article class="dish"><img src="'+esc(m.image)+'" alt="'+esc(m.name)+'" loading="lazy"><div class="dish-content"><div class="tags">'+m.tags.map(esc).join(' · ')+'</div><h3>'+esc(m.name)+'</h3><p>'+esc(m.description)+'</p></div><div class="dish-bottom"><div class="price">'+money(m.price)+'</div><button class="add" data-add="'+esc(m.id)+'" aria-label="Add '+esc(m.name)+' to bag" '+(!m.stock?'disabled':'')+'>'+(m.stock?'+':'—')+'</button></div>'+(!m.stock?'<span class="muted">Sold out</span>':'')+'</article>').join('')||'<p class="empty">No dishes in this category.</p>';
}
function setModal(title,body,view){activeView=view;$('#modal-title').textContent=title;modalBody.innerHTML=body;if(!modal.open)modal.showModal()}
function renderCart(){
 let total=0;const rows=Object.entries(cart).map(([id,q])=>{const m=menu.find(x=>x.id===id);if(!m)return '';total+=m.price*q;return '<div class="line"><div><strong>'+esc(m.name)+'</strong><span class="muted">'+money(m.price)+' each</span></div><div class="qty"><button data-qty="'+esc(id)+'" data-delta="-1" aria-label="Remove one">−</button>'+q+'<button data-qty="'+esc(id)+'" data-delta="1" aria-label="Add one">+</button></div><strong>'+money(m.price*q)+'</strong></div>'}).join('');
 setModal('Your bag',rows?rows+'<div class="total"><span>Subtotal</span><strong>'+money(total)+'</strong></div><form id="checkout" class="modal-form"><label class="form-label">How would you like your order?<select class="field" id="order-mode"><option value="pickup">Pickup</option><option value="dine-in">Dine-in</option></select></label><p class="muted">Demo order only. No payment or personal information collected.</p><button class="primary" type="submit">Place sample order <span>↗</span></button></form>':'<p class="empty">Your bag is empty. Explore the menu to get started.</p><button class="secondary" data-close>Browse menu</button>','cart')
}
function add(id,delta=1){const m=menu.find(x=>x.id===id);if(!m)return;const n=(cart[id]||0)+delta;if(n>Math.min(10,m.stock)||!m.enabled){notify('No more available.');return}if(n<=0)delete cart[id];else cart[id]=n;refreshCount();if(activeView==='cart')renderCart();else notify(m.name+' added to your bag')}
function status(x){return '<span class="status">'+esc(x.replaceAll('-',' '))+'</span>'}
function orderRow(o,admin=false){const names=o.items.map(i=>i.quantity+' × '+(menu.find(m=>m.id===i.item_id)?.name||i.item_id)).map(esc).join('<br>');let buttons='';if(admin){const options={received:['preparing','cancelled'],preparing:['ready','cancelled'],ready:['completed']}[o.status]||[];buttons=options.map(s=>'<button class="secondary" data-order="'+esc(o.id)+'" data-status="'+s+'">'+esc(s)+'</button>').join(' ')}return '<div class="admin-item"><div class="kitchen-head"><strong>#'+esc(o.id)+'</strong>'+status(o.status)+'</div><p class="muted">'+esc(o.mode)+' · '+money(o.total)+'</p><p>'+names+'</p>'+buttons+'</div>'}
function bookingRow(b,admin=false){return '<div class="admin-item"><div class="kitchen-head"><strong>'+esc(b.day)+' · '+esc(b.slot)+'</strong>'+status(b.status)+'</div><p class="muted">Party of '+b.party+' · #'+esc(b.id)+'</p>'+(!admin&&b.status==='confirmed'?'<button class="secondary" data-cancel="'+esc(b.id)+'">Cancel reservation</button>':'')+'</div>'}
async function mine(){const v=await api('/api/mine');setModal('My visits','<div class="kitchen-head"><h3>Orders</h3><button class="secondary" data-refresh="mine">Refresh</button></div>'+(v.orders.map(o=>orderRow(o)).join('')||'<p class="empty">No orders yet.</p>')+'<div class="kitchen-head"><h3>Reservations</h3></div>'+(v.bookings.map(b=>bookingRow(b)).join('')||'<p class="empty">No reservations yet.</p>'),'mine')}
async function loadSlots(){slot='';const day=$('#date').value,party=+$('#party').value;$('#slots').textContent='Checking availability…';$('#reserve-submit').disabled=true;try{const result=await api('/api/slots?day='+encodeURIComponent(day));$('#slots').innerHTML=result.map(s=>'<button type="button" data-slot="'+s.time+'" '+(s.remaining<party?'disabled':'')+' aria-label="'+s.time+', '+s.remaining+' seats available">'+s.time+'</button>').join('')}catch(e){$('#slots').textContent=e.message}}
async function kitchen(){
 try{const v=await api('/api/admin/state');staff=true;const active=v.orders.filter(o=>!['completed','cancelled'].includes(o.status));setModal('Kitchen workspace','<div class="notice">'+(STATIC?'Browser demo: changes stay on this device. Staff mode is not real authentication.':'Local staff session. Changes are stored in SQLite.')+'</div><div class="kitchen-head"><h3>'+active.length+' active orders</h3><button class="secondary" data-refresh="kitchen">Refresh</button></div>'+(v.orders.map(o=>orderRow(o,true)).join('')||'<p class="empty">No orders yet. Place one from the menu.</p>')+'<div class="kitchen-head"><h3>Reservations</h3></div>'+(v.bookings.map(b=>bookingRow(b,true)).join('')||'<p class="empty">No reservations yet.</p>')+'<div class="kitchen-head"><h3>Menu & inventory</h3></div>'+v.menu.map(m=>'<form class="admin-item stock-form" data-item="'+esc(m.id)+'"><strong>'+esc(m.name)+'</strong><div class="fields"><label class="form-label">Price USD<input class="field" name="price" type="number" required min="1" max="1000" step=".01" value="'+(m.price/100).toFixed(2)+'"></label><label class="form-label">Stock<input class="field" name="stock" type="number" required min="0" max="1000" step="1" value="'+m.stock+'"></label></div><label><input name="enabled" type="checkbox" '+(m.enabled?'checked':'')+'> On menu</label> <button class="secondary" type="submit">Save</button></form>').join('')+'<button class="secondary" data-staff-logout>Exit staff workspace</button>','kitchen')
 }catch(e){setModal('Kitchen access',STATIC?'<p>This public browser-only workspace demonstrates kitchen management on your own device.</p><button class="primary" data-demo-staff>Open demo kitchen</button>':'<p>Enter the local staff passcode printed in the server console.</p><form id="staff-login" class="modal-form"><label class="form-label">Staff passcode<input class="field" type="password" id="staff-password" required maxlength="128" autocomplete="current-password"></label><button class="primary" type="submit">Sign in</button></form>','staff-login')}
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('button');if(!b)return;
 try{
 if(b.dataset.filter){filter=b.dataset.filter;$$('[data-filter]').forEach(x=>x.classList.toggle('selected',x===b));renderMenu()}
 else if(b.dataset.add)add(b.dataset.add);
 else if(b.dataset.qty)add(b.dataset.qty,+b.dataset.delta);
 else if(b.id==='cart-open')renderCart();
 else if(b.id==='activity')await mine();
 else if(b.id==='staff-open')await kitchen();
 else if(b.classList.contains('close')||b.hasAttribute('data-close'))modal.close();
 else if(b.dataset.slot){slot=b.dataset.slot;$$('[data-slot]').forEach(x=>x.classList.toggle('selected',x===b));$('#reserve-submit').disabled=false;}
 else if(b.dataset.refresh==='mine')await mine();
 else if(b.dataset.refresh==='kitchen')await kitchen();
 else if(b.dataset.cancel){if(confirm('Cancel this demo reservation?')){await api('/api/cancel',{id:b.dataset.cancel});await mine();await loadSlots();notify('Reservation cancelled.')}}
 else if(b.dataset.order){b.disabled=true;await api('/api/admin/order',{id:b.dataset.order,status:b.dataset.status});await refreshMenu();await kitchen();notify('Order updated.')}
 else if(b.hasAttribute('data-demo-staff')){await api('/api/admin/login',{});await kitchen()}
 else if(b.hasAttribute('data-staff-logout')){await api('/api/admin/logout',{});staff=false;modal.close()}
 }catch(err){fail(err);b.disabled=false}
});
modal.addEventListener('close',()=>activeView='');modal.addEventListener('click',e=>{if(e.target===modal){const r=modal.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)modal.close()}});
$('#date').addEventListener('change',loadSlots);$('#party').addEventListener('change',loadSlots);
let pendingOrder=null,pendingBooking=null;
function requestKey(previous,payload){const fingerprint=JSON.stringify(payload);return previous?.fingerprint===fingerprint?previous:{fingerprint,key:uid()}}
document.addEventListener('submit',async e=>{
 const f=e.target;e.preventDefault();if(busy)return;busy=true;const submit=f.querySelector('button[type=submit]');if(submit)submit.disabled=true;
 try{
 if(f.id==='checkout'){
 const payload={mode:$('#order-mode').value,items:Object.entries(cart).map(([id,quantity])=>({id,quantity}))};pendingOrder=requestKey(pendingOrder,payload);const o=await api('/api/order',{...payload,key:pendingOrder.key});pendingOrder=null;cart={};refreshCount();await refreshMenu();setModal('Order received','<p>Your demo order is in the kitchen queue.</p><div class="notice">Reference: #'+esc(o.id)+' · '+money(o.total)+'</div><button class="primary" data-refresh="mine">Track your order</button>','confirmation')
 }else if(f.id==='reservation-form'){
 requireOk(slot,'Select an available time.');const payload={day:$('#date').value,slot,party:+$('#party').value};pendingBooking=requestKey(pendingBooking,payload);const b=await api('/api/reserve',{...payload,key:pendingBooking.key});pendingBooking=null;await loadSlots();setModal('Table reserved','<p>Your sample table is confirmed.</p>'+bookingRow(b)+'<button class="primary" data-refresh="mine">See my visits</button>','confirmation')
 }else if(f.id==='staff-login'){await api('/api/admin/login',{password:$('#staff-password').value});await kitchen()}
 else if(f.classList.contains('stock-form')){const fd=new FormData(f);await api('/api/admin/menu',{id:f.dataset.item,price:Math.round(Number(fd.get('price'))*100),stock:Number(fd.get('stock')),enabled:fd.has('enabled')});await refreshMenu();await kitchen();notify('Menu updated.')}
 }catch(err){fail(err)}finally{busy=false;if(submit&&f.isConnected&&f.id!=='reservation-form')submit.disabled=false;if(f.id==='reservation-form'&&slot)submit.disabled=false}
});
(async()=>{try{const config=await api('/api/config');$('#scope').textContent=STATIC?'Portfolio demo · browser-local data · no real orders':'Portfolio demo · local SQLite backend · no real orders';await api('/api/session',{});$('#date').min=config.today;$('#date').max=maxDay(config.today);$('#date').value=config.today;await refreshMenu();await loadSlots()}catch(e){$('#menu-grid').textContent=e.message;fail(e)}})();
