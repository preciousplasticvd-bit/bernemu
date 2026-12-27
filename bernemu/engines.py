"""Trouve, installe et lance les moteurs d'émulation."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path

from . import discs, gamepads
from .scanner import m3u_files
from .systems import ROMSET_SYSTEMS, SYSTEMS, Engine, System

HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share") / "bernemu"
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "bernemu"
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "bernemu"
BIOS_DIR = DATA / "bios"
DEFAULT_CFG = Path("/etc/retroarch.cfg")

FLATPAK_DIRS = [HOME / ".local/share/flatpak/app", Path("/var/lib/flatpak/app")]
FLATHUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"

APPS = DATA / "apps"
RPCS3 = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "rpcs3"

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


def appimage_path(engine: Engine) -> Path:
    return APPS / f"{engine.target}.AppImage"


def is_ready(engine: Engine) -> bool:
    if engine.kind == "core":
        return bool(core_path(engine) and program_path("retroarch"))
    if engine.kind == "flatpak":
        return bool(program_path("flatpak")
                    and any((d / engine.target).is_dir() for d in FLATPAK_DIRS))
    if engine.kind == "appimage":
        return os.access(appimage_path(engine), os.X_OK)
    return all(program_path(n) for n in (engine.target, *(h for h, _ in engine.helpers)))


def ready_engine(system: System) -> Engine | None:
    return next((e for e in system.engines if is_ready(e)), None)


def available_packages() -> set[str]:
    """Paquets du catalogue réellement proposés par les dépôts de ce PC."""
    wanted = sorted({e.package for s in SYSTEMS for e in s.engines if e.package}
                    | {p for s in SYSTEMS for e in s.engines for _, p in e.helpers} | {"retroarch"})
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
            helpers = [p for _, p in e.helpers]
            if e.kind == "program" and available.issuperset(helpers):
                return [e.package, *helpers]
            if e.kind == "core" and "retroarch" in available:
                return ["retroarch", e.package]
    return []


def flatpak_for(system: System) -> str:
    """Application Flathub à installer si les dépôts n'ont rien pour cette console."""
    if not program_path("flatpak"):
        return ""
    return next((e.target for e in system.engines if e.kind == "flatpak"), "")


def appimage_for(system: System) -> Engine | None:
    return next((e for e in system.engines if e.kind == "appimage"), None)


def install_command(system: System, available: set[str]) -> list[str]:
    packages = packages_for(system, available)
    app = flatpak_for(system)
    if not packages and app:
        # Installation dans le compte de l'utilisateur : aucun mot de passe.
        return ["sh", "-c", 'flatpak remote-add --user --if-not-exists flathub "$1" && '
                'exec flatpak install --user -y --noninteractive flathub "$2"',
                "sh", FLATHUB, app]
    image = appimage_for(system)
    if not packages and image:
        return [sys.executable, str(Path(__file__).with_name("fetch.py")),
                image.source, image.pattern, str(appimage_path(image))]
    if not packages:
        raise LaunchError(f"Aucun moteur pour {system.name} dans les dépôts de ce PC.")
    return ["pkexec", "apt-get", "install", "-y", *packages]


def ps3_firmware() -> Path | None:
    """Le logiciel système de la PS3 copié par l'utilisateur, PS3UPDAT.PUP."""
    if not BIOS_DIR.is_dir():
        return None
    return next((p for p in sorted(BIOS_DIR.iterdir()) if p.name.upper() == "PS3UPDAT.PUP"), None)


def _ps3_ready() -> bool:
    return (RPCS3 / "dev_flash/vsh/etc/version.txt").exists()


def missing_bios(system: System, engine: Engine | None) -> bool:
    if engine and engine.target == "rpcs3":
        return not (_ps3_ready() or ps3_firmware())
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


def _cached(source: Path, needed: int, build) -> Path:
    """Dossier du cache contenant `source` préparé par `build(dossier)`.

    Un seul jeu est gardé : relancer le même est immédiat, un autre le remplace.
    """
    stat = source.stat()
    stamp = f"{source}\n{stat.st_size}\n{stat.st_mtime_ns}"
    ready, work = CACHE / "jeu", CACHE / "en-cours"
    mark = ready / ".source"
    if mark.exists() and mark.read_text() == stamp:
        return ready
    for folder in (ready, work):
        if folder.exists():
            shutil.rmtree(folder)
    work.mkdir(parents=True)
    if shutil.disk_usage(work).free < needed + 200_000_000:
        raise LaunchError(f"Pas assez de place : il faut {needed // 1_000_000 + 200} Mo "
                          f"libres dans {CACHE}.")
    build(work)
    (work / ".source").write_text(stamp)
    work.rename(ready)
    return ready


def unzipped(system: System, path: Path) -> Path:
    """Extrait le jeu d'un .zip dans le cache."""
    if path.suffix.lower() != ".zip":
        return path
    try:
        with zipfile.ZipFile(path) as z:
            info = next((i for i in z.infolist()
                         if Path(i.filename).suffix.lower().lstrip(".") in system.exts + system.folder_exts), None)
            if not info:
                raise LaunchError("Ce .zip ne contient aucun jeu reconnu.")
            name = Path(info.filename).name
            if name.lower().endswith((".gdi", ".cue")):     # le disque a plusieurs fichiers
                folder_in = Path(info.filename).parent
                parts = [i for i in z.infolist()
                         if not i.is_dir() and Path(i.filename).parent == folder_in]
            else:
                parts = [info]

            def build(folder: Path):
                for part in parts:
                    with z.open(part) as src, open(folder / Path(part.filename).name, "wb") as dst:
                        shutil.copyfileobj(src, dst)
            return _cached(path, sum(p.file_size for p in parts), build) / name
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as e:
        raise LaunchError(f"Impossible d'ouvrir ce .zip : {e}") from e


def pick_disc(path: Path, number: int = 0) -> Path:
    """Disque choisi dans un .m3u, compté à partir de 0. Un autre fichier est rendu tel quel."""
    if path.suffix.lower() == ".m3u":
        files = m3u_files(path)
        if not 0 <= number < len(files) or not files[number].exists():
            raise LaunchError(f"Le disque {number + 1} indiqué dans {path.name} est introuvable.")
        path = files[number]
    return path


def disc_count(system: System, engine: Engine | None, path: str) -> int:
    """Nombre de disques que BernEMU sait changer lui-même, sinon 1."""
    if not engine or engine.target != "pcsxr" or not path.lower().endswith(".m3u"):
        return 1
    try:
        return max(1, len(m3u_files(Path(path))))
    except OSError:
        return 1


def sessions() -> discs.Sessions:
    return discs.Sessions(DATA / "disques.json", HOME / ".pcsxr/sstates")


def disc_image(path: Path) -> Path:
    """Image lisible par pcsxr : un .chd est converti en .cue."""
    if path.suffix.lower() != ".chd":
        return path

    def build(folder: Path):
        run = subprocess.run(
            [program_path("chdman"), "extractcd", "-i", str(path),
             "-o", str(folder / "disque.cue"), "-ob", str(folder / "disque.bin")],
            capture_output=True, text=True, errors="replace")
        if run.returncode:
            raise LaunchError(f"Impossible de convertir {path.name}.\n{run.stderr[-300:]}")
    try:
        with open(path, "rb") as f:         # taille décompressée, dans l'en-tête CHD v5
            head = f.read(40)
        size = int.from_bytes(head[32:40], "big") if head[:8] == b"MComprHD" else 0
        return _cached(path, size, build) / "disque.cue"
    except OSError as e:
        raise LaunchError(f"Impossible de lire {path.name} : {e}") from e


def prepare_pcsxr() -> None:
    """Crée la configuration de pcsxr, sans laquelle il refuse de démarrer sans menu.

    Une configuration existante est gardée. Seul le BIOS simulé (HLE) est remplacé
    si l'utilisateur a ajouté le vrai dans le dossier BIOS de BernEMU.
    """
    base = HOME / ".pcsxr"
    cfg = base / "pcsxr.cfg"
    BIOS_DIR.mkdir(parents=True, exist_ok=True)
    # scph1001.bin, SCPH1001.BIN… : un vrai BIOS PS1 pèse exactement 512 Ko.
    found = sorted(p.name for p in BIOS_DIR.iterdir()
                   if re.fullmatch(r"scph.*\.bin", p.name, re.I) and p.stat().st_size == 524288)
    bios = next((n for n in found if re.search("5501|7001|1001", n)), found[0] if found else "HLE")
    video = base / "plugins/dfxvideo.cfg"
    if not video.exists():
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_text("ResX = 640\nResY = 480\nNoStretch = 0\nDithering = 0\nFullScreen = 1\n"
                         "ShowFPS = 0\nMaintain43 = 1\nUseFrameLimit = 1\nUseFrameSkip = 0\n"
                         "FPSDetection = 2\nFrameRate = 600.0\nCfgFixes = 0\nUseFixes = 0\n")
    if cfg.exists():
        text = cfg.read_text(errors="replace")
        if re.search(r"^Gpu = \S", text, re.M):
            if bios != "HLE" and re.search(r"^Bios = HLE$", text, re.M):
                text = re.sub(r"^Bios = .*$", f"Bios = {bios}", text, flags=re.M)
                text = re.sub(r"^BiosDir = .*$", lambda _: f"BiosDir = {BIOS_DIR}/", text, flags=re.M)
                cfg.write_text(text)
            return
    (base / "memcards").mkdir(parents=True, exist_ok=True)
    values = {
        "Bios": bios, "Gpu": "libDFXVideo.so", "Spu": "libDFSound.so",
        "Cdr": "libDFCdrom.so", "Sio1": "libBladeSio1.so", "Net": "Disabled",
        "Pad1": "libDFInput.so", "Pad2": "libDFInput.so",
        "Mcd1": base / "memcards/card1.mcd", "Mcd2": base / "memcards/card2.mcd",
        "BiosDir": f"{BIOS_DIR}/", "PluginsDir": f"{base}/plugins/", "IsoImgDir": "",
        "PsxAuto": 1,           # détecte la région du jeu
    }
    cfg.write_text("".join(f"{k} = {v}\n" for k, v in values.items()))


def prepare_rpcs3(program: str) -> None:
    """Règle RPCS3 au premier lancement et y installe le logiciel système de la PS3.

    Des réglages existants ne sont jamais modifiés.
    """
    gui = RPCS3 / "GuiConfigs/CurrentSettings.ini"
    if not gui.exists():
        gui.parent.mkdir(parents=True, exist_ok=True)
        # Comme pour les autres consoles, Échap quitte le jeu.
        gui.write_text("[Shortcuts]\ngame_window_stop=Esc\n"
                       "game_window_exit_fullscreen=Shift+Esc\n")
    if _ps3_ready():
        return
    try:
        subprocess.run([program, "--headless", "--installfw", str(ps3_firmware())],
                       capture_output=True, timeout=900)
    except subprocess.TimeoutExpired as e:
        raise LaunchError("L'installation du logiciel système de la PS3 est trop longue.") from e
    if not _ps3_ready():        # RPCS3 vérifie lui-même le fichier, mais finit sans erreur
        raise LaunchError("Le logiciel système de la PS3 n'a pas pu être installé. "
                          "Télécharge de nouveau PS3UPDAT.PUP, il est peut-être incomplet.")


# Clavier de Flycast : ses touches d'origine (codes USB), et Échap pour quitter.
FLYCAST_KEYS = {
    27: "btn_a", 6: "btn_b", 22: "btn_x", 7: "btn_y", 40: "btn_start",
    82: "btn_dpad1_up", 81: "btn_dpad1_down", 80: "btn_dpad1_left", 79: "btn_dpad1_right",
    12: "btn_analog_up", 14: "btn_analog_down", 13: "btn_analog_left", 15: "btn_analog_right",
    9: "btn_trigger_left", 25: "btn_trigger_right", 4: "btn_d",
    43: "btn_menu", 44: "btn_fforward", 69: "btn_screenshot", 41: "btn_escape",
}


def prepare_flycast() -> None:
    """Ajoute Échap au clavier de Flycast. Des réglages existants sont gardés."""
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "flycast/mappings"
    folder.mkdir(parents=True, exist_ok=True)
    binds = "".join(f"bind{i} = {code}:{key}\n" for i, (code, key) in enumerate(FLYCAST_KEYS.items()))
    # Le nom du fichier suit la langue du bureau.
    for name in ("Keyboard", "Clavier"):
        target = folder / f"SDL_{name}.cfg"
        if not target.exists():
            target.write_text(f"[digital]\n{binds}\n[emulator]\nmapping_name = {name}\nversion = 3\n")


def launch_command(system: System, rom: str, disc: int = 0, resume: bool = False) -> list[str]:
    """Commande qui lance le jeu. `disc` et `resume` servent aux jeux PS1 sur plusieurs disques."""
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
    if engine.kind == "appimage":
        program = str(appimage_path(engine))
        if engine.target == "rpcs3":
            gamepads.write_rpcs3_pad(gamepads.connected(),
                                     RPCS3 / "input_configs/global/Default.yml")
            prepare_rpcs3(program)
        elif engine.target == "flycast":
            path = pick_disc(unzipped(system, path))
            prepare_flycast()
        return [program, *(a.format(rom=path) for a in engine.args)]
    if engine.unzip:
        path = unzipped(system, path)
    pads = []
    if engine.target == "mednafen":
        home = Path(os.environ.get("MEDNAFEN_HOME") or HOME / ".mednafen")
        pads = gamepads.mednafen_args(gamepads.connected(), home / "mednafen.cfg")
    elif engine.target == "mupen64plus":
        pads = gamepads.mupen_args(gamepads.connected())
    elif engine.target == "pcsxr":
        prepare_pcsxr()
        gamepads.write_pcsxr_pad(gamepads.connected(), HOME / ".pcsxr/plugins/dfinput.cfg")
        several = disc_count(system, engine, rom) > 1
        path = disc_image(pick_disc(path, disc))
        if several and not sessions().start(rom, disc, path, resume):
            raise LaunchError("La partie n'a pas pu être reprise sur ce disque. "
                              "Démarre le disque, puis recharge ta sauvegarde dans le jeu.")
        if several and resume:
            pads = discs.RESUME_ARGS
    values = {"rom": str(path), "dir": str(path.parent),
              "parent": str(path.parent.parent), "stem": path.stem}
    if engine.kind == "flatpak":
        # Le bac à sable ne voit que le dossier du jeu, en lecture seule.
        return [program_path("flatpak"), "run", f"--filesystem={path.parent}:ro",
                engine.target, *(a.format(**values) for a in engine.args)]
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
