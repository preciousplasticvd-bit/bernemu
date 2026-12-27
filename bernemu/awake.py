"""Garde l'écran allumé pendant un jeu.

Une manette ne compte pas comme une activité pour Linux : après quelques minutes,
le bureau éteint l'écran. On signale donc une activité au serveur X, comme le fait
la commande « xset s reset ». Aucun réglage de veille n'est modifié.
"""
from __future__ import annotations

import ctypes
import os

INTERVAL_MS = 30_000


class Awake:
    def __init__(self):
        self._x11 = self._display = None
        if not os.environ.get("DISPLAY"):
            return
        try:
            x11 = ctypes.CDLL("libX11.so.6")
        except OSError:
            return
        x11.XOpenDisplay.restype = ctypes.c_void_p
        for call in (x11.XResetScreenSaver, x11.XFlush):
            call.argtypes = [ctypes.c_void_p]
        self._x11, self._display = x11, x11.XOpenDisplay(None)

    def poke(self) -> None:
        if self._display:
            self._x11.XResetScreenSaver(self._display)
            self._x11.XFlush(self._display)
