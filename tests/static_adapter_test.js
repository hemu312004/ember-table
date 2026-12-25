/* Runs the production browser adapter in an isolated JS VM. UI browser smoke is separate. */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.join(__dirname,'..','public');const source=fs.readFileSync(path.join(root,'app.js'),'utf8').split('function count()')[0]+'\nglobalThis.demo={api,today,maxDay};';
const stored=new Map();function adapter(){
 const context={window:{EMBER_STATIC:true},document:{querySelector(){return null}},Intl,Date,URLSearchParams,structuredClone,crypto:crypto.webcrypto,setTimeout,clearTimeout,
 fetch:async p=>({ok:true,json:async()=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8'))}),
 localStorage:{getItem:k=>stored.get(k)??null,setItem:(k,v)=>stored.set(k,v)}};
 vm.createContext(context);vm.runInContext(source,context);return context.demo
}
(async()=>{
 let a=adapter();await a.api('/api/config');assert.equal((await a.api('/api/menu'))[0].stock,24);
 const order={key:'1234567890abcdef',mode:'pickup',items:[{id:'pizza',quantity:2}]};
 const o=await a.api('/api/order',order);assert.equal(o.total,3600);assert.equal((await a.api('/api/menu'))[0].stock,22);
 assert.equal((await a.api('/api/order',order)).id,o.id);assert.equal((await a.api('/api/menu'))[0].stock,22);
 await assert.rejects(a.api('/api/order',{...order,items:[{id:'pizza',quantity:3}]}),/already used/);
 await assert.rejects(a.api('/api/order',{...order,key:'bad-second-order',items:[{id:'pizza',quantity:3},{id:'invalid',quantity:1}]}),/unavailable/);assert.equal((await a.api('/api/menu'))[0].stock,22);
 await assert.rejects(a.api('/api/admin/state'),/demo kitchen/);await a.api('/api/admin/login',{});
 await a.api('/api/admin/order',{id:o.id,status:'preparing'});await a.api('/api/admin/order',{id:o.id,status:'cancelled'});assert.equal((await a.api('/api/menu'))[0].stock,24);
 const day=a.maxDay(a.today());const booking={day,slot:'17:30',party:8,key:'book-1'};
 const b=await a.api('/api/reserve',booking);await a.api('/api/reserve',{...booking,key:'book-2'});
 await assert.rejects(a.api('/api/reserve',{...booking,key:'book-3'}),/Not enough seats/);assert.equal((await a.api('/api/slots?day='+day))[0].remaining,4);
 await a.api('/api/cancel',{id:b.id});assert.equal((await a.api('/api/slots?day='+day))[0].remaining,12);
 await a.api('/api/admin/menu',{id:'pizza',price:1901,stock:3,enabled:true});
 a=adapter();await a.api('/api/config');assert.equal((await a.api('/api/menu'))[0].price,1901);
 assert.equal((await a.api('/api/mine')).orders[0].status,'cancelled');assert.equal((await a.api('/api/mine')).bookings.length,2);
 console.log('PASS: production static adapter — idempotency, rollback, inventory, kitchen gate, seating capacity, cancellation, and refresh persistence');
})().catch(e=>{console.error(e);process.exitCode=1});
