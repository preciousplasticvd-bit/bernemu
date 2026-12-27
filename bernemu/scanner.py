"""Reconnaît les jeux d'un dossier. Ne modifie et ne déplace jamais rien."""
from __future__ import annotations

import os
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .systems import ALL_EXTS, BY_EXT, BY_FOLDER, BY_ID, MAKERS, ROMSET_SYSTEMS

# Fichiers de support qui ne sont pas des jeux.
SUPPORT = {"neogeo.zip", "qsound.zip", "pgm.zip"}


@dataclass
class ScanResult:
    games: list[tuple[str, str, str]] = field(default_factory=list)  # chemin, titre, console
    unknown: list[str] = field(default_factory=list)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def clean_title(path: Path) -> str:
    """« Jeu, The (USA) [!].nes » devient « Jeu, The »."""
    title = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", path.stem).replace("_", " ").strip()
    return title or path.stem


def name_system(name: str) -> str | None:
    """Console désignée par un nom de dossier, avec ou sans marque ni parenthèses."""
    name = re.sub(r"[(\[][^)\]]*[)\]]", "", name)
    full = _norm(name)
    candidates = [full]
    candidates += [full[len(m):] for m in MAKERS if full.startswith(m)]
    # « Sega - Mega Drive - Genesis » : chaque partie, sauf une marque seule.
    candidates += [p for p in map(_norm, reversed(re.split(r"\s+-\s+|_-_", name)))
                   if p not in MAKERS]
    return next((BY_FOLDER[c] for c in candidates if c in BY_FOLDER), None)


def folder_system(path: Path, root: Path) -> str | None:
    """Console nommée par le dossier le plus proche du fichier."""
    for parent in path.parents:
        found = name_system(parent.name)
        if found:
            return found
        if parent == root:
            break
    return None


def _read(path: Path, offset: int, size: int) -> bytes:
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            return f.read(size)
    except OSError:
        return b""


def _is_genesis(head: bytes) -> bool:
    return head[0x100:0x110].lstrip().startswith(b"SEGA")


def ps3_folder_title(folder: Path) -> str | None:
    """Titre du jeu PS3 extrait dans ce dossier, ou None si ce n'en est pas un."""
    for game in (folder / "PS3_GAME", folder):
        if (game / "USRDIR/EBOOT.BIN").is_file() and (game / "PARAM.SFO").is_file():
            return _sfo_title(_read(game / "PARAM.SFO", 0, 100_000)) or folder.name
    return None


def _sfo_title(data: bytes) -> str:
    """Champ TITLE d'un PARAM.SFO, la fiche d'identité d'un jeu PlayStation."""
    try:
        magic, _, keys, values, count = struct.unpack_from("<4sIIII", data)
        if magic != b"\0PSF":
            return ""
        for i in range(min(count, 500)):
            key, _, size, _, value = struct.unpack_from("<HHIII", data, 20 + 16 * i)
            start = keys + key
            if data[start:data.index(b"\0", start)] == b"TITLE":
                raw = data[values + value:values + value + size].split(b"\0")[0]
                return " ".join(raw.decode("utf-8", "replace").split())
    except (struct.error, ValueError):
        pass
    return ""


# Débuts possibles de la partition de jeu d'un disque Xbox, selon la copie.
XBOX_OFFSETS = (0, 0xFB20, 0x20600, 0x2080000, 0xFD90000, 0x18300000)
# Paquets Xbox 360 jouables : jeu installé, à la demande, démo, Arcade.
XBOX_GAMES = {0x4000, 0x7000, 0x80000, 0xD0000}


def _xbox_disc(path: Path) -> str | None:
    """« xbox360 » ou « xbox » (la première, que Xenia ne lit pas)."""
    for offset in XBOX_OFFSETS:
        head = _read(path, offset + 32 * 2048, 28)
        if head[:20] == b"MICROSOFT*XBOX*MEDIA" and len(head) == 28:
            sector, size = struct.unpack_from("<II", head, 20)
            names = _read(path, offset + sector * 2048, min(size, 1 << 20)).lower()
            return "xbox360" if b"default.xex" in names else "xbox"
    return None


def xbox_package_title(path: Path) -> str | None:
    """Titre d'un jeu Xbox 360 numérique, un fichier sans extension."""
    if _read(path, 0, 4) not in (b"LIVE", b"PIRS", b"CON "):
        return None
    head = _read(path, 0, 0x1791)
    if len(head) < 0x1791 or int.from_bytes(head[0x344:0x348], "big") not in XBOX_GAMES:
        return None
    for start in (0x411, 0x1691):       # nom du contenu, puis nom du jeu
        text = head[start:start + 0x100].decode("utf-16-be", "replace").split("\0")[0].strip()
        if text:
            return text
    return path.name


def _disc_system(path: Path) -> str | None:
    """Lit l'identifiant d'une image disque : secteur 1 (PS3) ou 16 (PS1, PSP)."""
    if _read(path, 2048, 12) == b"PlayStation3":
        return "ps3"
    target = path
    if path.suffix.lower() == ".cue":
        names = cue_files(path)
        if not names:
            return None
        target = names[0]
    for offset in (16 * 2048 + 8, 16 * 2352 + 16 + 8, 16 * 2352 + 24 + 8):
        ident = _read(target, offset, 16)
        if ident.startswith(b"PLAYSTATION"):
            return "psx"
        if ident.startswith(b"PSP GAME"):
            return "psp"
    return None


def cue_files(path: Path) -> list[Path]:
    text = _read(path, 0, 200_000).decode("utf-8", "replace")
    return [path.parent / n for n in re.findall(r'FILE\s+"([^"]+)"', text, re.I)]


def gdi_files(path: Path) -> list[Path]:
    """Pistes d'un disque Dreamcast : « 1 0 4 2352 "piste01.bin" 0 »."""
    text = _read(path, 0, 200_000).decode("utf-8", "replace")
    found = re.findall(r'^[ \t]*\d+[ \t]+\d+[ \t]+\d+[ \t]+\d+[ \t]+(?:"([^"]+)"|(\S+))', text, re.M)
    return [path.parent / (quoted or plain) for quoted, plain in found]


def m3u_files(path: Path) -> list[Path]:
    text = _read(path, 0, 200_000).decode("utf-8", "replace")
    return [path.parent / l.strip() for l in text.splitlines()
            if l.strip() and not l.startswith("#")]


def _zip_system(path: Path) -> str | None:
    try:
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                ext = Path(info.filename).suffix.lower().lstrip(".")
                if ext in BY_EXT:
                    return BY_EXT[ext]
                if ext in ("md", "bin"):
                    with z.open(info) as f:
                        if _is_genesis(f.read(0x110)):
                            return "genesis"
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError):
        pass
    return None


def _zip_holds(path: Path, exts: tuple[str, ...]) -> bool:
    try:
        with zipfile.ZipFile(path) as z:
            return any(Path(n).suffix.lower().lstrip(".") in exts for n in z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def _holds_archives(path: Path) -> bool:
    """Vrai pour une collection : un .zip qui contient d'autres archives."""
    try:
        with zipfile.ZipFile(path) as z:
            return any(n.lower().endswith((".zip", ".7z", ".rar")) for n in z.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def identify(path: Path, root: Path) -> str | None:
    ext = path.suffix.lower().lstrip(".")
    by_folder = folder_system(path, root)
    if ext in BY_EXT:
        return BY_EXT[ext]
    if ext == "zip":
        if by_folder in ROMSET_SYSTEMS:
            return None if _holds_archives(path) else by_folder
        # Un cœur RetroArch ouvre lui-même les .zip de cartouches.
        found = _zip_system(path)
        if not found and by_folder and any(e.unzip for e in BY_ID[by_folder].engines):
            found = by_folder if _zip_holds(path, BY_ID[by_folder].folder_exts) else None
        return found
    if ext in ("md", "bin") and _is_genesis(_read(path, 0, 0x110)):
        return "genesis"
    if ext == "iso" and (xbox := _xbox_disc(path)):
        return xbox if xbox in BY_ID else None
    if ext in ("iso", "cue", "bin"):
        disc = _disc_system(path)
        if disc and ext != "bin":
            return disc
    if ext == "md":        # sans en-tête Sega : sans doute un texte Markdown
        return None
    if by_folder and ext in BY_ID[by_folder].folder_exts:
        return by_folder
    return None


def scan(root: str | os.PathLike) -> ScanResult:
    root = Path(root).resolve()
    result = ScanResult()
    files: list[Path] = []
    for base, dirs, names in os.walk(root):
        title = ps3_folder_title(Path(base))
        if title:               # le dossier entier est un seul jeu
            result.games.append((base, title, "ps3"))
            dirs.clear()
            continue
        xex = next((n for n in names if n.lower() == "default.xex"), None)
        if xex:                 # jeu Xbox 360 extrait
            result.games.append((os.path.join(base, xex), Path(base).name, "xbox360"))
            dirs.clear()
            continue
        # « ABCD.data » contient les morceaux du paquet Xbox 360 « ABCD ».
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not (d.endswith(".data") and d[:-5] in names))
        for name in sorted(names):
            if "." not in name:
                title = xbox_package_title(Path(base) / name)
                if title:
                    result.games.append((os.path.join(base, name), title, "xbox360"))
                continue
            ext = Path(name).suffix.lower().lstrip(".")
            if not name.startswith(".") and ext in ALL_EXTS:
                files.append(Path(base) / name)

    # Les pistes d'un .cue et les disques d'un .m3u appartiennent au jeu parent.
    parts: set[Path] = set()
    for f in files:
        if f.suffix.lower() == ".cue":
            parts.update(cue_files(f))
        elif f.suffix.lower() == ".gdi":
            parts.update(gdi_files(f))
        elif f.suffix.lower() == ".m3u":
            parts.update(m3u_files(f))

    for f in files:
        if f in parts or f.name.lower() in SUPPORT:
            continue
        system = identify(f, root)
        if system:
            result.games.append((str(f), clean_title(f), system))
        elif f.suffix.lower() != ".md":
            result.unknown.append(str(f))
    return result
