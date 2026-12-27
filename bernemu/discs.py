"""Changement de disque en pleine partie, sur PlayStation 1.

pcsxr lancé sans menu ne sait pas changer de disque. Mais en quittant avec Échap,
il sauvegarde l'état du jeu. On le relance donc avec l'autre disque et cet état :

1. l'état est copié sous le nom que pcsxr attend pour l'autre disque ;
2. pcsxr démarre avec « -load 11 », l'emplacement de la sauvegarde d'Échap ;
3. ce fichier, exécuté à part, appuie sur F9 puis F10 : le jeu voit le lecteur
   s'ouvrir puis se fermer, et lit le nouveau disque.
"""
from __future__ import annotations

import ctypes
import json
import re
import shutil
import sys
import time
from pathlib import Path

EXIT_SLOT = "010"       # emplacement utilisé par Échap
RESUME_ARGS = ["-load", "11"]
WINDOW = b"PCSXR"         # titre de la fenêtre de jeu


# --- nom des sauvegardes ----------------------------------------------------
def _reader(image: Path):
    """Fonction qui lit un secteur de 2048 octets d'un .cue, .bin ou .iso."""
    if image.suffix.lower() == ".cue":
        name = re.search(r'^[ \t]*FILE[ \t]+(?:"([^"\n]+)"|(\S+))',
                         image.read_text(errors="replace"), re.M | re.I)
        if not name:
            raise ValueError("cue sans FILE")
        image = image.parent / (name[1] or name[2])
    with open(image, "rb") as f:
        raw = f.read(12) == b"\0" + b"\xff" * 10 + b"\0"
        f.seek(15)
        mode = f.read(1)
    size, skip = (2352, 24 if mode == b"\2" else 16) if raw else (2048, 0)

    def read(sector: int) -> bytes:
        with open(image, "rb") as f:
            f.seek(sector * size + skip)
            return f.read(2048)
    return read


def _find(read, start: int, name: bytes) -> bytes:
    """Début d'un fichier du dossier racine."""
    for sector in range(start, start + 2):
        data, i = read(sector), 0
        while i < len(data) and data[i]:
            if data[i + 33:i + 33 + data[i + 32]].upper() == name:
                return read(int.from_bytes(data[i + 2:i + 6], "little"))
            i += data[i]
    raise ValueError("fichier absent du disque")


def state_name(image: Path) -> str:
    """Nom que pcsxr donne à la sauvegarde faite par Échap, ou « » s'il est inconnu."""
    try:
        read = _reader(image)
        volume = read(16)
        if volume[1:6] != b"CD001":
            return ""
        root = int.from_bytes(volume[158:162], "little")
        boot = re.search(rb"BOOT\s*=\s*cdrom:[\\/]*([^\s;]+)", _find(read, root, b"SYSTEM.CNF;1"), re.I)
        if not boot:
            return ""
        game = re.sub(rb"[^A-Za-z0-9]", b"", boot[1])[:9].decode("ascii")
        label = volume[40:72].split(b"\0")[0]
        if label.startswith(b" "):
            label = game.encode()
        return f"{label.split(b' ')[0].decode('ascii')}-{game}.{EXIT_SLOT}"
    except (OSError, ValueError, IndexError):
        return ""


# --- dernière partie de chaque jeu ------------------------------------------
class Sessions:
    """Retient, pour chaque jeu, le dernier disque utilisé et sa sauvegarde."""

    def __init__(self, file: Path, states: Path):
        self.file, self.states = file, states

    def _all(self) -> dict:
        try:
            data = json.loads(self.file.read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def last_disc(self, game: str) -> int:
        return self._all().get(game, {}).get("disc", 0)

    def saved_state(self, game: str) -> tuple[Path, int] | None:
        """État gardé par Échap et disque où il a été fait, s'il vient de la dernière partie."""
        last = self._all().get(game)
        if not last or not last["state"]:
            return None
        path = self.states / last["state"]
        if not path.exists():
            return None
        if path.stat().st_mtime >= last["started"]:
            return path, last["disc"]
        # Partie reprise puis arrêtée sans Échap : l'état de départ reste valable.
        return (path, last["resumed"]) if last["resumed"] is not None else None

    def start(self, game: str, disc: int, image: Path, resume: bool) -> bool:
        """Note la partie qui commence. Renvoie False si la reprise est impossible."""
        name, old = state_name(image), self.saved_state(game)
        if resume:
            if not name or not old:
                return False
            if old[0].name != name:
                shutil.copyfile(old[0], self.states / name)
        sessions = self._all()
        sessions[game] = {"disc": disc, "state": name, "started": time.time(),
                          "resumed": old[1] if resume else None}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        work = self.file.with_suffix(".tmp")
        work.write_text(json.dumps(sessions, ensure_ascii=False, indent=1))
        work.replace(self.file)
        return True


# --- touches envoyées à la fenêtre du jeu -----------------------------------
class _KeyEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("window", ctypes.c_ulong), ("root", ctypes.c_ulong),
                ("subwindow", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("x", ctypes.c_int), ("y", ctypes.c_int), ("x_root", ctypes.c_int),
                ("y_root", ctypes.c_int), ("state", ctypes.c_uint), ("keycode", ctypes.c_uint),
                ("same_screen", ctypes.c_int)]


class _Event(ctypes.Union):
    _fields_ = [("key", _KeyEvent), ("pad", ctypes.c_long * 24)]


class _Window:
    def __init__(self):
        x = self.x = ctypes.CDLL("libX11.so.6")
        for name, result, args in (
                ("XOpenDisplay", "c_void_p", "c_char_p"),
                ("XDefaultRootWindow", "c_ulong", "c_void_p"),
                ("XFetchName", "c_int", "c_void_p c_ulong c_void_p"),
                ("XQueryTree", "c_int", "c_void_p c_ulong c_void_p c_void_p c_void_p c_void_p"),
                ("XFree", "c_int", "c_void_p"),
                ("XStringToKeysym", "c_ulong", "c_char_p"),
                ("XKeysymToKeycode", "c_ubyte", "c_void_p c_ulong"),
                ("XSendEvent", "c_int", "c_void_p c_ulong c_int c_long c_void_p"),
                ("XSync", "c_int", "c_void_p c_int")):
            call = getattr(x, name)
            call.restype = getattr(ctypes, result)
            call.argtypes = [getattr(ctypes, a) for a in args.split()]
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise SystemExit("Pas d'écran X11.")
        self.root = x.XDefaultRootWindow(self.display)
        self.window = 0

    def find(self, parent: int = 0, depth: int = 4) -> int:
        parent = parent or self.root
        name = ctypes.c_char_p()
        if self.x.XFetchName(self.display, parent, ctypes.byref(name)) and name.value:
            match = name.value == WINDOW
            self.x.XFree(name)
            if match:
                return parent
        if not depth:
            return 0
        a, b, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        children = ctypes.POINTER(ctypes.c_ulong)()
        if not self.x.XQueryTree(self.display, parent, ctypes.byref(a), ctypes.byref(b),
                                 ctypes.byref(children), ctypes.byref(count)):
            return 0
        found = next((w for w in (self.find(children[i], depth - 1)
                                  for i in range(count.value)) if w), 0)
        if children:
            self.x.XFree(children)
        return found

    def tap(self, key: str) -> None:
        code = self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(key.encode()))
        for kind, mask, pause in ((2, 1, 0.15), (3, 2, 0.4)):       # appuyer, relâcher
            event = _Event()
            event.key = _KeyEvent(type=kind, display=self.display, window=self.window,
                                  root=self.root, keycode=code, same_screen=1)
            self.x.XSendEvent(self.display, self.window, 1, mask, ctypes.byref(event))
            self.x.XSync(self.display, 0)
            time.sleep(pause)


def main(swap: bool) -> None:
    window = _Window()
    limit = time.monotonic() + 30
    while not window.window:
        if time.monotonic() > limit:
            raise SystemExit("Fenêtre du jeu introuvable.")
        time.sleep(0.25)
        window.window = window.find()
    time.sleep(2)           # le temps de recharger la partie
    window.tap("F2")        # F1 et F3 reviennent à leur emplacement habituel
    if swap:
        window.tap("F9")
        time.sleep(2)
        window.tap("F10")


if __name__ == "__main__":      # exécuté à part : une erreur X11 arrête tout le programme
    main("--swap" in sys.argv)
