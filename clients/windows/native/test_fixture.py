"""Interactive Windows regression. Exclusively a blank test window. No network or stored frames."""
import asyncio
import os
import time
import sys
import subprocess

def test_outcome():
    from types import SimpleNamespace
    from bridge import outcome
    claim = "YouTube'u Chrome'da açtım."
    for status in ("done", "unverified", "asked", "max_turns"):
        result = SimpleNamespace(status=status, error=None, summary=claim)
        for mode in ("drive", "background"):
            label, message = outcome(mode, result, 0, [claim])
            assert label == "no_input" and claim not in message
            label, message = outcome(mode, result, 2, [claim])
            assert "2 girdi" in message and claim not in message and label != "done"
        label, message = outcome("dry", result, 0, [claim])
        assert label == "preview" and claim not in message
    result.status = "error"
    result.error = "capture failure"
    assert outcome("drive", result, 0, []) == ("error", result.error)


def test_policy():
    from bridge import validate
    for mode in ("drive","background"):
        r=dict(mode=mode,text="test",model="",hwnd=101,pid=20,live="live",share=True)
        assert validate(r)[1] == mode
        for key,value in dict(share=False,model="demo",live="yes",hwnd=0,pid=0).items():
            try:
                validate({**r,key:value})
            except (ValueError,PermissionError):
                continue
            raise AssertionError(key)

def test_channel():
    from bridge import Channel
    from freefall.safety import KillSwitch
    from types import SimpleNamespace
    async def test():
        k=KillSwitch()
        ch=Channel(k,os.getpid())
        job=asyncio.create_task(ch.ask(SimpleNamespace(as_written="type test"),SimpleNamespace(reason="test")))
        await asyncio.sleep(.05)
        assert ch.question and not job.done()
        ch.reply=False
        assert not await job and k.stopped
    asyncio.run(test())

if __name__=="__main__" and sys.argv[1:]==["--local-input"]:
    import win32gui as g
    from target import Window, Drive, Background, pid
    from freefall.act.interrupt import UserInputMonitor
    from freefall.act.events import OSEvent
    from freefall.safety import KillSwitch
    from freefall.capture.capturer import Capturer
    from freefall.clock import SessionClock
    from bridge import Channel
    import ctypes
    import win32api
    import win32process
    test_policy()
    test_channel()
    # A separate process owns the EDIT control. The test sends only to that process.
    ps = subprocess.Popen([sys.executable,__file__,"--edit"],stdout=subprocess.PIPE)
    owner = int(ps.stdout.readline())
    stop=KillSwitch()
    ch=Channel(stop,os.getpid())
    mon=UserInputMonitor(stop,on_user_input=ch.takeover).start()
    try:
        assert not mon.error
        for _ in range(75):
            h=g.FindWindow(None,"Freefall Local EDIT "+str(owner))
            if h and pid(h)==owner and g.GetForegroundWindow()==h:
                break
            time.sleep(.1)
        assert h and pid(h)==owner
        field=g.FindWindowEx(h,0,"Edit",None)
        win=Window(h,owner)
        win.check(True)
        shot=Capturer(win,win.geometry,SessionClock()).capture_once()
        assert shot.width>320 and len(shot.jpeg)>1500
        print("capture",shot.width,shot.height,len(shot.jpeg))
        x,y=g.ClientToScreen(field,(25,20))
        def content():
            buf=ctypes.create_unicode_buffer(120)
            ctypes.windll.user32.SendMessageW(field,13,120,buf)
            return buf.value
        def enter(backend, text):
            for kind in ("mouse_move","mouse_down","mouse_up"):
                backend.post(OSEvent(kind,x,y))
                time.sleep(.06)
            backend.post(OSEvent("unicode",text=text))
            time.sleep(.16)
            print(type(backend).__name__,repr(content()),"events",mon.user_events)
            assert text in content()
        drive=Drive(win,stop)
        from target import keyboard_target
        drive.focus=keyboard_target(win)
        enter(drive,"DRIVE_OK")
        assert mon.user_events==0 and not stop.stopped
        # Verify own Ctrl does not trip the physical modifier guard. Only
        # Ctrl+A in the fixture, never a shell shortcut or a clipboard write.
        try:
            drive.post(OSEvent("key_down",key="control"))
            drive.post(OSEvent("key_down",key="a"))
        finally:
            drive.post(OSEvent("key_up",key="a"))
            drive.post(OSEvent("key_up",key="control"))
        assert not drive.modifiers
        here=g.GetCursorPos()
        enter(Background(win,stop),"BG_OK")
        assert g.GetCursorPos()==here
        assert keyboard_target(win)==field
        try:
            drive.post(OSEvent("mouse_move",2,2))
            raise AssertionError("outside target")
        except RuntimeError:
            pass
        win.check(True)
        win32api.keybd_event(0x1b,0,0,0)
        win32api.keybd_event(0x1b,0,2,0)
        time.sleep(.12)
        assert stop.stopped
        before=content()
        try:
            drive.post(OSEvent("unicode",text="REFUSED"))
            raise AssertionError("ignored takeover")
        except RuntimeError:
            pass
        assert content()==before
        print("own modifier released, takeover and outside target rejected")
        mon.stop()
        second=KillSwitch()
        mon=UserInputMonitor(second).start()
        for _ in range(2):
            win.check(True)
            win32api.keybd_event(0x1b,0,0,0)
            win32api.keybd_event(0x1b,0,2,0)
            time.sleep(.08)
        assert second.stopped,second.reason
        print("Esc x2",second.reason)
    finally:
        mon.stop()
        if ps.poll() is None:
            h=g.FindWindow(None,"Freefall Local EDIT "+str(owner))
            if h and pid(h)==owner:
                g.PostMessage(h,16,0,0)
            ps.wait(timeout=4)

if __name__=="__main__" and sys.argv[1:]==["--edit"]:
    import win32gui as g
    # The app runtime ships only the Win32 bindings it uses.
    class wc:
        COLOR_BTNFACE, WM_SETFOCUS = 15, 7
        WS_OVERLAPPEDWINDOW, WS_VISIBLE = 0x00CF0000, 0x10000000
        WS_CHILD, WS_BORDER, ES_AUTOHSCROLL = 0x40000000, 0x00800000, 0x80
    from freefall._win32 import ensure_dpi_aware
    ensure_dpi_aware()
    print(os.getpid(),flush=True)
    def proc(hwnd,msg,wp,lp):
        if msg==wc.WM_SETFOCUS and "e" in globals():
            g.SetFocus(e)
            return 0
        return g.DefWindowProc(hwnd,msg,wp,lp)
    cls=g.WNDCLASS()
    cls.hbrBackground=wc.COLOR_BTNFACE+1
    cls.lpszClassName="Freefall.Edit.Fixture"
    cls.lpfnWndProc=proc
    g.RegisterClass(cls)
    h=g.CreateWindow(cls.lpszClassName,"Freefall Local EDIT "+str(os.getpid()),wc.WS_OVERLAPPEDWINDOW|wc.WS_VISIBLE,
                     130,150,530,210,0,0,0,None)
    e=g.CreateWindow("EDIT","",wc.WS_CHILD|wc.WS_VISIBLE|wc.WS_BORDER|wc.ES_AUTOHSCROLL,
                     24,54,440,50,h,0,0,None)
    g.ShowWindow(h,5)
    if g.GetForegroundWindow()!=h:
        try:
            g.SetForegroundWindow(h)
        except g.error:
            pass  # caller must verify foreground, never force focus
    g.SetFocus(e)
    until=time.monotonic()+110
    while time.monotonic()<until and g.IsWindow(h):
        g.PumpWaitingMessages()
        time.sleep(.005)
