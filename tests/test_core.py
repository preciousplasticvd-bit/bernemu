import zipfile

import pytest

from bernemu import engines
from bernemu.library import Library
from bernemu.scanner import clean_title, scan
from bernemu.systems import BY_ID, SYSTEMS


def put(root, rel, data=b"x"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def found(root):
    r = scan(root)
    return {p.split("/")[-1]: s for p, _t, s in r.games}, [u.split("/")[-1] for u in r.unknown]


GENESIS = bytes(0x100) + b"SEGA MEGA DRIVE "


def test_scan(tmp_path):
    put(tmp_path, "a.nes"); put(tmp_path, "b.SFC"); put(tmp_path, "c.z64"); put(tmp_path, "d.pce")
    put(tmp_path, "sonic.md", GENESIS)
    put(tmp_path, "README.md", b"# notes")
    put(tmp_path, "PS1/jeu.cue", b'FILE "jeu.bin" BINARY\n')
    put(tmp_path, "PS1/jeu.bin")
    put(tmp_path, "Neo-Geo/kof98.zip"); put(tmp_path, "Neo-Geo/neogeo.zip")
    put(tmp_path, "MAME/pacman.zip")
    put(tmp_path, "vrac/mystere.iso")
    put(tmp_path, "vrac/pspgame.iso", bytes(16 * 2048 + 8) + b"PSP GAME")
    put(tmp_path, "vrac/raw.cue", b'FILE "raw.img" BINARY\n')
    put(tmp_path, "vrac/raw.img", bytes(16 * 2352 + 32) + b"PLAYSTATION     ")
    put(tmp_path, ".cache/z.nes")
    with zipfile.ZipFile(tmp_path / "zelda.zip", "w") as z:
        z.writestr("zelda.nes", "x")
    games, unknown = found(tmp_path)
    assert games == {
        "a.nes": "nes", "b.SFC": "snes", "c.z64": "n64", "d.pce": "pce", "sonic.md": "genesis",
        "jeu.cue": "psx", "kof98.zip": "neogeo", "pacman.zip": "arcade",
        "pspgame.iso": "psp", "raw.cue": "psx", "zelda.zip": "nes"}
    assert unknown == ["mystere.iso"]


def test_m3u_hides_discs(tmp_path):
    put(tmp_path, "psx/ff.m3u", b"ff1.chd\nff2.chd\n")
    put(tmp_path, "psx/ff1.chd"); put(tmp_path, "psx/ff2.chd")
    assert found(tmp_path)[0] == {"ff.m3u": "psx"}


def test_clean_title(tmp_path):
    assert clean_title(tmp_path / "Mon_Jeu (USA) (Rev 1) [!].nes") == "Mon Jeu"


def test_library(tmp_path):
    lib = Library(tmp_path / "x" / "lib.db")
    rom = put(tmp_path, "a.nes")
    assert lib.add([(str(rom), "Élan", "nes"), ("/absent.sfc", "Autre", "snes")]) == 2
    assert lib.add([(str(rom), "Élan", "nes")]) == 0
    assert [g["title"] for g in lib.games(search="élan")] == ["Élan"]
    assert [g["missing"] for g in lib.games("snes")] == [True]
    lib.toggle_favorite(1)
    assert lib.games()[0]["title"] == "Élan"
    lib.remove(1)
    assert rom.exists() and lib.counts() == {"snes": 1}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Faux PC : dossiers temporaires et moteurs contrôlés."""
    monkeypatch.setattr(engines, "DATA", tmp_path / "data")
    monkeypatch.setattr(engines, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(engines, "BIOS_DIR", tmp_path / "data/bios")
    monkeypatch.setattr(engines, "CORE_DIRS", [tmp_path / "cores"])
    bins = set()
    monkeypatch.setattr(engines, "program_path", lambda n: f"/usr/games/{n}" if n in bins else None)
    return tmp_path, bins


def test_launch(pc):
    root, bins = pc
    rom = put(root, "mon jeu.nes")
    nes = BY_ID["nes"]
    with pytest.raises(engines.LaunchError):
        engines.launch_command(nes, str(rom))
    put(root, "cores/nestopia_libretro.so"); bins.add("retroarch")
    cmd = engines.launch_command(nes, str(rom))
    assert cmd[-3:] == ["-L", str(root / "cores/nestopia_libretro.so"), str(rom)]
    cfg = root / "config/retroarch.cfg"
    cfg.write_text(cfg.read_text() + 'reglage = "perso"\n')
    engines.launch_command(nes, str(rom))
    assert "perso" in cfg.read_text()


def test_bios_and_program(pc):
    root, bins = pc
    rom = put(root, "j.cue")
    psx = BY_ID["psx"]
    bins.add("retroarch"); put(root, "cores/mednafen_psx_libretro.so")
    with pytest.raises(engines.LaunchError, match="BIOS"):
        engines.launch_command(psx, str(rom))
    put(root, "data/bios/scph5501.bin")
    assert engines.launch_command(psx, str(rom))
    bins.add("mame")
    assert engines.launch_command(BY_ID["arcade"], str(put(root, "roms/pacman.zip"))) == [
        "/usr/games/mame", "-rompath", str(root / "roms"), "-skip_gameinfo", "pacman"]


def test_packages():
    pce = BY_ID["pce"]
    assert engines.packages_for(pce, {"retroarch", "mednafen"}) == ["mednafen"]
    assert engines.packages_for(BY_ID["nes"], {"libretro-nestopia"}) == []
    assert engines.packages_for(BY_ID["dreamcast"], {"retroarch"}) == []


def test_controllers(tmp_path):
    p = put(tmp_path, "devices", b'N: Name="Clavier"\nH: Handlers=kbd event0\n\n'
            b'N: Name="Xbox Pad"\nH: Handlers=event5 js0 \n')
    assert engines.controllers(p) == ["Xbox Pad"]


def test_catalogue():
    exts = [e for s in SYSTEMS for e in s.exts]
    assert len(exts) == len(set(exts))
    folders = [f for s in SYSTEMS for f in s.folders]
    assert len(folders) == len(set(folders))


def test_gamepad_database():
    """La manette de référence (081f:e401) doit rester dans la base fournie."""
    from pathlib import Path
    db = Path(engines.__file__).parent / "data/gamecontrollerdb.txt"
    assert "030000001f08000001e4000010010000," in db.read_text()
