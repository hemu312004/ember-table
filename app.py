"""Loopback-only restaurant demo. No actual commerce or PII."""
import argparse, hashlib, hmac, json, os, re, secrets, sqlite3, time, threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
MENU = json.loads((PUBLIC / "menu.json").read_text())
SLOTS = ("17:30","18:00","18:30","19:00","19:30","20:00","20:30","21:00")
ZONE = ZoneInfo("America/New_York")
CAPACITY = 20
class Error(Exception):
    def __init__(self,status,msg): self.status,self.msg=status,msg; super().__init__(msg)
def need(ok,msg="Invalid request",status=400):
    if not ok: raise Error(status,msg)
def integer(x,a,b): return type(x)==int and a<=x<=b
def txt(x,n=64): return isinstance(x,str) and 1<=len(x)<=n and not any(ord(c)<32 for c in x)
def now(): return datetime.now(ZONE)
def date_valid(day):
    try:
        d=datetime.strptime(day,"%Y-%m-%d").date()
        return now().date()<=d<=now().date()+timedelta(days=14) and d.isoformat()==day
    except (ValueError,TypeError): return False
def digest(s): return hashlib.sha256(s.encode()).hexdigest()

class Store:
    def __init__(self, path, password):
        self.path,self.password=path,password
        self.login_attempts=[];self.lock=threading.Lock()
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS menu(id TEXT PRIMARY KEY, price INTEGER NOT NULL CHECK(price>=0), stock INTEGER NOT NULL CHECK(stock>=0), enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN(0,1)));
            CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, role TEXT NOT NULL, expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, owner TEXT NOT NULL, mode TEXT NOT NULL, status TEXT NOT NULL, total INTEGER NOT NULL, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS order_items(order_id TEXT REFERENCES orders(id), item_id TEXT REFERENCES menu(id), quantity INTEGER NOT NULL, price INTEGER NOT NULL, PRIMARY KEY(order_id,item_id));
            CREATE TABLE IF NOT EXISTS bookings(id TEXT PRIMARY KEY, owner TEXT NOT NULL, day TEXT NOT NULL, slot TEXT NOT NULL, party INTEGER NOT NULL, created INTEGER NOT NULL, status TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(owner TEXT, action TEXT, key TEXT, fingerprint TEXT, result TEXT, PRIMARY KEY(owner,action,key));
            CREATE INDEX IF NOT EXISTS bookings_slot ON bookings(day,slot,status);
            """)
            c.executemany("INSERT OR IGNORE INTO menu(id,price,stock) VALUES(:id,:price,:stock)", MENU)
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10); c.row_factory=sqlite3.Row; c.execute("PRAGMA foreign_keys=ON");return c
    def session(self,c,token):
        return c.execute("SELECT * FROM sessions WHERE token=? AND expires>?",(digest(token),int(time.time()))).fetchone() if token else None
    def check_password(self,password):
        with self.lock:
            t=time.monotonic();self.login_attempts=[x for x in self.login_attempts if t-x<60]
            need(len(self.login_attempts)<8,"Too many staff sign-in attempts; retry in one minute",429)
            ok=isinstance(password,str) and len(password)<=128 and hmac.compare_digest(password,self.password)
            if not ok:self.login_attempts.append(t)
            else:self.login_attempts.clear()
            need(ok,"Incorrect staff passcode",403)
    def create_session(self,c,role):
        token=secrets.token_urlsafe(32);c.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),role,int(time.time())+3600*6));return token
    def menu(self,c):
        rows={r["id"]:dict(r) for r in c.execute("SELECT * FROM menu")}
        return [dict(m,**{k:rows[m["id"]][k] for k in ("price","stock","enabled")}) for m in MENU]
    def slots(self,c,day):
        need(date_valid(day),"Choose a date within 14 days")
        used={r["slot"]:r["n"] for r in c.execute("SELECT slot,SUM(party) n FROM bookings WHERE day=? AND status='confirmed' GROUP BY slot",(day,))}
        return [{"time":s,"remaining":0 if datetime.fromisoformat(day+"T"+s).replace(tzinfo=ZONE)<=now() else CAPACITY-used.get(s,0)} for s in SLOTS]
    def order(self,c,oid):
        r=c.execute("SELECT id,mode,status,total,created FROM orders WHERE id=?",(oid,)).fetchone()
        if r is None:return None
        return dict(r,items=[dict(x) for x in c.execute("SELECT item_id,quantity,price FROM order_items WHERE order_id=?",(oid,))])
    def booking(self,c,bid):
        r=c.execute("SELECT id,day,slot,party,created,status FROM bookings WHERE id=?",(bid,)).fetchone()
        return dict(r) if r else None
    def reliable(self,c,owner,action,data,fn):
        key=data.get("key"); need(isinstance(key,str) and re.fullmatch(r"[a-f0-9-]{16,64}",key),"Missing request key")
        fp=digest(json.dumps(data,sort_keys=True,separators=(",",":")))
        row=c.execute("SELECT fingerprint,result FROM requests WHERE owner=? AND action=? AND key=?",(owner,action,key)).fetchone()
        if row:
            need(row["fingerprint"]==fp,"Request key already used",409)
            return json.loads(row["result"])
        need(c.execute("SELECT COUNT(*) FROM requests WHERE owner=?",(owner,)).fetchone()[0]<100,"Demo session request limit reached",429)
        result=fn();c.execute("INSERT INTO requests VALUES(?,?,?,?,?)",(owner,action,key,fp,json.dumps(result)));return result
    def submit_order(self,c,owner,d):
        need(d.get("mode") in ("pickup","dine-in"),"Choose pickup or dine-in")
        items=d.get("items");need(isinstance(items,list) and 1<=len(items)<=5,"Choose menu items")
        seen=set();total=0; rows=[]
        for x in items:
            need(isinstance(x,dict),"Invalid item");i=x.get("id");q=x.get("quantity")
            need(isinstance(i,str) and i not in seen and integer(q,1,10),"Invalid quantity or duplicate item")
            seen.add(i); r=c.execute("SELECT * FROM menu WHERE id=?",(i,)).fetchone();need(r and r["enabled"] and r["stock"]>=q,"Item unavailable",409)
            total+=r["price"]*q;rows.append((i,q,r["price"]))
        oid=secrets.token_hex(6).upper();c.execute("INSERT INTO orders VALUES(?,?,?,?,?,?)",(oid,owner,d["mode"],"received",total,int(time.time())))
        for i,q,p in rows:
            c.execute("UPDATE menu SET stock=stock-? WHERE id=?",(q,i))
            c.execute("INSERT INTO order_items VALUES(?,?,?,?)",(oid,i,q,p))
        return self.order(c,oid)
    def reserve(self,c,owner,d):
        day,slot,party=d.get("day"),d.get("slot"),d.get("party")
        need(date_valid(day) and slot in SLOTS and integer(party,1,8),"Choose valid date, time and party size")
        remain=next(r["remaining"] for r in self.slots(c,day) if r["time"]==slot)
        need(remain>=party,"Not enough seats in this slot",409)
        bid=secrets.token_hex(6).upper();c.execute("INSERT INTO bookings VALUES(?,?,?,?,?,?,?)",(bid,owner,day,slot,party,int(time.time()),"confirmed"))
        return self.booking(c,bid)
    def change_order(self,c,oid,status):
        row=c.execute("SELECT status FROM orders WHERE id=?",(oid,)).fetchone();need(row,"Order not found",404)
        allowed={"received":{"preparing","cancelled"},"preparing":{"ready","cancelled"},"ready":{"completed"}}
        need(status in allowed.get(row["status"],set()),"Invalid status transition",409)
        if status=="cancelled":
            for r in c.execute("SELECT item_id,quantity FROM order_items WHERE order_id=?",(oid,)):
                c.execute("UPDATE menu SET stock=stock+? WHERE id=?",(r["quantity"],r["item_id"]))
        c.execute("UPDATE orders SET status=? WHERE id=?",(status,oid));return self.order(c,oid)

class Handler(SimpleHTTPRequestHandler):
    server_version="EmberTable/1"
    def __init__(self,*a,**kw):super().__init__(*a,directory=str(PUBLIC),**kw)
    def log_message(self,*a): pass
    def end_headers(self):
        self.send_header("X-Content-Type-Options","nosniff");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Cache-Control","no-store");super().end_headers()
    def cookie(self,name):
        for chunk in self.headers.get("Cookie","").split(";"):
            k,sep,v=chunk.strip().partition("=")
            if sep and k==name:return v
        return ""
    def respond(self,status,value,cookie=None):
        raw=json.dumps(value).encode();self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8");self.send_header("Content-Length",str(len(raw)))
        if cookie: self.send_header("Set-Cookie",cookie)
        self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        if self.path == "/mode.js":
            raw=b"window.EMBER_STATIC=false;"
            self.send_response(200);self.send_header("Content-Type","application/javascript");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
        elif urlsplit(self.path).path.startswith("/api/"): self.api("GET")
        else: super().do_GET()
    def do_POST(self): self.api("POST")
    def api(self,method):
        try:
            need(self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"),"Local host required",403)
            store=self.server.store; path=urlsplit(self.path).path; q=parse_qs(urlsplit(self.path).query)
            if method=="POST":
                need(self.headers.get("Origin") in ("http://"+self.headers.get("Host",""),"https://"+self.headers.get("Host","")),"Cross-origin request blocked",403)
                need(self.headers.get("Content-Type","").split(";")[0]=="application/json","JSON required",415)
                try:n=int(self.headers.get("Content-Length",0));need(0<n<=8192,"Body too large or empty",413);d=json.loads(self.rfile.read(n));need(isinstance(d,dict),"Object required")
                except (ValueError,UnicodeError):raise Error(400,"Malformed JSON")
            else:d={}
            token=self.cookie("ember_session")
            with store.connect() as c:
                if method=="POST":c.execute("BEGIN IMMEDIATE")
                s=store.session(c,token);owner=digest(token) if s else None;role=s["role"] if s else ""
                if path=="/api/config" and method=="GET":
                    self.respond(200,{"mode":"backend","today":now().date().isoformat(),"timezone":"America/New_York","role":role});return
                if path=="/api/session" and method=="POST":
                    need(not role or role=="guest","Sign out before switching",409);t=token if s else store.create_session(c,"guest");result={"role":"guest"};cookie=f"ember_session={t}; HttpOnly; SameSite=Strict; Path=/; Max-Age=21600"
                elif path=="/api/admin/login" and method=="POST":
                    store.check_password(d.get("password"))
                    if self.cookie("ember_staff"):c.execute("DELETE FROM sessions WHERE token=? AND role='admin'",(digest(self.cookie("ember_staff")),))
                    t=store.create_session(c,"admin");result={"role":"admin"};cookie=f"ember_staff={t}; HttpOnly; SameSite=Strict; Path=/; Max-Age=21600"
                elif path=="/api/admin/logout" and method=="POST":
                    st=self.cookie("ember_staff")
                    if st:c.execute("DELETE FROM sessions WHERE token=?",(digest(st),))
                    result={"ok":True};cookie="ember_staff=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                else:
                    cookie=None
                    if path=="/api/menu" and method=="GET":result=store.menu(c)
                    elif path=="/api/slots" and method=="GET":result=store.slots(c,q.get("day",[""])[0])
                    elif path.startswith("/api/admin/"):
                        staff=store.session(c,self.cookie("ember_staff"));need(staff and staff["role"]=="admin","Staff sign-in required",401)
                        if path=="/api/admin/state" and method=="GET":result={"orders":[store.order(c,r[0]) for r in c.execute("SELECT id FROM orders ORDER BY created DESC LIMIT 200")],"bookings":[store.booking(c,r[0]) for r in c.execute("SELECT id FROM bookings ORDER BY day,slot LIMIT 200")],"menu":store.menu(c)}
                        elif path=="/api/admin/order" and method=="POST":result=store.change_order(c,d.get("id"),d.get("status"))
                        elif path=="/api/admin/menu" and method=="POST":
                            i=d.get("id");need(isinstance(i,str) and integer(d.get("price"),100,100000) and integer(d.get("stock"),0,1000) and type(d.get("enabled")) is bool,"Invalid price or stock")
                            need(c.execute("UPDATE menu SET price=?,stock=?,enabled=? WHERE id=?",(d["price"],d["stock"],int(d["enabled"]),i)).rowcount,"Item not found",404);result=store.menu(c)
                        else:raise Error(404,"Not found")
                    else:
                        need(role=="guest","Begin a guest session",401)
                        if path=="/api/order" and method=="POST":result=store.reliable(c,owner,"order",d,lambda:store.submit_order(c,owner,d))
                        elif path=="/api/reserve" and method=="POST":result=store.reliable(c,owner,"reserve",d,lambda:store.reserve(c,owner,d))
                        elif path=="/api/mine" and method=="GET":result={"orders":[store.order(c,r[0]) for r in c.execute("SELECT id FROM orders WHERE owner=? ORDER BY created DESC",(owner,))],"bookings":[store.booking(c,r[0]) for r in c.execute("SELECT id FROM bookings WHERE owner=? ORDER BY created DESC",(owner,))]}
                        elif path=="/api/cancel" and method=="POST":
                            row=c.execute("SELECT * FROM bookings WHERE id=? AND owner=?",(d.get("id"),owner)).fetchone();need(row,"Reservation not found",404);need(row["status"]=="confirmed","Already cancelled",409);c.execute("UPDATE bookings SET status='cancelled' WHERE id=?",(row["id"],));result=store.booking(c,row["id"])
                        else:raise Error(404,"Not found")
                c.commit()
            self.respond(200,result,cookie)
        except Error as e:self.respond(e.status,{"error":e.msg})
        except (TypeError,sqlite3.Error,ValueError):self.respond(400,{"error":"Invalid or conflicting request"})
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",default=str(ROOT/"ember.sqlite"));p.add_argument("--port",type=int,default=8778);a=p.parse_args()
    password=os.environ.get("EMBER_STAFF_PASSWORD") or secrets.token_urlsafe(12)
    if len(password)<12:raise SystemExit("EMBER_STAFF_PASSWORD must be at least 12 characters")
    srv=ThreadingHTTPServer(("127.0.0.1",a.port),Handler);srv.store=Store(a.db,password)
    print(f"EMBER TABLE loopback demo: http://127.0.0.1:{a.port}\nStaff passcode: {password}",flush=True)
    srv.serve_forever()
if __name__=="__main__":main()
