"""Import et lancement à travers l'interface réelle, sans écran."""
import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtGui import QGuiApplication

from bernemu.app import Backend
from bernemu.library import Library


def test_import(tmp_path):
    app = QGuiApplication.instance() or QGuiApplication([])
    (tmp_path / "psx").mkdir()
    (tmp_path / "psx/a.chd").write_bytes(b"x")
    (tmp_path / "b.sfc").write_bytes(b"x")
    (tmp_path / "c.iso").write_bytes(b"x")
    backend, seen, loop = Backend(Library(":memory:")), [], QEventLoop()
    backend.message.connect(lambda title, text: (seen.append(text), loop.quit()))
    QTimer.singleShot(5000, loop.quit)
    backend.importFolder(QUrl.fromLocalFile(str(tmp_path)))
    loop.exec()
    assert "2 nouveau(x)" in seen[0] and "c.iso" in seen[0]
    assert backend.busy == ""
    backend.showSystem("snes")
    assert [g["title"] for g in backend.games] == ["b"]
    backend._scan.wait()
    assert app


def test_lost_image():
    app = QGuiApplication.instance() or QGuiApplication([])
    backend, seen, loop = Backend(Library(":memory:")), [], QEventLoop()
    backend.message.connect(lambda title, text: (seen.append(title), loop.quit()))
    QTimer.singleShot(5000, loop.quit)
    backend._start({"id": 0, "title": "Jeu"}, ["sh", "-c", "echo VulkanPresenter: ErrorDeviceLost"])
    assert backend._awake_timer.isActive()          # pas de veille pendant le jeu
    loop.exec()
    assert not backend._awake_timer.isActive()
    assert seen == ["L'émulateur a perdu l'image"]
    assert app
