"""The stronger model, for what the daily one does clearly worse: solving and teaching a question on the screen
(bridge.py), drawing a picture (art.py), writing a page or a game (maker.py). The daily one stays at the head of everything else.

Its process starts while the user is still typing such a request, stays for what is said about it next, and goes.
"""
from __future__ import annotations

import asyncio
import re
import time

MODEL = "claude-cli:claude-sonnet-5-6"
KEPT_S = 300  # what follows about the same thing mostly comes within this time
OUT_S = 1800  # not asked again for so long after it failed (its limit is used up, the plan does not have it)
# A question to be solved or a matter to be understood. Not: what a page, a file or a message says, which is only read.
TEACHES = re.compile(r"^(?!.*\b(sorun(?!un\b)|hata|ariza|yazici|internet|wifi|baglanti|sudoku|bulmaca|captcha|zip|rar|arsiv|sifre|sikistir))"
                     r".*\bcoz(?!unurlu)|\b(anlamadim|anlamiyorum|anlayamad\w*|ispat\w*|kanitla\w*|denklem\w*|integral\w*|turev\w*|trigonometri\w*|"
                     r"geometri\w*|solve|prove)\b|"
                     r"^(?!.*\b(fikra|saka|espri|hikaye|masal|siir|anini|ruya|joke|story|poem|sayfa|site|haber|makale|yazi|video|klasor|dosya|belge|mail|mesaj|sohbet|program|uygulama|ayar|excel|word|powerpoint|chrome|windows|paint|page|article|file|folder)\w*)"
                     r".*\b(anlat|acikla|ogret|konu anlatimi|explain|teach)", re.S)
# Words somebody will read or laugh about: the daily one's are flat.
WRITES = re.compile(r"\b(fikra|espri|siir|hikaye|masal|sarki soz|sozleri|mektup|joke|poem|story|lyrics|rap(?=\b|i\b))\w*\b.*\b(yaz|anlat|uydur|hazirla|yap|soyle|patlat|bul|write|tell|make|create)|"
                    r"\b(write|tell|make up)\b.*\b(joke|poem|story|lyrics|letter)\b", re.S)
# A whole document: a writer of its own makes the file (papers.py), the planner only asks for it.
OF_PAPERS = re.compile(r"\b(sunum|sunu(?=\b|yu|ya|m|n)|slayt|belge(?!sel)|odev|kompozisyon|makale|dilekce|cv|ozgecmis|rapor|sozlesme|tez(?=\b|i|e)|tablo|powerpoint|word|excel|mektup"
                       r"|presentation|slides?|document|essay|homework|report|resume|spreadsheet)")
PAPERS = re.compile(r"\b(sunum|sunu(?=\b|yu|m)|slayt|powerpoint|pptx?|odev|kompozisyon|makale|deneme yazi|dilekce|cv|ozgecmis|motivasyon mektubu|niyet mektubu|on yazi|"
                    r"konusma metni|rapor|tutanak|sozlesme|tez(?=\b|i|im)|word|docx?|excel|xlsx?|cizelge|"
                    r"(butce|gider|gelir|harcama|stok|maas|borc|ders|calisma|takip|fatura|not|puan|vardiya|yoklama)\w* (tablo|program|cizelge|liste))\w*\b"
                    r".*\b(yaz|hazirla|yap|olustur|cikar|duzenle|donustur|cevir|tasarla)|"
                    r"\b(make|write|create|prepare|build)\b.*\b(presentation|slides|deck|essay|homework|report|resume|cv|cover letter|petition|contract|spreadsheet|budget)\b", re.S)
DRAWS = re.compile(r"^(?!.*\b(alt|ust)in[ia] ciz).*\b(ciz(?!erek|elge|gi)\w*|(resmini|resim) yap\w*|draw)\b", re.S)
# Nothing to illustrate: a line or a shape, which a stroke of the pen draws at once.
SHAPE = re.compile(r"\b(cizgi\w*|daire\w*|cember\w*|yuvarlak\w*|kare(?!ka)\w{0,3}|dikdortgen\w*|ucgen\w*|nokta\w*|ok(?:u|un)?|line|circle|square|rectangle|triangle|dot|arrow)\b")
GOES_ON = re.compile(r"^\W*(peki|neden|niye|nasil|nereden|ama|yani|hayir|anla|tekrar|bir daha|yine|baska|diger|sonraki|simdi|o zaman|bi de|bide|ya |emin|"
                     r"bu (adim|kisim|son)|son adim|why|how|what about|again|next)")

_model = _leaving = None
_until = _out = 0.0


def name(like) -> str:
    """The strong model beside this one; the same one when there is none or it has just failed."""
    return MODEL if like.name.startswith("claude-cli:") and time.monotonic() >= _out else like.name


def wanted(said: str) -> bool:
    """`said`: the request, folded. Also what goes on about what was just taught."""
    return bool(TEACHES.search(said) or WRITES.search(said) or time.monotonic() < _until and GOES_ON.search(said))


async def planner(like, prompt: str):
    """The strong model as the planner of one task, or `like` itself."""
    global _model
    if name(like) == like.name:
        return like
    if _model is None:
        from freefall.providers import get_provider
        _model = get_provider(MODEL, None)
        _model.effort, _model.workdir = like.effort, like.workdir
    if not _model.remembers:
        await _model.warm(prompt)
    _stay()
    return _model


async def taught(prompt: str) -> None:
    """It has just answered: a question about it goes to it, too, in the same conversation."""
    global _until
    _until = time.monotonic() + KEPT_S
    _stay()
    await _model.rest(prompt)


def failed() -> None:
    global _out
    _out = time.monotonic() + OUT_S
    leave()


def _stay() -> None:
    global _leaving
    if _leaving:
        _leaving.cancel()
    _leaving = asyncio.get_running_loop().call_later(KEPT_S, leave)


def leave() -> None:
    """Its processes end (about 200 MB)."""
    global _model, _until
    from freefall.providers import claude_cli
    for talk in (getattr(_model, "_talk", None), getattr(_model, "_spare", None)):
        if talk:
            claude_cli._kill(talk.proc)
    _model, _until = None, 0.0
