"""Freefall Windows preview: a local UI for the existing, guarded Python CLI.

The preview never injects input, manages secrets, or talks to a model by
itself. All execution stays in the upstream CLI; live control requires explicit user approval in both the preview and the original CLI.
The local Windows fixture has passed; real control remains experimental.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
CONFIG = Path(__file__).with_name("preview-config.toml")
PROVIDERS = {"Offline demo": "fake:demo", "ChatGPT / Codex": "chatgpt:"}
TITLE = "Freefall | Windows Preview"


def cli_args(task: str, provider: str, live: bool = False) -> list[str]:
    if provider not in PROVIDERS:
        raise ValueError("Unknown provider.")
    if live and provider != "ChatGPT / Codex":
        raise ValueError("Gerçek kontrol için ChatGPT / Codex seçilmeli.")
    task = task.strip()
    if not task or len(task) > 4000:
        raise ValueError("Enter a task between 1 and 4000 characters.")
    return [
        "run", "--config", str(CONFIG),
        "--provider", PROVIDERS[provider], "--decider", "local",
        "--live" if live else "--dry-run", "--text=" + task, "--max-turns", "4",
        "--runs-dir", str(ROOT / "runs" / "windows-preview"),
    ]


def child_env() -> dict[str, str]:
    """Force the explicit preview config without altering the user's setup."""
    result = {k: v for k, v in os.environ.items()
              if not k.upper().startswith("FREEFALL_") or k.upper() == "FREEFALL_CODEX_BIN"}
    # No independent cloud API charges in the preview. Codex uses its own login.
    for key in (
        "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY", "GEMINI_API_KEY",
        "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "AI_GATEWAY_API_KEY",
        "TYPESAFE_API_KEY", "DASHSCOPE_API_KEY", "DEEPGRAM_API_KEY",
    ):
        result.pop(key, None)
    result["PYTHONUTF8"] = "1"
    return result


def worker(args: list[str]) -> int:
    from freefall.cli import main

    if args and args[0] == "run":
        if "--live" in args:
            print("FREEFALL WINDOWS - EXPERIMENTAL LIVE MODE")
            print("The original CLI will ask you to type live before it starts. Esc twice stops it.")
            print("Close private windows. Only continue if you expect real keyboard/mouse actions.")
        else:
            print("FREEFALL WINDOWS PREVIEW - DRY RUN")
            print("The screen will be read; no clicks or typing will be injected.")
            print("Close private windows before continuing.")
            try:
                input("Press Enter, then switch to the screen you want inspected (5 seconds): ")
            except (EOFError, KeyboardInterrupt):
                return 2
            time.sleep(5)
    try:
        rc = int(main(args) or 0)
    except Exception as exc:
        print(f"Run failed: {exc}", file=sys.stderr)
        rc = 1
    print(f"\nFreefall exit code: {rc}")
    try:
        input("Press Enter to close this console.")
    except (EOFError, KeyboardInterrupt):
        pass
    return rc


def launch(smoke: bool = False) -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    if smoke:
        root.withdraw()
    root.title(TITLE)
    root.geometry("760x660")
    root.minsize(690, 600)
    root.configure(bg="#111923")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground="#263445", background="#263445",
                    foreground="#eef4fb", selectbackground="#34475d",
                    selectforeground="#ffffff", padding=7, arrowcolor="#eef4fb")
    style.configure("Accent.TButton", background="#a7e3cc", foreground="#102620",
                    relief="flat", padding=(18, 12), font=("Segoe UI Semibold", 11))
    style.map("Accent.TButton", background=[("active", "#c1f4e0"), ("disabled", "#52646b")])
    style.configure("Secondary.TButton", background="#263445", foreground="#eef4fb",
                    relief="flat", padding=(14, 11), font=("Segoe UI", 10))
    style.map("Secondary.TButton", background=[("active", "#34475d"), ("disabled", "#263445")])
    body = tk.Frame(root, bg="#111923", padx=30, pady=24)
    body.pack(fill="both", expand=True)

    def label(text: str, size=11, fg="#dbe6ee", weight="normal", **kw):
        return tk.Label(body, text=text, bg="#111923", fg=fg,
                        font=("Segoe UI", size, weight), anchor="w", justify="left", **kw)

    label("FREEFALL", 25, "#f0f8fb", "bold").pack(fill="x")
    label("Windows önizleme", 12, "#a7e3cc").pack(fill="x", pady=(0, 22))
    label("Model").pack(fill="x", pady=(0, 6))
    provider = tk.StringVar(value="Offline demo")
    selector = ttk.Combobox(body, textvariable=provider, values=list(PROVIDERS),
                            state="readonly", font=("Segoe UI", 11))
    selector.pack(fill="x")
    label("ChatGPT / Codex seçeneği mevcut Codex girişini kullanır.", 10, "#a6b8c6",
          wraplength=620).pack(fill="x", pady=(6, 18))
    label("Çalışma modu").pack(fill="x", pady=(0, 6))
    mode = tk.StringVar(value="Önizleme (girdi yok)")
    mode_selector = ttk.Combobox(body, textvariable=mode,
        values=["Önizleme (girdi yok)", "Gerçek kontrol (deneysel)"], state="readonly", font=("Segoe UI", 11))
    mode_selector.pack(fill="x", pady=(0, 15))
    label("Görev").pack(fill="x", pady=(0, 6))
    task = tk.Text(body, height=5, wrap="word", font=("Segoe UI", 12), bd=0,
                   highlightthickness=1, highlightcolor="#a7e3cc",
                   highlightbackground="#34475d", bg="#1b2938", fg="#ecf5fb",
                   insertbackground="#ffffff", padx=12, pady=12)
    task.pack(fill="both", expand=True)
    task.insert("1.0", "Ekranda gördüğün uygulamayı açıkla; hiçbir işlem yapma.")
    label("Önizleme girdi göndermez. Gerçek kontrol açık onay ister. Esc iki kez = durdur.",
          10, "#a6b8c6", wraplength=620).pack(fill="x", pady=(12, 16))

    buttons = tk.Frame(body, bg="#111923")
    buttons.pack(fill="x")
    status = tk.StringVar(value="Hazır")
    process: subprocess.Popen | None = None

    def refresh():
        nonlocal process
        if process is not None and process.poll() is not None:
            status.set(f"Terminal kapandı • çıkış kodu: {process.returncode}")
            process = None
            start.configure(state="normal")
            diagnose.configure(state="normal")
        root.after(500, refresh)

    def spawn(args: list[str]):
        nonlocal process
        if process is not None and process.poll() is None:
            messagebox.showinfo(TITLE, "Açık olan Freefall terminalini önce kapat.")
            return
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":
            exe = exe.with_name("python.exe")
        try:
            process = subprocess.Popen(
                [str(exe), str(Path(__file__).resolve()), "--worker", *args],
                cwd=ROOT, env=child_env(), creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        except OSError as exc:
            messagebox.showerror(TITLE, str(exc))
            return
        start.configure(state="disabled")
        diagnose.configure(state="disabled")
        status.set("Freefall terminali açık • sonuç ve onaylar orada")
        root.iconify()

    def submit():
        try:
            live = mode.get() == "Gerçek kontrol (deneysel)"
            args = cli_args(task.get("1.0", "end"), provider.get(), live)
        except ValueError as exc:
            messagebox.showwarning(TITLE, str(exc))
            return
        recipient = ("Ekran görüntüsü ve görev metni OpenAI/Codex'e gönderilir; "
                     "ChatGPT kullanım kotanı kullanabilir."
                     if provider.get() == "ChatGPT / Codex"
                     else "Ekran yerelde yakalanır; demo modeli ağ kullanmaz.")
        effect = ("GERÇEK KONTROL: Fare ve klavye girdisi üretir. Sadece izin verdiğin görev için kullan. "
                  "Terminalde ayrıca live yazman gerekir. Durdurmak için Esc iki kez."
                  if live else "Bu görev gerçek fare veya klavye girdisi üretmez.")
        if messagebox.askokcancel(TITLE, recipient + "\n\nHassas pencereleri kapat. " + effect + "\nDevam edilsin mi?"):
            spawn(args)

    start = ttk.Button(buttons, text="Görevi başlat", style="Accent.TButton", command=submit)
    start.pack(side="left")
    diagnose = ttk.Button(buttons, text="Sistem kontrolü", style="Secondary.TButton",
                          command=lambda: spawn(["doctor", "--config", str(CONFIG)]))
    diagnose.pack(side="right")
    tk.Label(body, textvariable=status, bg="#111923", fg="#a7e3cc",
             font=("Segoe UI", 10), anchor="w").pack(fill="x", pady=(15, 0))
    root.after(500, refresh)
    if smoke:
        root.update_idletasks()
        print("Windows Tk layout: PASS")
        root.destroy()
    else:
        root.mainloop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        raise SystemExit(worker(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        for provider in PROVIDERS:
            a = cli_args("--live", provider)
            assert "--dry-run" in a and "--live" not in a and "--text=--live" in a
            assert "--no-tap" not in a and "--no-confirm" not in a
        live_args = cli_args("test", "ChatGPT / Codex", True)
        assert "--live" in live_args and "--dry-run" not in live_args
        assert not {"--yes-live", "--no-confirm", "--no-tap"}.intersection(live_args)
        try:
            cli_args("test", "Offline demo", True)
        except ValueError:
            pass
        else:
            raise AssertionError("Offline demo mode must not inject real input")
        print("Preview and experimental live arguments: PASS")
    elif len(sys.argv) > 1 and sys.argv[1] == "--ui-smoke":
        launch(smoke=True)
    else:
        launch()
