"""How the user talks, so that Kuzgun talks the same way: polite, plain, warm, like on the street, or with a swear word.
Judged from the words of the request and the talk before it, kept for the next day, and told to the model as a hint.
Only what is said to the user is meant, never what is written for somebody else."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

FILE = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "FreefallDesktop" / "tone.json"
POLITE, PLAIN, WARM, STREET, ROUGH = range(5)

# Judged with the accents on, in small letters and without re.I, for which ı and i are one: "canım sıktı" is no swear word.
SWEARS = re.compile(r"\b(amk|aq|amq|mk|amına\w*|siktir\w*|sikey\w*|sikti\w*|sikik|orospu\w*|piç\w*|yarra\w+|göt(?:ü|ün|üm|üne|ünü|ünde|ümde|lük|lek|veren)?|"
                    r"bok|boktan|boku\w*|şerefsiz|lanet olası|wtf|fuck\w*|shit\w*|bullshit)\b")
STREETS = re.compile(r"\b(lan|ulan|aga|agam|knk|kanki|kanka|kankam|moruk|gardaş\w*|olm|birader|naber|n[ae]b[ıie]yo\w*|napıyo|napcaz|"
                     r"eyv|eyvallah|harbi\w*|bruh|\w+(?:ıyon|uyon|üyon|(?<!s)iyon))\b|"
                     r"^(?:(?:hacı|kral|reis),|(?:bro|dude)\b)|\b(?:hacı|kral|reis|bro|dude)\W*$")
WARMS = re.compile(r"\b(abi|abicim|abla|hocam|canım|dostum|kardeşim|hadi|valla\w*|dimi|bide|bişe\w*|bişi\w*|birşey\w*|"
                   r"saol|tmm|tşk|slm|nbr|yaa+|ya(?! da\b)|napal\w*|noldu|nolur|"
                   r"\w+[ıiuü]c[ae][mz]|(?:yap|et|gel|git|al|ver|bak|at)c[ae][mz]|\w+[ıiuü]yo|\w+[ıiuü]yom|gonna|wanna|hey)\b")
POLITES = re.compile(r"\b(rica ede\w+|\w+[aeıiuü]r ?m[ıiuü]s[ıiuü]n[ıiuü]z|\w+[ae]bilir ?m[iı]s[iı]n[iı]z|teşekkür eder\w+|sayın|zahmet olmazsa|"
                     r"müsaitseniz|\w{2,}[ae]rs[ae]n[iı]z|(?:would|could) you (?:please|kindly)|kindly)\b")
# What Kuzgun is called, and calls back: at the start or the end, not in "Kral Şakir izle" or "oğlum için".
_NAMES = r"(aga|kanka|kanki|knk|moruk|reis|kral|birader|hocam|abi|dostum|bro|dude)"
CALLS = re.compile(rf"^\W*(?:(?:ya|lan|bak|hadi|selam|naber|eyvallah) )?{_NAMES}m?\b(?! (?:tv|şakir))|\b{_NAMES}m?\W*$")

SAME = ("Only inside the quotes of say, answer, explain and done, as short and exact as ever; the reply is still command lines alone, and what you do "
        "stays the same. Messages, mails, documents, sites, songs, "
        "searches and file names keep the tone they need, whoever asks for them. How the user talks is noticed anew each time: no remember line about it. A standing wish of the user about how to talk comes first.")
HINTS = {
    POLITE: 'The user speaks politely: answer the same way, in the polite plural, friendly and without stiff office words. ' + SAME,
    WARM: 'The user talks warmly and loosely. Answer like a good friend, in spoken forms and familiar (never "siz"), not like an office: '
          'done "Hallettim, masaüstünde." and not "İşlem tamamlandı." ' + SAME,
    STREET: 'The user talks like on the street. Talk back exactly so, as their mate: spoken forms (napıyon, hallettim, yapıcam, bi, duruyo){call}. '
            'Never "siz", never office words. The sound of it, not words to copy: "Hallettim aga." "Buldum, masaüstünde duruyo." '
            '"Olmadı ya, internet gitmiş." "Valla en ucuzu şu." Say what really was done. Do not overdo it: one such word in a sentence is enough. ' + SAME,
    ROUGH: 'The user talks like on the street and swears. Talk back the same way, as their mate: spoken forms (napıyon, hallettim, bi, duruyo){call}, '
           'and a swear word now and then when it fits, about the thing, the computer or the situation, never at the user, their family or a group '
           'of people. The sound of it, not words to copy: "Hallettim lan." "Bu ne amk, site komple çökmüş." Never "siz", never office '
           'words, no remark about their language. ' + SAME,
}


def small(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def mark(text: str) -> int | None:
    """The way of talking of one text, None when it shows none."""
    text = small(text)
    if SWEARS.search(text):
        return ROUGH
    if STREETS.search(text):
        return STREET
    if POLITES.search(text):
        return POLITE
    return WARM if WARMS.search(text) else None


def _kept() -> dict:
    try:
        kept = json.loads(FILE.read_text(encoding="utf-8"))
        return kept if isinstance(kept, dict) else {}
    except (OSError, ValueError):
        return {}


def of(text: str, before: list[str] = ()) -> tuple[int, str]:
    """(way of talking, what to call the user) for this request; `before` are the user's own lines before it."""
    # What is quoted is somebody else's: anneme "..." yaz
    own = [re.sub(r"[\"“”«][^\"“”»]*[\"“”»]", " ", line) for line in (*before, text)]
    now, kept = mark(own[-1]), _kept()
    way = now
    if way is None:
        way = next((m for m in map(mark, reversed(own[:-1])) if m is not None), None)
    if way is None:
        way = kept.get("way", PLAIN)
        way = min(way, STREET) if way in HINTS else PLAIN  # yesterday's anger is over
    call = next((m[1] or m[2] for line in reversed(own) if (m := CALLS.search(small(line)))), None) or str(kept.get("call") or "")
    if (now is not None or call) and (way, call) != (kept.get("way"), kept.get("call")):
        try:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            FILE.write_text(json.dumps(dict(way=way, call=call), ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return way, call


def hint(way: int, call: str) -> str | None:
    if way not in HINTS:
        return None
    return HINTS[way].replace("{call}", f', "{call}" for the user now and then' if call else "")


# Only what is plainly about the way of talking: a street in an address or a friendly restaurant is a fact like any other.
_OF_TALK = re.compile(r"\b(hitap\w*|sokak (agzi\w*|dili\w*)|(agziyla|agizla) konus\w*|argo\w*|slang|(samimi|informal|casual|friendly) (bir )?(sekilde |dille? )?(konus\w*|tone|language|speech))\b")
_WISHED = re.compile(r"\b(bundan sonra|bundan boyle|artik|her zaman|hep|unutma|hatirla|aklinda|konus\w*|hitap|seslen\w*|de|deme|diyebilirsin|argo\w*|samimi\w*|resmi|"
                     r"adim|ismim|lakabim|beni|from now on|always|remember|call me|my name|talk|speak)\b")


def unasked(kept: str, said: str) -> bool:
    """Is this (folded) a note on how the user talks, which their request (folded) did not ask for? It would outlast the mood of the day."""
    return bool(_OF_TALK.search(kept)) and not _WISHED.search(said)


# The sentences of the things done without a model, as a friend says them.
SPOKEN = (("Ses kapatıldı", "Sesi kapattım"), ("Sekme kapatıldı", "Sekmeyi kapattım"), ("Sekme geri açıldı", "Sekmeyi geri açtım"),
          ("mod açıldı", "modu açtım"), ("Gece ışığı ", "Gece ışığını "), ("Ekran kilitlendi", "Ekranı kilitledim"),
          ("Zamanlanmış kapanma iptal edildi", "Kapanmayı iptal ettim"), ("Bluetooth ", "Bluetooth'u "), ("kapatıldı", "kapattım"),
          ("açıldı", "açtım"), ("Kapatıldı", "Kapattım"), ("Açıldı", "Açtım"), ("Büyütüldü", "Büyüttüm"), ("Küçültüldü", "Küçülttüm"),
          ("Durduruldu", "Durdurdum"), ("Yenilendi", "Yeniledim"), ("kaydedildi", "kaydettim"), ("Geri dönüldü", "Geri döndüm"),
          ("İleri gidildi", "İleri gittim"))
_said = 0


def dress(text: str, way: int, call: str) -> str:
    """A fixed sentence in the user's own way of talking."""
    global _said
    if way < WARM:
        return text
    for formal, spoken in SPOKEN:
        text = text.replace(formal, spoken)
    _said += 1
    if way >= STREET and call and _said % 2 and text.endswith(".") and len(text) < 60:  # not in every sentence
        text = f"{text[:-1]} {call}."
    return text


def lines(context: str) -> list[str]:
    """The user's own lines in the talk before a request (Desktop.cs, Context)."""
    return [line.partition(": ")[2] for line in context.split("\n") if line.startswith("Kullanıcı: ")]
