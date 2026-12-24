"""Speech to text by the browser that is already on this PC: Chrome's own recognizer,
in a window-less process of its own, fed with sound from here (the microphone, or
what the PC is playing). It writes Turkish far better than the small offline model
and needs no key; the sound goes to Google, as with dictation in Chrome itself."""
from __future__ import annotations

import ctypes
import http.server
import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import urllib.request
import winreg
from pathlib import Path

RATE = 16000
START_S = 6  # a browser that has not come up by then is not going to
FINISH_S = 2.5  # for the last words, after the sound has ended
IDLE_S = 600
STUCK = 400  # pieces of sound (12 s) the browser has not fetched: it hangs or is gone
PROFILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Freefall" / "ear"
PAGE = """<!doctype html><meta charset=utf-8><title>Kuzgun</title><script>
const key=location.search,post=o=>fetch('/heard'+key,{method:'POST',body:JSON.stringify(o)});
const ctx=new AudioContext({sampleRate:16000});
// The browser's own translator: one for each pair of languages. The first time it downloads the pair, for which
// the browser wants a user's gesture: create() is then called from outside, see Ear._gesture.
const made={},wanted={};
const create=(from,to)=>Translator.create({sourceLanguage:from,targetLanguage:to}).then(wanted[from+to],()=>wanted[from+to](null));
const translator=(from,to)=>made[from+to]??=(async()=>{
  if(!self.Translator)return null;
  const state=await Translator.availability({sourceLanguage:from,targetLanguage:to});
  if(state=='unavailable')return null;
  const t=new Promise(r=>wanted[from+to]=r);
  if(state=='available')create(from,to);else post({gesture:[from,to]});
  return t;
})().catch(()=>null);
async function session(id,lang,to){
  const dest=ctx.createMediaStreamDestination(),r=new webkitSpeechRecognition();
  let at=0,over=false,rest=new Uint8Array(0);
  r.lang=lang;r.continuous=true;r.interimResults=true;
  let t=null,next=null,busy=null,at0=0,td='';
  if(to)translator(lang.slice(0,2),to).then(x=>t=x);
  const tell=async()=>{ // the newest words only: a translation takes about as long as a word
    await null; // so `busy` is set before this ends
    while(next){
      const [done,open]=next;next=null;
      if(!to){post({id,done,open});continue}
      if(done.length>at0){const fresh=done.slice(at0);at0=done.length;td+=' '+(t?await t.translate(fresh):fresh)}
      post({id,done,open,translated:[td,open&&t?await t.translate(open):open]});
    }
    busy=null;
  };
  r.onresult=e=>{let done='',open='';for(const x of e.results)x.isFinal?done+=x[0].transcript:open+=x[0].transcript;
    next=[done,open];busy??=tell()};
  r.onerror=e=>post({id,error:e.error});
  r.onend=async()=>{over=true;await busy;post({id,end:1})};
  r.start(dest.stream.getAudioTracks()[0]);
  const sound=(await fetch('/sound'+key+'&id='+id)).body.getReader();
  for(;;){
    const {done,value}=await sound.read();
    if(done||over){sound.cancel();break} // the browser keeps six connections to one place: none may be left open
    const a=new Uint8Array(rest.length+value.length);a.set(rest);a.set(value,rest.length);
    const n=a.length&~1,p=new Int16Array(a.buffer.slice(0,n));rest=a.slice(n);
    if(!p.length)continue;
    const b=ctx.createBuffer(1,p.length,16000),d=b.getChannelData(0);
    for(let i=0;i<p.length;i++)d[i]=p[i]/32768;
    const s=ctx.createBufferSource();s.buffer=b;s.connect(dest);
    at=Math.max(at,ctx.currentTime+.03);s.start(at);at+=b.duration;
  }
  setTimeout(()=>{if(!over)r.stop()},Math.max(0,(at-ctx.currentTime)*1000)+40);
}
(async()=>{for(;;){const o=await (await fetch('/next'+key)).json();if(o.id)session(o.id,o.lang,o.to)}})();
</script>"""


class Deaf(RuntimeError):
    """The browser's recognizer cannot be used now."""


class Server(http.server.ThreadingHTTPServer):
    """For a page on this PC. A connection the browser drops is nothing to report."""
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def browser() -> str | None:
    for exe in ("chrome.exe", "msedge.exe"):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}")
            except OSError:
                continue
            if path and os.path.exists(path.strip('"')):
                return path.strip('"')
    return None


class Session:
    """One stretch of sound. feed(pcm), then finish() for the words; on_text(done, open) as they come,
    and with a language to translate to also their translations, (done, open)."""

    def __init__(self, on_text=None):
        self.sound, self.on_text = queue.Queue(), on_text
        self.done = self.open = ""
        self.error, self.over = None, threading.Event()

    @property
    def text(self) -> str:
        return " ".join(f"{self.done} {self.open}".split())

    @property
    def stuck(self) -> bool:
        return self.sound.qsize() > STUCK

    def feed(self, pcm: bytes) -> None:
        self.sound.put(pcm)

    def finish(self, wait: float = FINISH_S) -> str:
        self.sound.put(None)
        end = time.monotonic() + START_S
        while self.sound.qsize() and not self.over.wait(.05):  # the browser is still coming up
            if time.monotonic() > end:
                self.error = self.error or "the browser did not start"
                break
        else:
            self.over.wait(wait)
        if self.error and not self.text:
            raise Deaf(self.error)
        return self.text


def _bind(process) -> None:
    """The browser ends with this process, however that ends."""
    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = ctypes.c_void_p
    job = ctypes.c_void_p(k.CreateJobObjectW(None, None))
    limits = (ctypes.c_byte * 144)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000  # KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(job, 9, limits, len(limits))
    k.AssignProcessToJobObject(job, ctypes.c_void_p(int(process._handle)))


class Ear:
    def __init__(self):
        self.lock, self.process, self.server = threading.Lock(), None, None
        self.ready, self.waiting, self.sessions = threading.Event(), queue.Queue(), {}
        self.key, self.count = secrets.token_hex(16), 0  # no other page on this PC may talk to it

    @property
    def alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def warm(self) -> None:
        with self.lock:
            if self.alive:
                return
            exe = browser()
            if not exe:
                raise Deaf("no Chrome or Edge on this PC")
            if self.server is None:
                self.server = Server(("127.0.0.1", 0), self._handler())
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
            self.ready.clear()
            self._forget()
            PROFILE.mkdir(parents=True, exist_ok=True)
            (PROFILE / "DevToolsActivePort").unlink(missing_ok=True)
            self.process = subprocess.Popen(
                [exe, "--headless=new", f"--user-data-dir={PROFILE}", "--no-first-run", "--no-default-browser-check",
                 "--autoplay-policy=no-user-gesture-required", "--disable-extensions", "--disable-gpu", "--mute-audio", "--remote-debugging-port=0",
                 "--disable-background-timer-throttling", f"http://127.0.0.1:{self.server.server_port}/?{self.key}"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            _bind(self.process)
            self.used = time.monotonic()
            threading.Thread(target=self._tire, args=(self.process,), daemon=True).start()

    def _tire(self, process) -> None:
        """A browser nobody has spoken to for a while goes: it holds a few hundred MB."""
        while process.poll() is None:
            time.sleep(15)
            if self.sessions:
                self.used = time.monotonic()
            elif time.monotonic() - self.used > IDLE_S:
                process.terminate()

    def _gesture(self, languages) -> None:
        """Lets the page download a pair of languages (about 25 s, once on this PC)."""
        from websockets.sync.client import connect
        port = (PROFILE / "DevToolsActivePort").read_text().split()[0]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as reply:
            page = next(t for t in json.load(reply) if t["type"] == "page" and self.key in t["url"])
        with connect(page["webSocketDebuggerUrl"]) as tab:
            call = f"create({json.dumps(languages[0])},{json.dumps(languages[1])});0"
            tab.send(json.dumps(dict(id=1, method="Runtime.evaluate", params=dict(expression=call, userGesture=True))))
            tab.recv(timeout=10)

    def listen(self, lang: str = "tr-TR", on_text=None, to: str | None = None) -> Session:
        """to: a language code; then on_text gets the translation too."""
        self.warm()
        self.used = time.monotonic()
        self.count += 1
        session = self.sessions[self.count] = Session(on_text)
        self.waiting.put(dict(id=self.count, lang=lang, to=to))
        return session

    @staticmethod
    def _end(session) -> None:
        session.over.set()
        session.sound.put(None)  # whoever waits for more of its sound goes on

    def close(self) -> None:
        if self.alive:
            self.process.terminate()
            self.process.wait(5)
        self._forget()

    def _forget(self) -> None:
        """The browser that had these sessions is gone."""
        self.waiting, sessions, self.sessions = queue.Queue(), self.sessions, {}
        for session in list(sessions.values()):
            session.error = session.error or "aborted"
            self._end(session)

    def _handler(ear):
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def reply(self, body: bytes, kind="application/json"):
                self.send_response(200)
                self.send_header("Content-Type", kind + "; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def allowed(self):
                if ear.key in self.path:
                    return True
                self.send_error(404)
                return False

            def do_GET(self):
                if not self.allowed():
                    return
                if self.path.startswith("/next"):
                    ear.ready.set()
                    try:
                        self.reply(json.dumps(ear.waiting.get(timeout=20)).encode())
                    except queue.Empty:
                        self.reply(b"{}")
                elif self.path.startswith("/sound"):
                    session = ear.sessions.get(int(self.path.rpartition("=")[2]))
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    while session and (pcm := session.sound.get()) is not None and not session.over.is_set():
                        self.wfile.write(b"%x\r\n%s\r\n" % (len(pcm), pcm))
                        self.wfile.flush()
                    self.wfile.write(b"0\r\n\r\n")
                else:
                    self.reply(PAGE.encode(), "text/html")

            def do_POST(self):
                if not self.allowed():
                    return
                told = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.reply(b"{}")
                if told.get("gesture"):
                    ear._gesture(told["gesture"])
                    return
                session = ear.sessions.get(told.get("id"))
                if session is None:
                    return
                if "done" in told:
                    session.done, session.open = told["done"], told["open"]
                    if session.on_text:
                        session.on_text(session.done, session.open, *([told["translated"]] if "translated" in told else []))
                elif told.get("error"):
                    session.error = told["error"]
                elif told.get("end"):
                    ear.sessions.pop(told["id"], None)
                    ear._end(session)
        return Handler


ear = Ear()
