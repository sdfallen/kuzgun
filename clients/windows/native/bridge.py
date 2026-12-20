"""One request per child. Private inherited pipes, no server, shell or command-line task."""
import asyncio
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time


def emit(event, **payload):
    print(json.dumps(dict(event=event, **payload), ensure_ascii=True), flush=True)


def validate(req):
    task = req["text"].strip()
    mode = req["mode"]
    model = req["model"]
    if not 0 < len(task) <= 4000 or mode not in ("dry", "guide", "background", "drive"):
        raise ValueError("Görev veya mod geçersiz.")
    if not re.fullmatch(r"[a-zA-Z0-9._-]{0,80}", model) or req.get("share") is not True:
        raise ValueError("Model veya paylaşım izni geçersiz.")
    if mode in ("drive", "background"):
        if model == "demo" or req.get("live") != "live" or not req.get("hwnd") or not req.get("pid"):
            raise PermissionError("Canlı işlem için hedef, ChatGPT ve açık onay gerekli.")
    return task, mode, model


def account():
    from freefall.providers import chatgpt
    exe = chatgpt.find_codex()
    return chatgpt.login_status(exe) if exe else "missing"


def outcome(mode, result, sent, said):
    """Framework completion describes a model turn, not a verified OS effect."""
    if mode == "dry" and result.status in ("done", "asked", "unverified", "max_turns"):
        return "preview", "Yalnızca önizleme. Fare veya klavye girdisi gönderilmedi."
    if mode in ("drive", "background") and result.status in ("done", "unverified", "asked", "max_turns"):
        if not sent:
            return "no_input", "Hedefe girdi gönderilmedi. Modelin bildirdiği sonuç doğrulanmadı."
        return ("reported" if result.status == "done" else result.status,
                f"{sent} girdi adımı gönderildi. Sonucu hedef pencerede kontrol et.")
    return result.status, result.error or result.summary or "\n".join(said)


class Channel:
    def __init__(self, stop, ui_pid):
        self.stop = stop
        self.ui_pid = ui_pid
        self.question = None
        self.reply = None

    def listen(self):
        try:
            while not self.stop.stopped:
                line = sys.stdin.buffer.raw.readline(2048)
                if not line:
                    break
                item = json.loads(line)
                if item.get("op") == "stop":
                    break
                if self.question and item.get("id") == self.question and self.reply is None:
                    self.reply = item.get("allow") is True
        except (ValueError, OSError, AttributeError):
            pass
        self.stop.trigger("Kullanıcı durdurdu veya bağlantı kesildi.")

    def takeover(self, kind, key, at):
        from target import gui, pid
        try:
            if self.question and pid(gui.GetForegroundWindow()) == self.ui_pid:
                return
        except Exception:
            pass
        self.stop.trigger("Kullanıcı kontrolü devraldı.")

    async def ask(self, cmd, verdict):
        if self.stop.stopped:
            return False
        self.reply = None
        self.question = secrets.token_hex(16)
        try:
            emit("confirm", id=self.question, text=cmd.as_written, reason=verdict.reason)
            until = time.monotonic() + 60
            while not self.stop.stopped and time.monotonic() < until:
                if self.reply is not None:
                    if not self.reply:
                        break
                    return True
                await asyncio.sleep(.03)
            self.stop.trigger("İşlem onaylanmadı.")
            return False
        finally:
            self.question = None


async def run(req):
    task, mode, model = validate(req)
    from target import Background, Drive, Window
    from freefall.act.backend import make_input_backend
    from freefall.act.executor import Executor, INPUT_VERBS, ExecResult
    from freefall.act.interrupt import UserInputMonitor
    from freefall.brain import Brain, BrainConfig
    from freefall.capture.backends import make_backend
    from freefall.capture.capturer import Capturer
    from freefall.capture.displays import pick_display
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    from freefall.commands import SHOW_VERBS
    from freefall.config import Config
    from freefall.decide import get_decider
    from freefall.providers import get_provider, chatgpt
    from freefall.providers.fake import FakeProvider
    from freefall.safety import KillSwitch, SafetyGate
    from freefall.safety.gate import Verdict
    live = mode in ("drive", "background")
    clock, stop, ring = SessionClock(), KillSwitch(), FrameRing(5)
    channel = Channel(stop, int(req["ui"]))
    threading.Thread(target=channel.listen, daemon=True).start()
    window = Window(req["hwnd"], req["pid"]) if req.get("hwnd") else None
    display = window.geometry if window else pick_display(1)
    if mode == "drive":
        window.check(True)
    backend = (Drive(window, stop) if mode == "drive" else
               Background(window, stop) if live else make_input_backend(False))
    cfg = Config(data_dir=str(Path(os.environ["LOCALAPPDATA"]) / "FreefallDesktop" / "brain"),
                 provider="chatgpt:" + model, decider="local", app_notes=False)
    decider = get_decider("local", cfg)
    if model == "demo":
        provider = FakeProvider(script=(
            'say "Turuncu kutu örnek bir işaret. Tıklama ve yazma yapılmaz."\n'
            'box 70 64 195 76 "Örnek alan"\narrow 295 172 240 144\npoint 88 92 "Başlangıç"\n'
            'done "Çevrimdışı gösterim tamamlandı."\n'), delay_s=.035)
    else:
        provider = get_provider(cfg.provider, cfg)

    class DesktopGate(SafetyGate):
        def ordered_verdict(self, cmd, v):
            v = super().ordered_verdict(cmd, v)
            if live and cmd.verb in INPUT_VERBS - {"wait"} and v.action == "allow":
                return Verdict("confirm", reason="Seçilen pencereye tek işlem")
            return v

    class DesktopExecutor(Executor):
        sent = 0
        async def execute(self, cmd, frame):
            if live and cmd.verb in ("hold", "release", "drag"):
                stop.trigger("Sürekli basma ve sürükleme kapalı.")
                return ExecResult(cmd, error=stop.reason)
            if mode == "dry":
                if cmd.verb in INPUT_VERBS - {"wait"}:
                    emit("step", text=cmd.as_written[:500])
            elif live and cmd.verb in ("answer", "el_answer"):
                pass  # a model's free-form answer isn't evidence of a dispatched command
            elif cmd.verb in SHOW_VERBS and frame:
                emit("draw", verb=cmd.verb, args=cmd.args, width=frame.width, height=frame.height,
                     x=display.x, y=display.y, w=display.width_pt, h=display.height_pt)
            elif cmd.verb == "say":
                if mode == "guide" or not live:
                    emit("answer", text=cmd.args["text"])
            try:
                result = await super().execute(cmd, frame)
            except Exception as exc:
                stop.trigger(str(exc))
                raise
            if live and result.error:
                stop.trigger(result.error)
            elif (live and result.injected and cmd.verb in INPUT_VERBS - {"wait"}
                  and any(e.kind != "sleep" and not (mode == "background" and e.kind == "mouse_move")
                          for e in result.events)):
                self.sent += 1
                emit("step", text=cmd.as_written[:500])
            return result

    executor = DesktopExecutor(backend, clock, stop, live=live)
    async def confirm(cmd, verdict):
        if mode == "drive" and cmd.verb in ("press", "type"):
            from target import keyboard_target
            backend.focus = keyboard_target(window)
        return await channel.ask(cmd, verdict)

    gate = DesktopGate(decider, confirm=confirm, live=live, confirmations=True, fast_path=False)
    brain = Brain(provider=provider, decider=decider, ring=ring, executor=executor, gate=gate,
                  clock=clock, killswitch=stop, printer=lambda _: None,
                  config=BrainConfig(max_turns=4, max_seconds=120, dry_run=not live,
                                     guide=mode == "guide", background=mode == "background",
                                     private_drive=mode == "drive", language="tr", platform="windows"))
    capture = Capturer(window or make_backend(), display, clock, ring, fps=2, max_edge=1280,
                       on_capture_lost=lambda: stop.trigger("Görüntü kaybedildi."))
    monitor = UserInputMonitor(stop, on_user_input=channel.takeover if live else None).start()
    executing = None
    try:
        if monitor.error:
            raise RuntimeError("Windows durdurma kancası kurulamadı.")
        executor.user_event_count = lambda: monitor.user_events
        if model != "demo" and await asyncio.to_thread(account) != "chatgpt":
            raise RuntimeError("ChatGPT oturumu doğrulanamadı. Ayarlardan kontrol edin.")
        if stop.stopped:
            raise RuntimeError(stop.reason)
        await asyncio.to_thread(capture.capture_once)
        capture.start()
        emit("ready", width=int(display.width_pt), height=int(display.height_pt))
        executing = asyncio.create_task(brain.run(task))
        while not executing.done():
            if monitor.error or not monitor._thread.is_alive():
                stop.trigger("Windows girdi izleyicisi kapandı.")
            if stop.stopped:
                executing.cancel()
                break
            await asyncio.sleep(.04)
        if stop.stopped:
            emit("end", status="stopped", text=stop.reason)
        else:
            result = executing.result()
            status, text = outcome(mode, result, executor.sent, brain.said)
            emit("end", status=status, text=text, sent=executor.sent, frames=capture.stats["kept"])
    finally:
        executor.release_all()
        capture.stop()
        monitor.stop()
        if executing:
            await asyncio.gather(executing, return_exceptions=True)
        brain.tasks.close()
        await chatgpt.close_all()


def main():
    req = json.loads(sys.stdin.buffer.raw.readline(65536))
    if req["op"] == "account":
        emit("account", status=account())
    elif req["op"] == "mic":
        from speech import listen
        listen(emit)
    elif req["op"] == "run":
        asyncio.run(run(req))
    else:
        raise ValueError("İstek tanınmadı.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit("error", text=str(exc)[:480] or type(exc).__name__)
