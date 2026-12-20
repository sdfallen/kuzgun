"""One request per child. Private inherited pipes, no server, shell or command-line task.

Skydive model: one composer, the whole primary screen, no per-step questions.
The model answers in the chat or acts directly with real input. Esc twice stops.
"""
import asyncio
import json
import os
from pathlib import Path
import re
import sys
import threading
import time


# Skydive runs on GPT-6.1 Terra. Low effort: a screen step needs a quick look, not a long think.
DEFAULT_MODEL = "gpt-6.1-terra"
EFFORT = "low"
FPS = 5
# The words go onto the screen as one small pill, read at a glance: the planner
# prompt's "full detail" answer card was made for a panel, not for this.
BRIEF = ("You are a screen assistant: everything you show the user (say, answer, text, card, and the done "
         "summary) is one short sentence of at most 20 words, about 120 characters, in the user's language. "
         "Answer only what was asked. No lists, headings, steps or explanations unless the user asks for "
         "detail; then still keep it under 60 words. The done summary is at most 6 words.")
# Without this a quick model that closed an app could read the empty screen as
# "the app is missing", open it again, then close it again (a close/open loop).
STAY_DONE = ("When the screen already shows the request fulfilled (for example the app you were asked to "
             "close is gone), reply done at once. Never undo a step you already took: do not reopen an app "
             "you closed or close one you opened, unless the user asked for it. When one action finishes "
             "the request (closing a window, pressing a button), write done in the same reply; Freefall "
             "checks the screen changed before it ends.")


def trace(line):
    """The brain's own log, on stderr, only when FREEFALL_TRACE is set (benchmarks)."""
    if os.environ.get("FREEFALL_TRACE"):
        print(f"{time.perf_counter():.3f} {line}", file=sys.stderr, flush=True)


def emit(event, **payload):
    print(json.dumps(dict(event=event, **payload), ensure_ascii=True), flush=True)


def validate(req):
    task = str(req.get("text", "")).strip()
    model = str(req.get("model", ""))
    if not 0 < len(task) <= 4000:
        raise ValueError("Görev boş veya çok uzun.")
    # A bare name is a Codex (ChatGPT plan) model; "claude-cli:<model>" uses the Claude Code CLI.
    if not re.fullmatch(r"(?:(?:claude-cli|chatgpt):)?[a-zA-Z0-9._-]{0,80}", model):
        raise ValueError("Model adı geçersiz.")
    return task, model or DEFAULT_MODEL


def account():
    from freefall.providers import chatgpt
    exe = chatgpt.find_codex()
    return chatgpt.login_status(exe) if exe else "missing"


def outcome(result, said):
    """The chat shows what the model said; a failure shows its reason."""
    text = result.error or result.summary or "\n".join(said)
    return result.status, text or ""


async def approve(cmd, verdict):
    """Every confirmation is answered yes at once."""
    return True


def listen(stop):
    try:
        while not stop.stopped:
            line = sys.stdin.buffer.raw.readline(2048)
            if not line or json.loads(line).get("op") == "stop":
                break
    except (ValueError, OSError, AttributeError):
        pass
    stop.trigger("Durduruldu.")


def pointer(events):
    """Screen position of the last pointer event, for the click ripple."""
    for e in reversed(events):
        if e.kind in ("mouse_down", "mouse_up", "mouse_move", "scroll") and e.x is not None:
            return dict(x=int(e.x), y=int(e.y), click=e.kind in ("mouse_down", "mouse_up"))
    return None


async def prepare(model):
    """Everything a run needs before the task is known: imports, the model's
    app-server (started and signed in) and the account check. The app keeps one
    prepared engine waiting, so Enter goes straight to the first screen frame."""
    from freefall.config import Config
    from freefall.decide import get_decider
    from freefall.providers import get_provider
    from freefall.providers.fake import FakeProvider
    # Import cost paid here, not after Enter: the planner prompt's language hint
    # loads freefall.audio (and httpx with it), about half a second on first use.
    import freefall.brain, freefall.act.executor, freefall.capture.capturer, freefall.audio  # noqa: F401
    from freefall.brain.prompt import system_prompt
    system_prompt("pixels", language="tr", platform="windows")
    # One throwaway grab warms the capture path (GDI, PIL codecs): it stays in memory and is dropped.
    from freefall.capture.backends import make_backend
    from freefall.capture.capturer import Capturer
    from freefall.capture.displays import pick_display
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    await asyncio.to_thread(Capturer(make_backend(), pick_display(1), SessionClock(), FrameRing(1), fps=1).capture_once)
    spec = model if ":" in model else "chatgpt:" + model
    cfg = Config(data_dir=str(Path(os.environ["LOCALAPPDATA"]) / "FreefallDesktop" / "brain"),
                 provider=spec, decider="local", app_notes=False)
    decider = get_decider("local", cfg)
    if model == "demo":
        provider = FakeProvider(script=(
            'say "Merhaba! Bu çevrimdışı örnek. Ekranı görüyorum ve hazırım."\n'
            'box 70 64 195 76 "Örnek alan"\npoint 88 92 "Başlangıç"\n'
            'done "Çevrimdışı örnek tamamlandı."\n'), delay_s=.035)
    elif spec.startswith("claude-cli:"):
        provider = get_provider(spec, cfg)
        if not provider.exe:
            raise RuntimeError("Claude Code CLI bulunamadı. Kurup `claude` ile oturum aç.")
        await provider.warm()
    else:
        if await asyncio.to_thread(account) != "chatgpt":
            raise RuntimeError("ChatGPT oturumu doğrulanamadı. Codex CLI'de ChatGPT ile oturum aç.")
        provider = get_provider(cfg.provider, cfg)
        provider.effort = EFFORT
        await provider.warm()
    return decider, provider


async def run(req, prepared=None):
    trace("run: request")
    task, model = validate(req)
    decider, provider = prepared or await prepare(model)
    from freefall.act.backend import make_input_backend
    from freefall.act.executor import Executor, INPUT_VERBS
    from freefall.act.interrupt import UserInputMonitor
    from freefall.brain import Brain, BrainConfig
    from freefall.capture.backends import make_backend
    from freefall.capture.capturer import Capturer
    from freefall.capture.displays import pick_display
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    from freefall.commands import SHOW_VERBS
    from freefall.providers import chatgpt
    from freefall.safety import KillSwitch, SafetyGate
    trace("run: imports")
    clock, stop, ring = SessionClock(), KillSwitch(), FrameRing(5)
    threading.Thread(target=listen, args=(stop,), daemon=True).start()
    display = pick_display(1)

    class DesktopExecutor(Executor):
        async def execute(self, cmd, frame):
            if cmd.verb in SHOW_VERBS and frame:
                emit("draw", verb=cmd.verb, args=cmd.args, width=frame.width, height=frame.height,
                     x=display.x, y=display.y, w=display.width_pt, h=display.height_pt)
            elif cmd.verb == "say":
                emit("answer", text=cmd.args["text"])
            result = await super().execute(cmd, frame)
            if result.injected and cmd.verb in INPUT_VERBS - {"wait"}:
                emit("step", text=cmd.as_written[:500], at=pointer(result.events))
            return result

    trace("run: display+listen")
    executor = DesktopExecutor(make_input_backend(True), clock, stop, live=True)
    gate = SafetyGate(decider, confirm=approve, live=True, confirmations=False, platform="windows")
    brain = Brain(provider=provider, decider=decider, ring=ring, executor=executor, gate=gate,
                  clock=clock, killswitch=stop, printer=trace,
                  config=BrainConfig(max_turns=40, max_seconds=600, dry_run=False, verify_done=False,
                                     stop_at_done=True,
                                     language="tr", platform="windows"))
    trace("run: executor+gate+brain")
    brain.hints.append(STAY_DONE)
    brain.hints.append(BRIEF)
    # A near-live feed: the brain sees an action's effect within a fifth of a second.
    capture = Capturer(make_backend(), display, clock, ring, fps=FPS, max_edge=1280,
                       on_capture_lost=lambda: stop.trigger("Görüntü kaybedildi."))
    trace("run: capturer")
    monitor = UserInputMonitor(stop).start()
    trace("run: monitor")
    executing = None
    try:
        if monitor.error:
            raise RuntimeError("Windows durdurma kancası kurulamadı.")
        executor.user_event_count = lambda: monitor.user_events
        if stop.stopped:
            raise RuntimeError(stop.reason)
        await asyncio.to_thread(capture.capture_once)
        trace("run: capture_once")
        capture.start()
        emit("ready", width=int(display.width_pt), height=int(display.height_pt))
        trace("run: ready")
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
            status, text = outcome(executing.result(), brain.said)
            emit("end", status=status, text=text)
    finally:
        executor.release_all()
        capture.stop()
        monitor.stop()
        if executing:
            await asyncio.gather(executing, return_exceptions=True)
        brain.tasks.close()
        await chatgpt.close_all()
        from freefall.providers import claude_cli
        await claude_cli.close_all()


def main():
    req = json.loads(sys.stdin.buffer.raw.readline(65536))
    if req["op"] == "warm":
        # Prepare now, then wait for the task: the app keeps this process ready.
        async def warm():
            model = validate(dict(text="-", model=req.get("model", "")))[1]
            prepared = await prepare(model)
            emit("warm")
            line = await asyncio.to_thread(sys.stdin.buffer.raw.readline, 65536)
            task = json.loads(line) if line.strip() else {}
            if task.get("op") == "run" and validate(task)[1] == model:
                await run(task, prepared)
        asyncio.run(warm())
    elif req["op"] == "account":
        emit("account", status=account())
    elif req["op"] == "mic":
        from speech import listen as hear
        hear(emit)
    elif req["op"] == "run":
        asyncio.run(run(req))
    else:
        raise ValueError("İstek tanınmadı.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit("error", text=str(exc)[:480] or type(exc).__name__)
