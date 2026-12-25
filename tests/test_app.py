import concurrent.futures, http.cookiejar, json, os, tempfile, threading, unittest
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError
from datetime import timedelta
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Handler, Store, ThreadingHTTPServer, now

PASS='staff-test-password-123'
class API:
    def __init__(self,base):
        self.base=base;self.client=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def req(self,path,data=None,status=200,origin=None):
        raw=None if data is None else json.dumps(data).encode()
        headers={} if data is None else {'Content-Type':'application/json','Origin':origin or self.base}
        try:
            with self.client.open(Request(self.base+path,data=raw,headers=headers),timeout=5) as r:code=r.status;out=json.loads(r.read())
        except HTTPError as e:code=e.code;out=json.loads(e.read())
        assert code==status,(path,code,status,out)
        return out
class TestApp(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=str(Path(self.temp.name)/'test.sqlite')
        self.srv=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.srv.store=Store(self.db,PASS)
        self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True);self.thread.start()
        self.base='http://127.0.0.1:'+str(self.srv.server_port)
        self.g=API(self.base);self.g.req('/api/session',{})
        self.a=API(self.base);self.a.req('/api/admin/login',{'password':PASS})
        self.tomorrow=(now().date()+timedelta(days=1)).isoformat()
    def tearDown(self):
        self.srv.shutdown();self.srv.server_close();self.thread.join();self.temp.cleanup()
    def order(self,key='1234567890abcdef',quantity=2):
        return {'key':key,'mode':'pickup','items':[{'id':'pizza','quantity':quantity}]}
    def reserve(self,key='1234567890abcdef',party=8):
        return {'key':key,'day':self.tomorrow,'slot':'17:30','party':party}
    def test_order_exact_total_idempotent(self):
        a=self.g.req('/api/order',self.order());b=self.g.req('/api/order',self.order());self.assertEqual(a,b);self.assertEqual(a['total'],3600);self.assertEqual(self.g.req('/api/menu')[0]['stock'],22)
        self.g.req('/api/order',self.order(quantity=3),409)
    def test_kitchen_order_transitions_and_inventory(self):
        o=self.g.req('/api/order',self.order());self.assertEqual(self.a.req('/api/admin/state')['orders'][0]['id'],o['id'])
        self.a.req('/api/admin/order',{'id':o['id'],'status':'completed'},409)
        self.a.req('/api/admin/order',{'id':o['id'],'status':'preparing'})
        self.a.req('/api/admin/order',{'id':o['id'],'status':'cancelled'})
        self.assertEqual(self.g.req('/api/menu')[0]['stock'],24)
        self.a.req('/api/admin/order',{'id':o['id'],'status':'cancelled'},409)
        self.assertEqual(self.g.req('/api/menu')[0]['stock'],24)
    def test_capacity_concurrent_cancellation(self):
        def reserve(i):
            g=API(self.base);g.req('/api/session',{})
            try:return g.req('/api/reserve',self.reserve(key='1234567890abcdef'+str(i)))
            except AssertionError:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(reserve,range(3)))
        self.assertEqual(sum(r is not None for r in results),2)
        self.assertEqual(self.g.req('/api/slots?day='+self.tomorrow)[0]['remaining'],4)
        b=self.g.req('/api/reserve',self.reserve(party=4));self.assertEqual(self.g.req('/api/slots?day='+self.tomorrow)[0]['remaining'],0)
        self.g.req('/api/cancel',{'id':b['id']});self.assertEqual(self.g.req('/api/slots?day='+self.tomorrow)[0]['remaining'],4)
    def test_isolation(self):
        o=self.g.req('/api/order',self.order());b=self.g.req('/api/reserve',self.reserve())
        g=API(self.base);g.req('/api/session',{});self.assertEqual(g.req('/api/mine'),{'orders':[],'bookings':[]});g.req('/api/cancel',{'id':b['id']},404);g.req('/api/admin/state',status=401)
        self.assertEqual(self.g.req('/api/mine')['orders'][0]['id'],o['id'])
    def test_server_price_and_validation(self):
        self.a.req('/api/admin/menu',{'id':'pizza','price':1999,'stock':1,'enabled':True})
        self.g.req('/api/order',self.order(),409)
        o=self.g.req('/api/order',dict(self.order(quantity=1),total=1));self.assertEqual(o['total'],1999)
        self.g.req('/api/order',self.order('abcdabcdabcdabcd',-1),400)
        self.g.req('/api/reserve',dict(self.reserve(),day='bad'),400)
        self.g.req('/api/reserve',dict(self.reserve(),party=True),400)
    def test_csrf_and_auth(self):
        self.g.req('/api/order',self.order(),403,origin='https://evil.invalid')
        self.g.req('/api/admin/login',{'password':'bad'},403)
        self.g.req('/api/admin/menu',{'id':'pizza','price':1000,'stock':1,'enabled':True},401)
        self.a.req('/api/admin/logout',{});self.a.req('/api/admin/state',status=401)
    def test_persistence_and_entry(self):
        self.g.req('/api/order',self.order());store=Store(self.db,PASS)
        with store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM orders').fetchone()[0],1)
        with self.g.client.open(self.base+'/') as r:self.assertIn(b'Gather around',r.read())
        with self.g.client.open(self.base+'/mode.js') as r:self.assertIn(b'false',r.read())
if __name__=='__main__':unittest.main()
