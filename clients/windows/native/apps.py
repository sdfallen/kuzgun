"""The programs in which things are made: music, pictures, films, games, 3D. They draw their own controls, so only the
picture tells what is on them. The strong model works in them (bridge.py), and is told here how."""
from __future__ import annotations

import re

import winapps

MADE_IN = re.compile(
    r"(fl(64)?( \(scaled\))?|ableton live.*|bitwig.*|reaper|cubase.*|nuendo.*|studio one|lmms|reason|protools|mixcraft.*|audacity|"
    r"blender|photoshop|illustrator|indesign|afterfx|adobe .*|animate|lightroom|affinity.*|resolve|capcut|vegas.*|filmora.*|"
    r"wondershare.*|krita.*|gimp.*|inkscape|aseprite|figma|coreldrw|paintdotnet|clipstudiopaint|sai2?|paintstudio\.view|unity|"
    r"unrealeditor.*|ue4editor.*|godot.*|robloxstudio.*|3dsmax|maya|cinema 4d.*|zbrush.*|houdini.*|nuke.*|sketchup|acad.*|sldworks|"
    r"fusion360|freecad|rhino|obs(32|64)|ultimaker.*|bambu-studio|prusa-slicer)\.exe")
NAMED = re.compile(
    r"\b(fl ?studio|fruity ?loops?|ableton|bitwig|reaper|cubase|lmms|pro ?tools|audacity|blender|photoshop|illustrator|indesign|"
    r"after ?effects|premiere|lightroom|davinci|resolve|capcut|vegas|filmora|krita|gimp|inkscape|aseprite|figma|corel|paint ?3d|unity|"
    r"unreal|godot|roblox ?studio|3ds ?max|maya|cinema ?4d|zbrush|houdini|sketchup|autocad|solidworks|fusion ?360|freecad|obs)\w{0,4}\b")
# What follows the name when something is to be done in the program: "Blender'da ...", "FL Studio'yu aç ve ...".
INSIDE = re.compile(r"\W?[dt][ae]\b|\w*\W+(\w+ )?ac\w*\b.*\b(ve|sonra|orada|icinde|yeni)\b|.*\bopen\b|\w* and\b")
MUSIC_IN = re.compile(r"(fl(64)?( \(scaled\))?|ableton live.*|bitwig.*|reaper|cubase.*|studio one|lmms|reason|mixcraft.*)\.exe")
FL = re.compile(r"fl(64)?( \(scaled\))?\.exe")
MUSICAL = re.compile(r"\b(beat|melodi|akor|bas ?line|bass|808|davul|ritim|ritm|nota|midi|hi ?hat|kick|snare|trap|drill|lofi|lo fi|enstrumantal|"
                     r"piyano|melody|chord|drum)\w*\b.*\b(yap|yaz|olustur|hazirla|ekle|koy|uret|bestele|make|write|add|create)")
# Of these it is known without looking that they tell what is on them, or that the daily model is at home in them.
DAILY = re.compile(r"(chrome|msedge|firefox|opera|brave|explorer|winword|excel|powerpnt|outlook|olk|onenote|notepad|mspaint|applicationframehost|"
                   r"whatsapp.*|telegram|discord|slack|ms-teams|teams|zoom|skype|spotify|steam.*|epicgameslauncher|code|devenv|claude|chatgpt|"
                   r"acrobat|acrord32|vlc|taskmgr|systemsettings|searchhost|searchapp|shellexperiencehost|windowsterminal|cmd|powershell|"
                   r"mintty|calculatorapp|kuzgun|freefall.*)\.exe")
FEW = 10  # controls told of a whole window: its title bar and menu, nothing of what is in it
WORKSHOP = ("This program draws its own controls, and what you see is all there is. Prefer its keyboard shortcuts and menus to small icons. "
            "A menu, a list or a dialog that has just opened is looked at before anything in it is chosen or typed: end the reply there. "
            "A field keeps its old value: double-click it and press ctrl+a, then type. Look closer (inspect) at small things before you click them. "
            "Do everything that was asked, one part after the other, in this program and not in another one. Say done only for what the last "
            "screenshot shows; when it shows something else, put it right.")
FL_KEYS = ("FL Studio's keys: space plays and stops, l switches pattern and song, f5 playlist, f6 channel rack, f7 piano roll, f9 mixer, "
           "f8 plugin picker, f4 new pattern, ctrl+s saves, ctrl+r exports wav, ctrl+shift+r mp3, ctrl+z undoes (ctrl+alt+z further back), "
           "escape closes a window. In the piano roll: p draw, b paint, d delete, e select, ctrl+a all, ctrl+b repeats the selection to the right, "
           "ctrl+up and ctrl+down an octave, alt+q quantize, alt+s strum, alt+a arpeggiate. In the channel rack: alt+c clones a channel, "
           "alt+del deletes it. When letters play notes instead, ctrl+t turns that off.")
MUSIC = ('Notes (a melody, chords, a bass line, drums, a whole beat) are never clicked or drawn one by one. They are one line: music "what it is, with '
         'style, tempo, key and parts as the user said". A producer writes them into MIDI files, and you are then told how they get into the '
         'program. A wish about them later: change music "what to change". When the user wants to hear or have a beat and no music program is '
         "open, it is the same line.")


def exe(hwnd: int) -> str:
    return winapps._exe(winapps._pid(hwnd)).lower() if hwnd else ""


def meant(said: str) -> bool:
    """Is one of these programs named to be worked in? Opening it, or a question about it, is the daily model's."""
    m = NAMED.search(said)
    return bool(m) and (bool(INSIDE.match(said, m.end(1))) or any(MADE_IN.fullmatch(name.lower()) for _, _, name, _ in winapps.windows()))


async def guide(hwnd: int, said: str, early) -> list[str]:
    """What the model is told about working in the program in front, or in the one the request (folded) names; nothing for a
    daily one. `early`: the controls of the window, being read."""
    import asyncio
    name, told = exe(hwnd), []
    if MADE_IN.fullmatch(name) or meant(said):
        told.append(WORKSHOP)
    elif name and not DAILY.fullmatch(name):
        try:
            _, reply = await asyncio.wait_for(asyncio.shield(early), .15)
            if reply and len(reply.get("els", "x" * 99)) <= FEW and not whole_screen(hwnd):
                told.append(WORKSHOP)
        except Exception:  # not read in time: a large window, which tells enough
            pass
    if FL.fullmatch(name) or told and re.search(r"\b(fl ?studio|fruity ?loop)", said):
        told.append(FL_KEYS)
    if MUSIC_IN.fullmatch(name) or MUSICAL.search(said):
        told.append(MUSIC)
    return told


def whole_screen(hwnd: int) -> bool:
    """A game or a film: nothing around it."""
    left, top, right, bottom = winapps.rect(hwnd)
    size = winapps.user32.GetSystemMetrics
    return left == 0 and top == 0 and right == size(0) and bottom == size(1)
