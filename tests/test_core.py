import hashlib
import io
import os
import struct
import zipfile

import pytest

from bernemu import discs, engines, fetch, gamepads
from bernemu.library import Library
from bernemu.scanner import clean_title, name_system, scan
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


@pytest.mark.parametrize("name, system", [
    ("SNK - NEO GEO", "neogeo"), ("Neo Geo", "neogeo"), ("Sony PlayStation", "psx"),
    ("Sony - PlayStation Portable", "psp"), ("Nintendo - Game Boy", "gb"),
    ("Nintendo - Nintendo Entertainment System", "nes"), ("Nintendo", "nes"),
    ("Nintendo - Super Nintendo Entertainment System", "snes"),
    ("Sega - Mega Drive - Genesis", "genesis"), ("NEC - PC Engine - TurboGrafx 16", "pce"),
    ("Sega - Dreamcast (USA)", "dreamcast"), ("Nintendo - Nintendo 64", "n64"),
    ("Mes jeux", None), ("Sega", None), ("SNK", None), ("ROMs", None)])
def test_folder_names(name, system):
    assert name_system(name) == system


def test_archive_of_archives(tmp_path):
    for name, inner in (("tout.zip", "kof95.zip"), ("kof95.zip", "084-p1.p1")):
        put(tmp_path, "SNK - NEO GEO/" + name)
        with zipfile.ZipFile(tmp_path / "SNK - NEO GEO" / name, "w") as z:
            z.writestr(inner, "x")
    # Le dossier importé directement est reconnu aussi.
    assert found(tmp_path / "SNK - NEO GEO") == ({"kof95.zip": "neogeo"}, ["tout.zip"])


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
    assert lib.add([("/absent.sfc", "Vrai titre", "snes")]) == 0
    assert [g["title"] for g in lib.games("snes")] == ["Vrai titre"]
    assert [g["title"] for g in lib.games(search="élan")] == ["Élan"]
    assert [g["missing"] for g in lib.games("snes")] == [True]
    lib.forget(["/absent.sfc"])
    assert lib.counts() == {"nes": 1}
    lib.add([("/absent.sfc", "Autre", "snes")])
    lib.toggle_favorite(1)
    assert lib.games()[0]["title"] == "Élan"
    lib.remove(1)
    assert rom.exists() and lib.counts() == {"snes": 1}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Faux PC : dossiers temporaires et moteurs contrôlés."""
    monkeypatch.setattr(engines, "DATA", tmp_path / "data")
    monkeypatch.setattr(engines, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(engines, "CACHE", tmp_path / "cache")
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


def test_turbografx(pc):
    root, bins = pc
    bins.add("mednafen")
    rom = str(put(root, "pce/jeu.pce"))
    command = engines.launch_command(BY_ID["pce"], rom)
    options = dict(zip(command[-9:-1:2], command[-8:-1:2]))
    assert options == {"-video.fs": "1", "-pce.stretch": "aspect",
                       "-sound.driver": "sdl", "-sound.device": "default"}
    assert command[-1] == rom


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
        "/usr/games/mame", "-rompath", f"{root / 'roms'};{root}", "-skip_gameinfo", "pacman"]


def test_zip_extracted_for_n64(pc):
    root, bins = pc
    bins.add("mupen64plus")
    n64 = BY_ID["n64"]
    for name in ("un", "deux"):
        with zipfile.ZipFile(root / f"{name}.zip", "w") as z:
            z.writestr("lisez.txt", "x")
            z.writestr(f"dossier/{name}.z64", name)
        rom = engines.Path(engines.launch_command(n64, str(root / f"{name}.zip"))[-1])
        assert rom.read_text() == name
    assert sorted(p.name for p in rom.parent.iterdir()) == [".source", "deux.z64"]
    put(root, "faux.zip")
    with pytest.raises(engines.LaunchError, match="zip"):
        engines.launch_command(n64, str(root / "faux.zip"))
    plain = put(root, "a.z64")
    assert engines.launch_command(n64, str(plain))[-1] == str(plain)


def test_pcsxr(pc, monkeypatch):
    root, bins = pc
    monkeypatch.setattr(engines, "HOME", root / "home")
    psx = BY_ID["psx"]
    bins.add("pcsxr")
    assert engines.ready_engine(psx) is None        # chdman manque
    bins.add("chdman")
    calls = []

    def chdman(cmd, **_):
        calls.append(cmd)
        engines.Path(cmd[cmd.index("-o") + 1]).write_text("cue")
        return engines.subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(engines.subprocess, "run", chdman)
    put(root, "PS1/ff (Disc 1).chd"); put(root, "PS1/ff (Disc 2).chd")
    m3u = put(root, "PS1/ff.m3u", b"ff (Disc 1).chd\r\nff (Disc 2).chd\r\n")
    for _ in range(2):
        cmd = engines.launch_command(psx, str(m3u))
    assert cmd == ["/usr/games/pcsxr", "-nogui", "-cdfile", str(root / "cache/jeu/disque.cue")]
    assert len(calls) == 1 and str(root / "PS1/ff (Disc 1).chd") in calls[0]
    cfg = root / "home/.pcsxr/pcsxr.cfg"
    assert "Bios = HLE\n" in cfg.read_text()
    # Un vrai BIOS ajouté plus tard est utilisé ; les autres réglages restent.
    cfg.write_text(cfg.read_text().replace("libDFXVideo", "libpeopsxgl"))
    put(root, "data/bios/SCPH1001.BIN", bytes(524288))
    engines.launch_command(psx, str(m3u))
    assert "Bios = SCPH1001.BIN\n" in cfg.read_text() and "libpeopsxgl" in cfg.read_text()
    m3u.write_text("absent.chd")
    with pytest.raises(engines.LaunchError, match="introuvable"):
        engines.launch_command(psx, str(m3u))


def disc(label, boot):
    """Petite image PS1 : un volume, SYSTEM.CNF et rien d'autre."""
    data = bytearray(2048 * 20)
    data[2048 * 16:2048 * 16 + 6] = b"\1CD001"
    data[2048 * 16 + 40:2048 * 16 + 72] = label.ljust(32).encode()
    struct.pack_into("<I", data, 2048 * 16 + 158, 18)
    name = b"SYSTEM.CNF;1"
    entry = bytearray(33) + name + b"\0"
    entry[0], entry[32] = len(entry), len(name)
    struct.pack_into("<I", entry, 2, 19)
    data[2048 * 18:2048 * 18 + len(entry)] = entry
    cnf = f"BOOT = cdrom:\\{boot};1\r\nTCB = 4\r\n".encode()
    data[2048 * 19:2048 * 19 + len(cnf)] = cnf
    return bytes(data)


def test_disc_change(pc, monkeypatch):
    root, bins = pc
    monkeypatch.setattr(engines, "HOME", root / "home")
    bins.update(("pcsxr", "chdman"))
    psx = BY_ID["psx"]
    put(root, "psx/ff1.iso", disc("FF7 DISC", "SCUS_941.63"))
    raw = b"".join(b"\0" + b"\xff" * 10 + b"\0\0\2\0\2" + bytes(8) + s + bytes(280) for s in
                   (lambda d: [d[i:i + 2048] for i in range(0, len(d), 2048)])(disc("", "SCUS_941.64")))
    put(root, "psx/ff2.bin", raw)
    put(root, "psx/ff2.cue", b'FILE "ff2.bin" BINARY\n  TRACK 01 MODE2/2352\n')
    game = str(put(root, "psx/ff.m3u", b"ff1.iso\nff2.cue\n"))
    assert engines.disc_count(psx, engines.ready_engine(psx), game) == 2
    assert discs.state_name(root / "psx/ff1.iso") == "FF7-SCUS94163.010"
    assert discs.state_name(root / "psx/ff2.cue") == "SCUS94164-SCUS94164.010"

    memory = engines.sessions()
    assert "-load" not in engines.launch_command(psx, game)
    assert memory.saved_state(game) is None             # pas encore quitté avec Échap
    with pytest.raises(engines.LaunchError, match="reprise"):
        engines.launch_command(psx, game, 1, True)
    first = put(root, "home/.pcsxr/sstates/FF7-SCUS94163.010", b"partie")
    assert memory.saved_state(game) == (first, 0)
    cmd = engines.launch_command(psx, game, 1, True)
    assert cmd == ["/usr/games/pcsxr", "-load", "11", "-nogui", "-cdfile", str(root / "psx/ff2.cue")]
    second = first.with_name("SCUS94164-SCUS94164.010")
    assert second.read_bytes() == b"partie" and memory.last_disc(game) == 1
    # Arrêt sans Échap : on peut réessayer, et le disque doit encore être changé.
    os.utime(second, (1, 1))
    assert memory.saved_state(game) == (second, 0)
    os.utime(second)
    assert memory.saved_state(game) == (second, 1)
    # Une partie recommencée à zéro oublie l'ancienne.
    os.utime(second, (1, 1))
    engines.launch_command(psx, game, 1)
    assert memory.saved_state(game) is None
    with pytest.raises(engines.LaunchError, match="disque 3"):
        engines.launch_command(psx, game, 2)


def test_psp_flatpak(pc, monkeypatch):
    root, bins = pc
    monkeypatch.setattr(engines, "FLATPAK_DIRS", [root / "apps"])
    psp = BY_ID["psp"]
    assert engines.flatpak_for(psp) == ""
    with pytest.raises(engines.LaunchError):
        engines.install_command(psp, set())
    bins.add("flatpak")
    assert engines.install_command(psp, set())[-1] == "org.ppsspp.PPSSPP"
    assert engines.ready_engine(psp) is None
    (root / "apps/org.ppsspp.PPSSPP").mkdir(parents=True)
    iso = put(root, "psp/jeu.iso")
    assert engines.launch_command(psp, str(iso)) == [
        "/usr/games/flatpak", "run", f"--filesystem={root / 'psp'}:ro", "org.ppsspp.PPSSPP",
        "--fullscreen", "--escape-exit", str(iso)]
    with zipfile.ZipFile(root / "psp/zip.zip", "w") as z:
        z.writestr("zip.iso", "x")
    assert found(root / "psp")[0] == {"jeu.iso": "psp", "zip.zip": "psp"}
    assert engines.launch_command(psp, str(root / "psp/zip.zip"))[-1].endswith("cache/jeu/zip.iso")


def sfo(title):
    keys, value = b"CATEGORY\0TITLE\0", b"DG\0\0" + title.encode() + b"\0"
    head = struct.pack("<4sIIII", b"\0PSF", 0x101, 52, 52 + len(keys), 2)
    return (head + struct.pack("<HHIII", 0, 0x204, 3, 4, 0)
            + struct.pack("<HHIII", 9, 0x204, len(value) - 4, len(value) - 4, 4) + keys + value)


def test_ps3_scan(tmp_path):
    put(tmp_path, "Jeux/BLUS1/PS3_GAME/PARAM.SFO", sfo("Mon jeu\nPS3"))
    put(tmp_path, "Jeux/BLUS1/PS3_GAME/USRDIR/EBOOT.BIN")
    put(tmp_path, "Jeux/BLUS1/PS3_GAME/USRDIR/data.iso")
    put(tmp_path, "Jeux/NPUB2/PARAM.SFO", b"abime")
    put(tmp_path, "Jeux/NPUB2/USRDIR/EBOOT.BIN")
    put(tmp_path, "divers/disque (USA).iso", b"\0" * 2048 + b"PlayStation3\0\0\0\0")
    put(tmp_path, "PS3/chiffre.iso")
    games = {(os.path.basename(p), t, s) for p, t, s in scan(tmp_path).games}
    assert games == {("BLUS1", "Mon jeu PS3", "ps3"), ("NPUB2", "NPUB2", "ps3"),
                     ("disque (USA).iso", "disque", "ps3"), ("chiffre.iso", "chiffre", "ps3")}


def xiso(name, offset=0):
    disc = bytearray(offset + 40 * 2048)
    disc[offset + 0x10000:offset + 0x1001c] = b"MICROSOFT*XBOX*MEDIA" + struct.pack("<II", 33, 2048)
    disc[offset + 33 * 2048 + 14:offset + 33 * 2048 + 14 + len(name)] = name
    return bytes(disc)


def package(kind, title):
    data = bytearray(0x2000)
    data[:4], data[0x344:0x348] = b"LIVE", kind.to_bytes(4, "big")
    data[0x411:0x411 + 2 * len(title)] = title.encode("utf-16-be")
    return bytes(data)


def test_xbox360(pc, monkeypatch):
    root, _ = pc
    put(root, "jeux/disque (USA).iso", xiso(b"Default.xex"))
    put(root, "jeux/xgd3.iso", xiso(b"default.xex", 0x2080000))
    put(root, "jeux/Xbox 360/ancien.iso", xiso(b"default.xbe"))
    put(root, "jeux/Extrait/default.xex")
    put(root, "jeux/Extrait/media/video.iso")
    put(root, "jeux/GOD/00007000/ABCD", package(0x7000, "Mon jeu"))
    put(root, "jeux/GOD/00007000/ABCD.data/Data0000", package(0x7000, "morceau"))
    put(root, "jeux/GOD/000B0000/MAJ", package(0xB0000, "Mise à jour"))
    put(root, "jeux/LISEZMOI")
    put(root, "jeux/Xbox 360/archive.rar")
    result = scan(root / "jeux")
    assert {(t, s) for _, t, s in result.games} == {
        (t, "xbox360") for t in ("disque", "xgd3", "Extrait", "Mon jeu")}
    assert [os.path.basename(u) for u in result.unknown] == ["ancien.iso", "archive.rar"]
    assert name_system("Microsoft - Xbox 360") == "xbox360"

    monkeypatch.setattr(engines, "APPS", root / "apps")
    monkeypatch.setattr(engines, "RPCS3", root / "rpcs3")
    x360 = BY_ID["xbox360"]
    app = put(root, "apps/xenia.AppImage")
    assert engines.install_command(x360, set())[-3:] == [
        "xenia-canary/xenia-canary", "xenia_canary_linux.AppImage", str(app)]
    app.chmod(0o755)
    assert not engines.missing_bios(x360, engines.ready_engine(x360))
    game = str(root / "jeux/Extrait/default.xex")
    assert engines.launch_command(x360, game) == [
        str(app), "--fullscreen=true", "--discord=false", game]
    assert not (root / "rpcs3").exists()


def test_ps3_launch(pc, monkeypatch):
    root, _ = pc
    monkeypatch.setattr(engines, "APPS", root / "apps")
    monkeypatch.setattr(engines, "RPCS3", root / "rpcs3")
    monkeypatch.setattr(gamepads, "connected", lambda: [])
    ps3 = BY_ID["ps3"]
    app = root / "apps/rpcs3.AppImage"
    assert engines.install_command(ps3, set())[-3:] == [
        "RPCS3/rpcs3-binaries-linux", "*_linux64.AppImage", str(app)]
    iso = put(root, "ps3/jeu.iso")
    # Faux RPCS3 : installe le logiciel système seulement si le fichier est bon.
    put(root, "apps/rpcs3.AppImage", f"""#!/bin/sh
echo "$@" >> {root}/log
grep -q bon "$3" && mkdir -p {root}/rpcs3/dev_flash/vsh/etc && echo 4.93 > {root}/rpcs3/dev_flash/vsh/etc/version.txt
exit 0
""".encode())
    assert engines.ready_engine(ps3) is None        # pas encore exécutable
    app.chmod(0o755)
    engine = engines.ready_engine(ps3)
    assert engine and engines.missing_bios(ps3, engine)
    pup = engines.BIOS_DIR / "ps3updat.pup"
    pup.parent.mkdir(parents=True, exist_ok=True)
    pup.write_text("abime")
    assert not engines.missing_bios(ps3, engine)
    with pytest.raises(engines.LaunchError, match="incomplet"):
        engines.launch_command(ps3, str(iso))
    pup.write_text("bon")
    expected = [str(app), "--no-gui", "--fullscreen", str(iso)]
    assert engines.launch_command(ps3, str(iso)) == expected
    assert "game_window_stop=Esc" in (root / "rpcs3/GuiConfigs/CurrentSettings.ini").read_text()
    pup.unlink()
    assert engines.launch_command(ps3, str(iso)) == expected
    assert (root / "log").read_text().count("--installfw") == 2


def test_dreamcast(pc, monkeypatch):
    root, _ = pc
    monkeypatch.setattr(engines, "APPS", root / "apps")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(root / "config"))
    gdi = b'2\r\n1 0 4 2352 "piste 01.bin" 0\r\n2 450 0 2352 piste02.raw 0\r\n'
    put(root, "dc/Jeu/jeu.gdi", gdi)
    put(root, "dc/Jeu/piste 01.bin"); put(root, "dc/Jeu/piste02.raw")
    disc = put(root, "dc/Dreamcast/d1.chd")
    m3u = put(root, "dc/Dreamcast/Deux.m3u", b"d1.chd\n")
    archive = root / "dc/zip.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("X/x.gdi", gdi); z.writestr("X/piste 01.bin", "un"); z.writestr("X/piste02.raw", "deux")
    games, unknown = found(root / "dc")
    assert games == {"jeu.gdi": "dreamcast", "Deux.m3u": "dreamcast", "zip.zip": "dreamcast"}
    assert unknown == []

    dc = BY_ID["dreamcast"]
    app = put(root, "apps/flycast.AppImage")
    assert engines.install_command(dc, set())[-3:] == [
        "flyinghead/flycast", "flycast-x86_64-*.AppImage", str(app)]
    app.chmod(0o755)
    assert engines.launch_command(dc, str(m3u)) == [
        str(app), "-config", "window:fullscreen=yes", str(disc)]
    out = engines.launch_command(dc, str(archive))[-1]
    assert out.endswith("/x.gdi") and open(out.replace("x.gdi", "piste02.raw")).read() == "deux"
    keys = root / "config/flycast/mappings/SDL_Clavier.cfg"
    assert "41:btn_escape" in keys.read_text()
    keys.write_text("perso")
    engines.launch_command(dc, str(disc))
    assert keys.read_text() == "perso"


def test_fetch(tmp_path):
    repo, data = "RPCS3/rpcs3-binaries-linux", b"programme"
    base = f"https://github.com/{repo}/releases/download/b1/"
    asset = {"name": "rpcs3_linux64.AppImage", "size": len(data),
             "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
             "browser_download_url": base + "rpcs3_linux64.AppImage"}
    other = dict(asset, name="rpcs3_linux64.AppImage.zsync")
    url, size, digest = fetch.pick({"assets": [other, asset]}, repo, "*_linux64.AppImage")
    target = tmp_path / "apps/rpcs3.AppImage"
    for wrong in (b"programmE", b"prog", data * 2):
        with pytest.raises(fetch.FetchError):
            fetch.download(url, size, digest, target, lambda *a, **k: io.BytesIO(wrong))
        assert list(target.parent.iterdir()) == []
    fetch.download(url, size, digest, target, lambda *a, **k: io.BytesIO(data))
    assert target.read_bytes() == data and os.access(target, os.X_OK)
    for bad in ({"digest": None}, {"browser_download_url": "https://exemple.org/x"}, {"name": "x"}):
        with pytest.raises(fetch.FetchError):
            fetch.pick({"assets": [dict(asset, **bad)]}, repo, "*_linux64.AppImage")


def test_rpcs3_pad(tmp_path):
    source = put(tmp_path, "devices", b'''I: Bus=0003 Vendor=045e Product=028e Version=0110
N: Name="Microsoft X-Box 360 pad"
H: Handlers=event20 js0
B: KEY=7cdb000000000000 0 0 0 0
B: ABS=3003f
''')
    cfg = tmp_path / "input/Default.yml"
    gamepads.write_rpcs3_pad(gamepads.connected(source), cfg)
    assert 'Device: "Microsoft X-Box 360 pad"' in cfg.read_text()
    cfg.write_text("perso")
    gamepads.write_rpcs3_pad(gamepads.connected(source), cfg)
    assert cfg.read_text() == "perso"


def test_packages():
    pce = BY_ID["pce"]
    assert engines.packages_for(pce, {"retroarch", "mednafen"}) == ["mednafen"]
    assert engines.packages_for(BY_ID["psx"], {"pcsxr"}) == []
    assert engines.packages_for(BY_ID["psx"], {"pcsxr", "mame-tools"}) == ["pcsxr", "mame-tools"]
    assert engines.packages_for(BY_ID["nes"], {"libretro-nestopia"}) == []
    assert engines.packages_for(BY_ID["dreamcast"], {"retroarch"}) == []


DEVICES = b"""I: Bus=0003 Vendor=046d Product=c31c Version=0110
N: Name="Clavier"
H: Handlers=sysrq kbd event0
B: KEY=1000000000007 ff9f207ac14057ff febeffdfffefffff fffffffffffffffe

I: Bus=0003 Vendor=081f Product=e401 Version=0110
N: Name="USB gamepad           "
H: Handlers=event20 js0 
B: KEY=3ff00000000 0 0 0 0
B: ABS=3

I: Bus=0003 Vendor=045e Product=028e Version=0114
N: Name="Microsoft X-Box 360 pad"
H: Handlers=event21 js1 
B: KEY=7cdb000000000000 0 0 0 0
B: ABS=3003f
"""


def test_gamepads(tmp_path):
    snes, xbox = gamepads.connected(put(tmp_path, "devices", DEVICES))
    assert (snes.name, snes.buttons, snes.axes) == ("USB gamepad", 10, (0, 1))
    assert snes.mednafen_id == "0x0003081fe4010110" "0002000a" "00000000"
    assert (xbox.buttons, len(xbox.axes)) == (11, 8)
    absent = tmp_path / "rien.cfg"

    args = gamepads.mednafen_args([snes], absent)
    opts = dict(zip(args[::2], args[1::2]))
    assert opts["-pce.input.port1.gamepad.up"].endswith(f"joystick {snes.mednafen_id} abs_1-")
    assert opts["-pce.input.port1.gamepad.run"].endswith("button_9")
    args = gamepads.mednafen_args([xbox], absent)
    assert args[1].endswith("abs_7-")       # croix « hat » après les 6 axes
    mine = put(tmp_path, "m.cfg", f"pce.input.port1.gamepad.i joystick {snes.mednafen_id} button_0".encode())
    assert gamepads.mednafen_args([snes], mine) == []

    args = gamepads.mupen_args([snes])
    assert "Input-SDL-Control1[X Axis]=axis(0-,0+)" in args
    assert "Input-SDL-Control1[Start]=button(9)" in args
    args = gamepads.mupen_args([xbox])
    assert "Input-SDL-Control1[DPad U]=hat(0 Up)" in args
    assert "Input-SDL-Control1[C Button L]=axis(3-)" in args
    # Deux manettes branchées : celle qui a des sticks est au joueur 1.
    assert gamepads.player_one([snes, xbox]) is xbox
    cfg = tmp_path / "p/dfinput.cfg"
    gamepads.write_pcsxr_pad([snes, xbox], cfg)
    text = cfg.read_text()
    for line in ("DevNum=1", "Type=7", "Start=118,3,7", "Cross=122,3,0", "Up=65362,2,1",
                 "L2=101,1,3", "LeftAnalogXM=0,1,-1", "RightAnalogYP=0,1,5"):
        assert line in text.splitlines()
    gamepads.write_pcsxr_pad([snes], cfg)
    assert "Type=4" in cfg.read_text() and "Up=65362,1,-2" in cfg.read_text()
    cfg.write_text("[CONFIG]\n")
    gamepads.write_pcsxr_pad([snes], cfg)
    assert cfg.read_text() == "[CONFIG]\n"
    unknown = gamepads.Pad("?", 3, 0xfffe, 0xfffe, 3, 0, (0, 1), 4)
    assert gamepads.mednafen_args([unknown], absent) == gamepads.mupen_args([unknown]) == []
    assert gamepads.connected(tmp_path / "absent") == []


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
