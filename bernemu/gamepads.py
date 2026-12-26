"""Manettes branchées et leur disposition, pour les émulateurs autonomes.

RetroArch comprend la base SDL_GameControllerDB tout seul. mednafen et mupen64plus,
non : on traduit donc la même base dans leur propre langage.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DB = Path(__file__).resolve().parent / "data" / "gamecontrollerdb.txt"
DEVICES = "/proc/bus/input/devices"
HATS = range(0x10, 0x18)            # ABS_HAT0X … ABS_HAT3Y
BTN_MISC = 0x100


@dataclass(frozen=True)
class Pad:
    name: str
    bus: int
    vendor: int
    product: int
    version: int
    js: int                         # numéro dans /dev/input/jsN
    axes: tuple[int, ...]           # codes ABS du noyau, dans l'ordre
    buttons: int

    @property
    def mednafen_id(self) -> str:
        return "0x" + "".join(f"{n:04x}" for n in (
            self.bus, self.vendor, self.product, self.version,
            len(self.axes), self.buttons)) + "0" * 8


def _bits(text: str) -> list[int]:
    """Décode un champ « B: KEY=… » : mots de 64 bits, le plus fort d'abord."""
    value = 0
    for word in text.split():
        value = value << 64 | int(word, 16)
    return [i for i in range(value.bit_length()) if value >> i & 1]


def connected(source: str | Path = DEVICES) -> list[Pad]:
    try:
        blocks = Path(source).read_text(errors="replace").split("\n\n")
    except OSError:
        return []
    pads = []
    for block in blocks:
        js = re.search(r"^H: Handlers=.*\bjs(\d+)", block, re.M)
        if not js:
            continue
        name = re.search(r'^N: Name="(.*)"', block, re.M)
        ids = dict(re.findall(r"\b(Bus|Vendor|Product|Version)=([0-9a-fA-F]+)", block))
        maps = dict(re.findall(r"^B: (KEY|ABS)=(.*)$", block, re.M))
        pads.append(Pad(
            (name[1].strip() if name else "") or "Manette",
            *(int(ids.get(k, "0"), 16) for k in ("Bus", "Vendor", "Product", "Version")),
            int(js[1]), tuple(_bits(maps.get("ABS", ""))),
            sum(b >= BTN_MISC for b in _bits(maps.get("KEY", "")))))
    return sorted(pads, key=lambda p: p.js)


@lru_cache(maxsize=1)
def _database() -> dict[tuple[int, int], list[tuple[int, dict[str, str]]]]:
    db: dict = {}
    for line in DB.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        guid, _name, *fields = line.split(",")
        try:
            raw = bytes.fromhex(guid)
        except ValueError:
            continue
        if len(raw) != 16 or raw[6:8] != b"\0\0" or raw[10:12] != b"\0\0":
            continue                # identifiant bâti sur un nom, pas sur un modèle
        vendor, product, version = (int.from_bytes(raw[i:i + 2], "little") for i in (4, 8, 12))
        layout = dict(f.split(":", 1) for f in fields if ":" in f)
        db.setdefault((vendor, product), []).append((version, layout))
    return db


def layout(pad: Pad) -> dict[str, str]:
    """Disposition SDL (« a » = bouton du bas, « b » = droite…), vide si inconnue."""
    known = _database().get((pad.vendor, pad.product), []) if pad.vendor else []
    if not known:
        return {}
    return next((l for v, l in known if v == pad.version), known[0][1])


def _parse(control: str):
    """« b3 » → (button, 3, "") ; « -a1 » → (axis, 1, "-") ; « h0.4 » → (hat, 0, 4)."""
    m = re.fullmatch(r"([+-]?)([ab])(\d+)(~?)", control)
    if m:
        return ("button" if m[2] == "b" else "axis"), int(m[3]), m[1]
    m = re.fullmatch(r"h(\d+)\.(\d+)", control)
    return ("hat", int(m[1]), int(m[2])) if m else None


def player_one(pads: list[Pad]) -> Pad | None:
    """Manette du joueur 1 : une manette connue, de préférence avec un stick."""
    known = [p for p in pads if layout(p)]
    return next((p for p in known if "leftx" in layout(p)), known[0] if known else None)


# --- mednafen ---------------------------------------------------------------
# Touche de la manette PC Engine -> (position SDL, touche de clavier d'origine).
PCE_KEYS = {
    "up": ("dpup", 26), "down": ("dpdown", 22), "left": ("dpleft", 4), "right": ("dpright", 7),
    "i": ("b", 91), "ii": ("a", 90), "iii": ("x", 89), "iv": ("y", 92),
    "v": ("leftshoulder", 93), "vi": ("rightshoulder", 94),
    "select": ("back", 43), "run": ("start", 40),
}


def _mednafen_control(pad: Pad, control: str) -> str | None:
    parsed = _parse(control)
    if not parsed:
        return None
    kind, n, detail = parsed
    if kind == "button":
        return f"button_{n}"
    if kind == "axis":
        # SDL ne compte pas les croix « hat » parmi les axes, le noyau oui.
        plain = [i for i, code in enumerate(pad.axes) if code not in HATS]
        return f"abs_{plain[n]}{detail or '+'}" if n < len(plain) else None
    code = HATS[2 * n + (detail in (1, 4))]
    if code not in pad.axes:
        return None
    return f"abs_{pad.axes.index(code)}{'-' if detail in (1, 8) else '+'}"


def mednafen_args(pads: list[Pad], config: Path) -> list[str]:
    """Options donnant la première manette au joueur 1, en gardant le clavier."""
    pad = player_one(pads)
    if not pad:
        return []
    try:
        # Réglage fait à la main dans mednafen (Alt+Maj+1) : on le respecte.
        if re.search(r"^pce\.input\.port1\.gamepad\.\w+ .*" + pad.mednafen_id,
                     config.read_text(errors="replace"), re.M):
            return []
    except OSError:
        pass
    args = []
    for key, (position, scancode) in PCE_KEYS.items():
        control = _mednafen_control(pad, layout(pad).get(position, ""))
        if control:
            args += [f"-pce.input.port1.gamepad.{key}",
                     f"keyboard 0x0 {scancode} || joystick {pad.mednafen_id} {control}"]
    return args


# --- mupen64plus ------------------------------------------------------------
def _mupen_control(control: str) -> str | None:
    parsed = _parse(control)
    if not parsed:
        return None
    kind, n, detail = parsed
    if kind == "button":
        return f"button({n})"
    if kind == "axis":
        return f"axis({n}{detail or '+'})"
    return f"hat({n} {({1: 'Up', 2: 'Right', 4: 'Down', 8: 'Left'})[detail]})"


def _mupen_pair(low: str, high: str) -> str | None:
    """Réunit deux directions : « axis(0-,0+) »."""
    a, b = _mupen_control(low), _mupen_control(high)
    if not a or not b or a.split("(")[0] != b.split("(")[0]:
        return None
    return f"{a[:-1]},{b.split('(')[1]}"


def mupen_args(pads: list[Pad]) -> list[str]:
    """Réglage manuel du joueur 1 pour la Nintendo 64."""
    pad = player_one(pads)
    if not pad:
        return []
    l = layout(pad)
    get = lambda name: _mupen_control(l.get(name, ""))
    if "leftx" in l and "lefty" in l:
        axis = {n: re.sub(r"^[+-]", "", l[n]) for n in ("leftx", "lefty", "rightx", "righty") if n in l}
        x, y = (_mupen_pair("-" + axis[n], "+" + axis[n]) for n in ("leftx", "lefty"))
        values = {"DPad R": get("dpright"), "DPad L": get("dpleft"),
                  "DPad D": get("dpdown"), "DPad U": get("dpup"),
                  "Z Trig": get("lefttrigger") or get("leftshoulder"),
                  "L Trig": get("leftshoulder") if "lefttrigger" in l else get("back")}
        if "rightx" in axis and "righty" in axis:
            values |= {"C Button R": _mupen_control("+" + axis["rightx"]),
                       "C Button L": _mupen_control("-" + axis["rightx"]),
                       "C Button D": _mupen_control("+" + axis["righty"]),
                       "C Button U": _mupen_control("-" + axis["righty"])}
    else:
        # Pas de stick : la croix remplace le stick, indispensable sur N64.
        x = _mupen_pair(l.get("dpleft", ""), l.get("dpright", ""))
        y = _mupen_pair(l.get("dpup", ""), l.get("dpdown", ""))
        values = {"Z Trig": get("leftshoulder"), "L Trig": get("back"),
                  "C Button D": get("b"), "C Button L": get("y")}
    if not x or not y:
        return []
    values |= {"X Axis": x, "Y Axis": y, "A Button": get("a"), "B Button": get("x"),
               "Start": get("start"), "R Trig": get("rightshoulder")}
    values = {"mode": "0", "device": str(pads.index(pad)), "plugged": "True",
              "mouse": "False", "AnalogDeadzone": "4096,4096",
              "AnalogPeak": "32768,32768", **values}
    args = ["--nosaveoptions"]
    for name, value in values.items():
        if value:
            args += ["--set", f"Input-SDL-Control1[{name}]={value}"]
    return args


# --- pcsxr ------------------------------------------------------------------
PCSXR_MARK = "# Créé par BernEMU"
# Touche PS1 -> (position SDL, touche de clavier d'origine, code X11).
PSX_KEYS = {
    "Select": ("back", 0x63), "Start": ("start", 0x76), "L3": ("leftstick", 0),
    "R3": ("rightstick", 0), "Analog": ("guide", 0x62),
    "Up": ("dpup", 0xff52), "Right": ("dpright", 0xff53),
    "Down": ("dpdown", 0xff54), "Left": ("dpleft", 0xff51),
    "L2": ("lefttrigger", 0x65), "R2": ("righttrigger", 0x74),
    "L1": ("leftshoulder", 0x77), "R1": ("rightshoulder", 0x72),
    "Triangle": ("y", 0x64), "Circle": ("b", 0x78), "Cross": ("a", 0x7a), "Square": ("x", 0x73),
}


def _pcsxr_control(control: str) -> str:
    """« type,valeur » : 1 = axe (±(n+1)), 2 = croix, 3 = bouton, 0 = rien."""
    parsed = _parse(control)
    if not parsed:
        return "0,0"
    kind, n, detail = parsed
    if kind == "button":
        return f"3,{n}"
    if kind == "axis":
        return f"1,{-(n + 1) if detail == '-' else n + 1}"
    return f"2,{n << 8 | detail}"


def write_pcsxr_pad(pads: list[Pad], config: Path) -> None:
    """Règle la manette PS1, sauf si l'utilisateur l'a déjà fait dans pcsxr."""
    pad = player_one(pads)
    if not pad:
        return
    try:
        if not config.read_text(errors="replace").startswith(PCSXR_MARK):
            return
    except OSError:
        pass
    l = layout(pad)
    stick = "leftx" in l and "lefty" in l
    lines = [PCSXR_MARK + " ; supprime cette ligne pour garder tes propres réglages.",
             "[CONFIG]", "Threaded=1", "HideCursor=1", "[PAD1]",
             f"DevNum={pads.index(pad)}", f"Type={7 if stick else 4}"]      # 7 : DualShock
    lines += [f"{key}={keysym},{_pcsxr_control(l.get(position, ''))}"
              for key, (position, keysym) in PSX_KEYS.items()]
    for side in ("left", "right"):
        for axis in "xy":
            control = l.get(side + axis, "").lstrip("+-")
            for sign, letter in (("+", "P"), ("-", "M")):
                lines.append(f"{side.title()}Analog{axis.upper()}{letter}=0,"
                             + _pcsxr_control(sign + control if control else ""))
    # Pas de deuxième joueur : la même manette ne doit pas jouer les deux.
    lines += ["[PAD2]", "DevNum=-1"]
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("\n".join(lines) + "\n")


# --- RPCS3 ------------------------------------------------------------------
# Codes ABS d'une manette moderne : deux sticks, deux gâchettes et la croix.
MODERN_AXES = {0, 1, 2, 3, 4, 5, 0x10, 0x11}
SONY = 0x054C


def write_rpcs3_pad(pads: list[Pad], config: Path) -> None:
    """Choisit la manette dans RPCS3, qui n'écoute que le clavier au départ.

    Un réglage existant est gardé. Les boutons par défaut de RPCS3 conviennent aux
    manettes modernes ; les autres se règlent dans RPCS3.
    """
    pad = next((p for p in pads if MODERN_AXES.issubset(p.axes)), None)
    if not pad or config.exists():
        return
    name = pad.name.replace("\\", "\\\\").replace('"', '\\"')
    lines = ["Player 1 Input:", "  Handler: Evdev", f'  Device: "{name}"', '  Buddy Device: "Null"']
    if pad.vendor == SONY:      # Linux y nomme X le triangle et Y le carré
        lines += ["  Config:", "    Square: Y", "    Triangle: X"]
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("\n".join(lines) + "\n")
