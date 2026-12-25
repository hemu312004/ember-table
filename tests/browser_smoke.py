"""Actual Chromium entry point smoke test in backend + static modes."""
import functools, http.server, os, tempfile, threading
from datetime import date,timedelta
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import Handler, Store, ThreadingHTTPServer, now
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
PASS="staff-test-password-123"
def test_browser(browser,base,static,mobile=False):
    context=browser.new_context(viewport={"width":390,"height":844} if mobile else {"width":1440,"height":1000},is_mobile=mobile,has_touch=mobile)
    page=context.new_page()
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(base,wait_until="networkidle")
    page.get_by_role("heading",name="Gather around the embers.").wait_for()
    page.get_by_role("button",name="Add The Hearth Margherita to bag").click()
    page.get_by_role("button",name="Your bag 1").click()
    page.get_by_role("button",name="Place sample order").click()
    page.get_by_role("heading",name="Order received").wait_for()
    page.get_by_role("button",name="Track your order").click()
    page.get_by_text("received",exact=True).wait_for()
    page.get_by_role("button",name="Close",exact=True).click()
    page.locator("#date").fill((now().date()+timedelta(days=1)).isoformat())
    page.get_by_role("button",name="17:30, 20 seats available").click()
    page.get_by_role("button",name="Confirm reservation").click()
    page.get_by_role("heading",name="Table reserved").wait_for()
    page.get_by_role("button",name="Close",exact=True).click()
    page.get_by_role("button",name="Kitchen workspace").click()
    if static: page.get_by_role("button",name="Open demo kitchen").click()
    else:
        page.get_by_label("Staff passcode").fill(PASS)
        page.get_by_role("button",name="Sign in").click()
    page.get_by_role("heading",name="1 active orders").wait_for()
    page.get_by_role("button",name="preparing",exact=True).click()
    page.get_by_text("preparing",exact=True).wait_for()
    page.get_by_role("button",name="ready",exact=True).click()
    page.get_by_text("ready",exact=True).wait_for()
    page.get_by_role("button",name="completed",exact=True).click()
    page.get_by_text("completed",exact=True).wait_for()
    page.get_by_role("button",name="Close",exact=True).click()
    page.reload(wait_until="networkidle")
    page.get_by_role("button",name="My visits").click()
    page.get_by_text("completed",exact=True).wait_for()
    page.get_by_text("confirmed",exact=True).wait_for()
    page.on("dialog",lambda d:d.accept())
    page.get_by_role("button",name="Cancel reservation").click()
    page.get_by_text("cancelled",exact=True).wait_for()
    page.get_by_role("button",name="Close",exact=True).click()
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"),"Horizontal overflow"
    assert not errors,errors
    if os.environ.get("EMBER_SCREENSHOT"):
        page.screenshot(path=str(ROOT/("mobile-preview.png" if mobile else "desktop-preview.png")),full_page=True)
    context.close()
    print(("STATIC" if static else "SQLITE"),("390px MOBILE" if mobile else "1440px DESKTOP"),"checkout → reserve → kitchen → refresh → cancellation PASS")
def run():
    with tempfile.TemporaryDirectory() as tmp:
        local=ThreadingHTTPServer(("127.0.0.1",0),Handler);local.store=Store(str(Path(tmp)/"db.sqlite"),PASS)
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self,*args):pass
        public=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT/"public")))
        for s in (local,public):threading.Thread(target=s.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or None,args=["--no-sandbox"])
                test_browser(browser,f"http://127.0.0.1:{local.server_port}",False)
                test_browser(browser,f"http://127.0.0.1:{public.server_port}",True,True)
                browser.close()
        finally:
            for s in (local,public):s.shutdown();s.server_close()
if __name__=="__main__":run()
