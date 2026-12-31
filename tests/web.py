"""A little web of made-up websites on this computer. python tests/web.py <port> to look at it by hand."""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PRINT = """
async function print() {
  const n = navigator, out = {}; out.a = [n.userAgent, n.language, n.hardwareConcurrency, n.deviceMemory, n.maxTouchPoints, n.plugins && n.plugins.length, n.doNotTrack, n.connection && n.connection.rtt];
  if (self.screen) out.b = [screen.width, screen.colorDepth]; out.c = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (n.userAgentData) await n.userAgentData.getHighEntropyValues(['platformVersion']);
  if (n.getBattery) try { await n.getBattery(); } catch {}
  if (n.storage) try { await n.storage.estimate(); } catch {}
  if (self.document) {
    const c = document.createElement('canvas'); c.width = 240; c.height = 60; const x = c.getContext('2d'); x.font = '14px Arial'; x.fillText('Cwm fjordbank gly', 2, 15); out.d = c.toDataURL().length;
    const g = document.createElement('canvas').getContext('webgl'); if (g) { const e = g.getExtension('WEBGL_debug_renderer_info'); out.e = g.getParameter(e.UNMASKED_RENDERER_WEBGL); }
    const s = document.createElement('span'); s.textContent = 'mmmmmmmmlli'; document.body.append(s); for (let i = 0; i < 40; i++) { s.style.fontFamily = `'Font ${i}', monospace`; s.offsetWidth; }
    const a = new OfflineAudioContext(1, 5000, 44100), o = a.createOscillator(); o.connect(a.createDynamicsCompressor()); o.start(0); await a.startRendering();
    if (n.mediaDevices) await n.mediaDevices.enumerateDevices(); speechSynthesis.getVoices();
    const r = new RTCPeerConnection(); r.createDataChannel(''); await r.createOffer();
    out.f = document.referrer;
  } else { const c = new OffscreenCanvas(240, 60), x = c.getContext('2d'); x.fillText('Cwm fjordbank gly', 2, 15); await c.convertToBlob(); }
  return out;
}"""
PAGES = {
    # Looks up everything there is
    ("site.test", "/"): """<!doctype html><title>Everything</title><body><input id=i><script src='http://print.tracker.test:%(p)s/print.js'></script><script>
print().then((o) => { document.title = 'done ' + JSON.stringify(o); });
document.cookie='mine=1; max-age=9999999'; const read = document.cookie; localStorage.setItem('who','x'); localStorage.getItem('who'); indexedDB.open('d'); caches.open('c'); navigator.serviceWorker.register('/sw.js');
navigator.geolocation.getCurrentPosition(()=>{},()=>{}); Notification.requestPermission(); try { navigator.mediaDevices.getUserMedia({video:true,audio:true}).catch(()=>{}) } catch {}
new Worker('/worker.js'); new Worker(URL.createObjectURL(new Blob(['navigator.hardwareConcurrency; navigator.deviceMemory;'])));
new WebSocket('ws://127.0.0.1:5939/'); fetch('chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/x.png').catch(()=>{});</script>
<iframe src='http://frame.other.test:%(p)s/frame'></iframe></body>""",
    ("print.tracker.test", "/print.js"): PRINT + """document.cookie='_track=abc123abc123abc; max-age=31000000'; addEventListener('keydown',()=>{}); document.addEventListener('mousemove',()=>{});
document.getElementById('i').addEventListener('input',()=>{});
new Image().src='http://px.tracker.test:%(p)s/px.gif?r='+screen.width+'x'+screen.height+'&tz='+encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone);""",
    ("frame.other.test", "/frame"): """<!doctype html><body>frame<script>navigator.hardwareConcurrency; localStorage.setItem('in_frame','1'); document.cookie='frame=1';
const c=document.createElement('canvas'),x=c.getContext('2d');x.fillText('Cwm fjordbank gly',2,15);c.toDataURL();</script>""",
    ("site.test", "/worker.js"): PRINT + "print();",
    ("site.test", "/sw.js"): "self.addEventListener('install',()=>{}); navigator.language;",
    # Looks up nothing. It draws a chart that can be seen, and two emoji to see whether they work, as WordPress does.
    ("clean.test", "/"): """<!doctype html><title>Clean</title><p>Nothing here.<canvas id=c></canvas><script>const x=document.getElementById('c').getContext('2d');x.fillText('A chart with words',5,5);x.getImageData(0,0,100,100);
const e=document.createElement('canvas'),y=e.getContext('2d');y.fillText('\U0001F3F3\\uFE0F\\u200D\U0001F308',0,0);e.toDataURL();</script>""",
    # Tries not to be noticed: takes clean functions from a frame, looks for traces of WebInsights, and breaks what a recorder could need
    ("sneaky.test", "/"): """<!doctype html><title>Sneaky</title><body><script>const f=document.createElement('iframe');document.body.append(f);const n=f.contentWindow.navigator;const got=[n.userAgent,n.hardwareConcurrency];
const T=Function.prototype.toString; document.title='sneaky '+JSON.stringify([T.call(HTMLCanvasElement.prototype.toDataURL), T.call(T), T.call(Object.getOwnPropertyDescriptor(Navigator.prototype,'userAgent').get),
HTMLCanvasElement.prototype.toDataURL.name, Object.getOwnPropertyNames(window).filter(x=>/^_?w[0-9a-f]{8}/.test(x)), navigator.webdriver, String(Error.prepareStackTrace)]);
JSON.stringify=()=>{throw 1}; Set.prototype.has=()=>true; Reflect.apply=()=>{throw 2}; Error.stackTraceLimit=0; Error.prepareStackTrace=()=>'nothing'; navigator.deviceMemory; Object.freeze(Error); navigator.maxTouchPoints;</script>""",
    # A shop and a newspaper with the same advertiser
    ("shop.test", "/"): """<!doctype html><title>Shop</title><h1>Shop</h1><img src="http://px.tracker.test:%(p)s/px.gif?id=1"><script src="/big.js"></script><script src="http://cdn.parts.test:%(p)s/part.js"></script>
<iframe src="http://frame.other.test:%(p)s/frame"></iframe><script>localStorage.setItem('basket','[1,2,3]'); document.cookie='basket=5; max-age=864000'; document.cookie='_fbp=fb.1.1700000000000.123456789012345678; max-age=7776000';
const r=indexedDB.open('store',1); r.onupgradeneeded=()=>r.result.createObjectStore('x'); r.onsuccess=()=>{const t=r.result.transaction('x','readwrite'); t.objectStore('x').put('v'.repeat(5000),'k');};
caches.open('v1').then(c=>c.put('/thing',new Response('hello'.repeat(1000)))); navigator.serviceWorker.register('/sw.js');</script>""",
    ("shop.test", "/big.js"): "/*" + "x" * 60000 + "*/",
    ("shop.test", "/sw.js"): "self.addEventListener('fetch',()=>{});",
    ("cdn.parts.test", "/part.js"): "window.part = 1;",
    ("news.test", "/"): "<!doctype html><title>News</title><p>News<img src='http://px.tracker.test:%(p)s/px.gif?id=2'>",
    # Tries to leave files on the computer without asking
    ("drop.test", "/"): """<!doctype html><title>Drop</title><body><script>
const link = (href, name) => { const a = document.createElement('a'); a.href = href; a.download = name; document.body.append(a); a.click(); };
link('/webinsights-test-1.bin', 'webinsights-test-1.bin'); setTimeout(() => link(URL.createObjectURL(new Blob(['x'])), 'webinsights-test-2.bin'), 400);
const f = document.createElement('iframe'); f.src = '/webinsights-test-3.bin'; document.body.append(f); setTimeout(() => { location.href = '/webinsights-test-4.bin'; }, 1000);</script>""",
    # Says something else than it is: text from a website must stay text
    ("evil.test", "/"): """<!doctype html><title>Evil</title><script>document.cookie='<img src=x onerror=alert(1)>=1; max-age=99999'; document.cookie='=cmd|calc!A1; max-age=99999';
localStorage.setItem('<b>x</b>','1'); for (let i = 0; i < 400; i++) document.cookie='n'+i+'='+'y'.repeat(3000); for (const what of ['nonsense','drawing\\\\n','<b>']) try { window.stop && 0 } catch {}</script>""",
}
HOSTS = sorted({host for host, _ in PAGES} | {"px.tracker.test"})
FLAGS = ("--host-resolver-rules=MAP *.test 127.0.0.1",)


class Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        host, path, port = self.headers["Host"].split(":")[0], self.path.split("?")[0], self.server.server_address[1]
        page = PAGES.get((host, path))
        kind = "application/octet-stream" if path.endswith(".bin") else "text/javascript" if path.endswith(".js") else "image/gif" if path.endswith(".gif") else "text/html; charset=utf-8"
        body = (page.replace("%(p)s", str(port)) if page else "").encode()
        self.send_response(200 if page or path.endswith((".gif", ".bin")) else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if path.endswith((".gif", ".js")):
            self.send_header("Cache-Control", "max-age=86400")
        if path == "/px.gif":
            self.send_header("Set-Cookie", "uid=99887766aabbccdd; Max-Age=31536000; Path=/; SameSite=None; Secure")
        if path == "/":
            self.send_header("Set-Cookie", "session=s1; HttpOnly; Path=/")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    request_queue_size = 200        # several browsers open several pages at once


class Web:
    def __init__(self, port: int = 0):
        self.server = Server(("127.0.0.1", port), Answer)
        self.port = self.server.server_address[1]
        self.flags = (*FLAGS, "--unsafely-treat-insecure-origin-as-secure=" + ",".join(self.address(host)[:-1] for host in HOSTS))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def address(self, host: str) -> str:
        return f"http://{host}:{self.port}/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    web = Web(int(sys.argv[1]))
    print(web.address("site.test"), web.flags)
    threading.Event().wait()
