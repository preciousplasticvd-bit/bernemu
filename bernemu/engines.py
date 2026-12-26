"""Trouve, installe et lance les moteurs d'émulation."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sysconfig
import zipfile
from pathlib import Path

from . import gamepads
from .systems import ROMSET_SYSTEMS, SYSTEMS, Engine, System

HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "bernemu"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "bernemu"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "bernemu"
BIOS_DIR = DATA / "bios"
DEFAULT_CFG = Path("/etc/retroarch.cfg")

CORE_DIRS = [
    Path("/usr/lib") / (sysconfig.get_config_var("MULTIARCH") or "x86_64-linux-gnu") / "libretro",
    Path("/usr/lib/libretro"),
    HOME / ".config/retroarch/cores",
]


class LaunchError(Exception):
    """Problème à montrer tel quel à l'utilisateur."""


def core_path(engine: Engine) -> Path | None:
    for d in CORE_DIRS:
        p = d / f"{engine.target}_libretro.so"
        if p.exists():
            return p
    return None


def program_path(name: str) -> str | None:
    # Debian range les jeux dans /usr/games, parfois absent du PATH.
    return shutil.which(name, path=os.environ.get("PATH", "") + ":/usr/games:/usr/local/games")


def is_ready(engine: Engine) -> bool:
    if engine.kind == "core":
        return bool(core_path(engine) and program_path("retroarch"))
    return bool(program_path(engine.target))


def ready_engine(system: System) -> Engine | None:
    return next((e for e in system.engines if is_ready(e)), None)


def available_packages() -> set[str]:
    """Paquets du catalogue réellement proposés par les dépôts de ce PC."""
    wanted = sorted({e.package for s in SYSTEMS for e in s.engines if e.package} | {"retroarch"})
    try:
        out = subprocess.run(["apt-cache", "policy", *wanted], capture_output=True, text=True,
                             env={**os.environ, "LC_ALL": "C"}, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    found, current = set(), ""
    for line in out.splitlines():
        if line and not line.startswith(" "):
            current = line.rstrip(":")
        elif "Candidate:" in line and "(none)" not in line:
            found.add(current)
    return found


def packages_for(system: System, available: set[str]) -> list[str]:
    """Paquets à installer pour le meilleur moteur disponible."""
    for e in system.engines:
        if e.package in available:
            if e.kind == "program":
                return [e.package]
            if "retroarch" in available:
                return ["retroarch", e.package]
    return []


def install_command(system: System, available: set[str]) -> list[str]:
    packages = packages_for(system, available)
    if not packages:
        raise LaunchError(f"Aucun moteur pour {system.name} dans les dépôts de ce PC.")
    return ["pkexec", "apt-get", "install", "-y", *packages]


def missing_bios(system: System, engine: Engine | None) -> bool:
    # pcsxr possède un BIOS de remplacement ; seuls les cœurs l'exigent ici.
    if not system.bios or (engine and engine.kind != "core"):
        return False
    return not any((BIOS_DIR / n).exists() for n in system.bios.names)


def write_retroarch_config() -> Path:
    """Crée une configuration RetroArch propre à BernEMU.

    La configuration personnelle de RetroArch (~/.config/retroarch) n'est pas touchée.
    Le fichier n'est créé qu'une fois : les réglages faits en jeu sont donc conservés.
    """
    cfg = CONFIG / "retroarch.cfg"
    for d in (CONFIG, BIOS_DIR, DATA / "saves", DATA / "states"):
        d.mkdir(parents=True, exist_ok=True)
    if not cfg.exists():
        base = DEFAULT_CFG.read_text(errors="replace") if DEFAULT_CFG.exists() else ""
        ours = {
            "video_fullscreen": "true",
            "video_windowed_fullscreen": "true",
            "input_joypad_driver": "sdl2",      # reconnaît les manettes courantes sans réglage
            "input_autodetect_enable": "true",
            "input_menu_toggle_gamepad_combo": "4",   # Start + Select : menu RetroArch
            "savefile_directory": str(DATA / "saves"),
            "savestate_directory": str(DATA / "states"),
            "system_directory": str(BIOS_DIR),
            "config_save_on_exit": "true",
        }
        kept = [l for l in base.splitlines() if l.split("=")[0].strip() not in ours]
        cfg.write_text("\n".join(kept + [f'{k} = "{v}"' for k, v in ours.items()]) + "\n")
    return cfg


def unzipped(system: System, path: Path) -> Path:
    """Extrait le jeu d'un .zip dans le cache, qui ne garde qu'un jeu à la fois."""
    if path.suffix.lower() != ".zip":
        return path
    folder = CACHE / "jeu"
    try:
        with zipfile.ZipFile(path) as z:
            info = next((i for i in z.infolist()
                         if Path(i.filename).suffix.lower().lstrip(".") in system.exts), None)
            if not info:
                raise LaunchError("Ce .zip ne contient aucun jeu reconnu.")
            target = folder / Path(info.filename).name
            if target.exists() and target.stat().st_size == info.file_size:
                return target
            folder.mkdir(parents=True, exist_ok=True)
            for old in folder.iterdir():
                old.unlink()
            with z.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            return target
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as e:
        raise LaunchError(f"Impossible d'ouvrir ce .zip : {e}") from e


def launch_command(system: System, rom: str) -> list[str]:
    path = Path(rom)
    if not path.exists():
        raise LaunchError("Le fichier du jeu est introuvable. Le disque est-il branché ?")
    engine = ready_engine(system)
    if not engine:
        raise LaunchError(f"Installe d'abord le moteur pour {system.name}.")
    if missing_bios(system, engine):
        raise LaunchError(f"{system.bios.note}\nDossier : {BIOS_DIR}")
    if engine.kind == "core":
        return [program_path("retroarch"), "--config", str(write_retroarch_config()),
                "-L", str(core_path(engine)), str(path)]
    if engine.unzip:
        path = unzipped(system, path)
    values = {"rom": str(path), "dir": str(path.parent),
              "parent": str(path.parent.parent), "stem": path.stem}
    pads = []
    if engine.target == "mednafen":
        home = Path(os.environ.get("MEDNAFEN_HOME") or HOME / ".mednafen")
        pads = gamepads.mednafen_args(gamepads.connected(), home / "mednafen.cfg")
    elif engine.target == "mupen64plus":
        pads = gamepads.mupen_args(gamepads.connected())
    return [program_path(engine.target), *pads, *(a.format(**values) for a in engine.args)]


def arcade_titles(games: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """Remplace « kof95 » par le vrai titre, demandé à MAME s'il est installé."""
    mame = program_path("mame")
    if not mame or not any(system in ROMSET_SYSTEMS for _, _, system in games):
        return games
    try:
        out = subprocess.run([mame, "-listfull"], capture_output=True, text=True,
                             errors="replace", timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return games
    titles = dict(re.findall(r'^(\S+)\s+"(.*)"\s*$', out, re.M))
    return [(path, titles.get(Path(path).stem.lower(), title)
             if system in ROMSET_SYSTEMS else title, system) for path, title, system in games]
