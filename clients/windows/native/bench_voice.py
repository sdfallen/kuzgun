"""Push-to-talk end to end without a microphone: Windows' Turkish voice is
synthesized to a file and fed to the packaged engine as microphone chunks.

    python bench_voice.py <engine folder>     e.g. ...\\build-native\\stage\\engine

Only questions and a clock request are spoken, so nothing on the PC changes.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HOST = """
import asyncio, runpy, sys
sys.path.insert(0, r"{engine}")
from freefall.audio import sources
import speech
async def chunks(self):
    pcm, rate = sources.read_wav(r"{wav}")
    pcm = sources.resample(pcm, rate, 16000) + bytes(64000)
    for i in range(0, len(pcm), 3200):
        await asyncio.sleep(.1)
        yield pcm[i:i + 3200]
speech.Microphone.chunks = chunks
sys.argv = ["bridge.py"]
runpy.run_path(r"{engine}\\bridge.py", run_name="__main__")
"""
SPEAK = """
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$s.Voice=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices|?{$_.Language -eq 'tr-TR'}|select -First 1
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
$t=$as.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($s.SynthesizeTextToStreamAsync($env:SAY)))
$in=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($t.Result)
$out=[IO.File]::Create($env:WAV);$in.CopyTo($out);$out.Close()
"""
MODEL = "claude-cli:claude-haiku-5-5"
SAID = ("saat kaç", "ekranda hangi program açık", "yeni bir sekme aç, sonra hava durumunu ara")


def speak(words, wav):
    subprocess.run(["powershell", "-NoProfile", "-Command", SPEAK], env=dict(os.environ, SAY=words, WAV=wav), check=True)


def main():
    engine = os.path.abspath(sys.argv[1])
    for n, words in enumerate(SAID):
        wav = os.path.join(tempfile.gettempdir(), f"freefall-voice-{n}.wav")
        speak(words, wav)
        length = os.path.getsize(wav) / 32000
        b = subprocess.Popen([os.path.join(engine, "python.exe"), "-I", "-B", "-u", "-c",
                              HOST.format(engine=engine, wav=wav)], cwd=engine,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)

        def send(**o):
            b.stdin.write((json.dumps(o) + "\n").encode())
            b.stdin.flush()

        def until(*events):
            for line in b.stdout:
                e = json.loads(line)
                if e["event"] in events + ("error",):
                    return e
            return dict(event="closed")
        send(op="warm", model=MODEL)
        until("warm")
        send(op="look", voice=True)
        time.sleep(4)
        t0 = time.perf_counter()
        send(op="mic")
        until("listening")
        ready = time.perf_counter() - t0
        time.sleep(length)
        t0 = time.perf_counter()
        send(op="release")
        e = until("transcript")
        text, heard = e.get("text", ""), time.perf_counter() - t0
        if n < 2 and e["event"] == "transcript":  # the last one would act: recognition only
            send(op="run", text=text, model=MODEL)
            e = until("end")
        print(f"said {words!r}\n  heard {text!r}; listening after {ready:.1f}s, text {heard:.1f}s after release, "
              f"end {time.perf_counter() - t0:.1f}s: {e.get('text', '') if n < 2 else '-'}", flush=True)
        if n == 2 and e["event"] == "transcript":  # hands-free: a tap, then two sentences, each a request of its own
            send(op="mic")
            until("listening")
            send(op="hands")
            t0, told = time.perf_counter(), []
            while len(told) < 1 and (e := until("transcript", "unheard"))["event"] == "transcript":
                told.append((round(time.perf_counter() - t0, 1), e["text"]))
            send(op="release")
            e = until("unheard")
            print(f"  hands-free: {told}, then closed: {e}", flush=True)
        b.stdin.close()
        b.wait(20)
        os.remove(wav)


if __name__ == "__main__":
    main()
