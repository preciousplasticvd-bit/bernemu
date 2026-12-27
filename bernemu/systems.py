"""Catalogue des consoles : extensions, noms de dossiers et moteurs d'émulation.

Un « moteur » est soit un cœur RetroArch (kind="core"), soit un programme
autonome (kind="program"), tous deux fournis par les dépôts Debian/MX. Pour ce que
Debian ne fournit pas : une application Flathub (kind="flatpak"), ou le fichier
AppImage que les développeurs publient eux-mêmes sur GitHub (kind="appimage").
Les moteurs sont listés par ordre de préférence.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Engine:
    kind: str                     # "core", "program", "flatpak" ou "appimage"
    target: str                   # nom du .so (sans _libretro.so), exécutable ou identifiant Flathub
    package: str = ""             # paquet Debian ; vide = non fourni par Debian
    args: tuple[str, ...] = ()    # pour un programme : {rom}, {dir}, {parent}, {stem}
    source: str = ""              # AppImage : dépôt GitHub des développeurs
    pattern: str = ""             # AppImage : motif du nom du fichier à prendre
    megabytes: int = 0            # AppImage : taille approximative à annoncer
    unzip: bool = False           # le programme ne sait pas ouvrir un .zip
    helpers: tuple[tuple[str, str], ...] = ()  # (exécutable, paquet) indispensables


@dataclass(frozen=True)
class Bios:
    names: tuple[str, ...]        # l'un de ces fichiers suffit
    note: str
    url: str = ""                 # page officielle où l'obtenir


@dataclass(frozen=True)
class System:
    id: str
    name: str
    engines: tuple[Engine, ...]
    exts: tuple[str, ...] = ()        # extensions propres à cette console
    folder_exts: tuple[str, ...] = () # extensions acceptées si le dossier la nomme
    folders: tuple[str, ...] = ()     # noms de dossiers reconnus (normalisés)
    bios: Bios | None = None
    note: str = ""


DISC = ("cue", "chd", "iso", "m3u", "pbp", "ccd")
_MAME = Engine("program", "mame", "mame",
               ("-rompath", "{dir};{parent}", "-skip_gameinfo", "{stem}"))

SYSTEMS: tuple[System, ...] = (
    System("nes", "Nintendo NES", (Engine("core", "nestopia", "libretro-nestopia"),
                                   Engine("core", "fceumm")),
           ("nes", "unf", "unif"), (), ("nes", "famicom", "nintendo", "nintendoentertainmentsystem")),
    System("snes", "Super Nintendo", (Engine("core", "snes9x", "libretro-snes9x"),
                                      Engine("core", "bsnes_mercury_balanced",
                                             "libretro-bsnes-mercury-balanced")),
           ("sfc", "smc", "fig", "swc"), ("bin",), ("snes", "superfamicom", "supernintendo", "sfc",
            "supernintendoentertainmentsystem", "supernes")),
    System("genesis", "Sega Genesis / Mega Drive",
           (Engine("core", "genesis_plus_gx", "libretro-genesisplusgx"),
            Engine("core", "picodrive")),
           ("gen", "smd", "68k"), ("bin", "md"),
           ("genesis", "megadrive", "segagenesis", "segamegadrive", "md",
            "megadrivegenesis", "genesismegadrive")),
    System("gb", "Game Boy", (Engine("core", "gambatte", "libretro-gambatte"),
                              Engine("core", "mgba", "libretro-mgba")),
           ("gb",), (), ("gb", "gameboy")),
    System("gbc", "Game Boy Color", (Engine("core", "gambatte", "libretro-gambatte"),
                                     Engine("core", "mgba", "libretro-mgba")),
           ("gbc",), (), ("gbc", "gameboycolor")),
    System("gba", "Game Boy Advance", (Engine("core", "mgba", "libretro-mgba"),),
           ("gba",), (), ("gba", "gameboyadvance")),
    System("pce", "TurboGrafx-16 / PC Engine",
           (Engine("core", "mednafen_pce_fast", "libretro-beetle-pce-fast"),
            Engine("core", "mednafen_pce"),
            Engine("program", "mednafen", "mednafen",
                   ("-video.fs", "1", "-pce.stretch", "aspect", "-sound.driver", "sdl",
                    "-sound.device", "default", "{rom}"))),
           ("pce", "sgx"), DISC,
           ("pce", "pcengine", "turbografx", "turbografx16", "tg16", "tgfx16",
            "pcengineturbografx16", "turbografx16pcengine")),
    System("n64", "Nintendo 64",
           (Engine("core", "mupen64plus_next"), Engine("core", "parallel_n64"),
            Engine("program", "mupen64plus", "mupen64plus-ui-console",
                   ("--fullscreen", "{rom}"), unzip=True)),
           ("n64", "z64", "v64"), ("bin",), ("n64", "nintendo64")),
    System("psx", "PlayStation 1",
           (Engine("core", "mednafen_psx", "libretro-beetle-psx"),
            Engine("core", "mednafen_psx_hw"), Engine("core", "pcsx_rearmed"),
            Engine("program", "pcsxr", "pcsxr", ("-nogui", "-cdfile", "{rom}"),
                   helpers=(("chdman", "mame-tools"),))),
           (), DISC, ("psx", "ps1", "playstation", "playstation1", "psone", "sonyplaystation"),
           Bios(("scph5500.bin", "scph5501.bin", "scph5502.bin"),
                "Copie le BIOS de ta console (scph5501.bin pour l'Amérique du Nord).")),
    System("ps3", "PlayStation 3",
           (Engine("appimage", "rpcs3", "", ("--no-gui", "--fullscreen", "{rom}"),
                   source="RPCS3/rpcs3-binaries-linux", pattern="*_linux64.AppImage",
                   megabytes=85),),
           (), ("iso",), ("ps3", "playstation3", "sonyplaystation3"),
           Bios(("PS3UPDAT.PUP",),
                "Télécharge le logiciel système de la PS3 (PS3UPDAT.PUP) sur le site de "
                "PlayStation, puis copie-le dans le dossier.",
                "https://www.playstation.com/en-us/support/hardware/ps3/system-software/")),
    System("xbox360", "Xbox 360",
           (Engine("appimage", "xenia", "", ("--fullscreen=true", "--discord=false", "{rom}"),
                   source="xenia-canary/xenia-canary", pattern="xenia_canary_linux.AppImage",
                   megabytes=20),),
           (), ("iso", "zar"), ("xbox360", "x360", "microsoftxbox360"), None,
           "Cet émulateur est encore expérimental : certains jeux ne marcheront pas."),
    System("psp", "PlayStation Portable",
           (Engine("core", "ppsspp"), Engine("flatpak", "org.ppsspp.PPSSPP", "",
                                             ("--fullscreen", "--escape-exit", "{rom}"), unzip=True)),
           ("cso",), ("iso", "pbp", "chd"), ("psp", "playstationportable", "sonypsp")),
    System("dreamcast", "Sega Dreamcast",
           (Engine("core", "flycast"), Engine("program", "flycast", "flycast", ("{rom}",)),
            Engine("appimage", "flycast", "", ("-config", "window:fullscreen=yes", "{rom}"),
                   source="flyinghead/flycast", pattern="flycast-x86_64-*.AppImage",
                   megabytes=20, unzip=True)),
           ("gdi", "cdi"), ("chd", "cue", "m3u"), ("dreamcast", "dc", "segadreamcast")),
    System("neogeo", "Neo Geo", (Engine("core", "fbneo"), _MAME),
           (), ("zip", "7z"), ("neogeo", "neogeoaes", "neogeomvs"),
           None, "Le fichier neogeo.zip doit être dans le même dossier que les jeux."),
    System("arcade", "Arcade (MAME)", (_MAME, Engine("core", "mame"),
                                       Engine("core", "fbneo"),
                                       Engine("core", "mame2003_plus")),
           (), ("zip", "7z", "chd"), ("arcade", "mame", "fbneo", "fba", "cps1", "cps2", "cps3"),
           None, "La version des ROMs doit correspondre à celle de MAME."),
)

BY_ID = {s.id: s for s in SYSTEMS}
BY_EXT = {e: s.id for s in SYSTEMS for e in s.exts}
BY_FOLDER = {f: s.id for s in SYSTEMS for f in s.folders}
# Marques placées devant le nom de la console : « SNK - NEO GEO ».
MAKERS = ("snk", "sega", "nintendo", "sony", "nec", "bandai", "microsoft")
# Romsets d'arcade : le .zip EST le jeu, on ne regarde pas dedans.
ROMSET_SYSTEMS = {"arcade", "neogeo"}
ALL_EXTS = {e for s in SYSTEMS for e in s.exts + s.folder_exts} | {"zip", "rar"}
