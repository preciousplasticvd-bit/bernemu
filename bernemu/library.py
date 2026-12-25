"""Bibliothèque de jeux dans un fichier SQLite."""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    system TEXT NOT NULL,
    favorite INTEGER NOT NULL DEFAULT 0,
    last_played REAL
);
PRAGMA user_version = 1;
"""


class Library:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def add(self, games) -> int:
        """Ajoute des jeux et retourne le nombre de nouveaux.

        Un jeu déjà connu reçoit son titre à jour et garde favori et historique.
        """
        count = lambda: self.db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
        before = count()
        with self.db:
            self.db.executemany(
                "INSERT INTO games(path, title, system) VALUES (?,?,?) ON CONFLICT(path) "
                "DO UPDATE SET title = excluded.title, system = excluded.system", games)
        return count() - before

    def games(self, system: str = "", search: str = "") -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM games WHERE (?1 = '' OR system = ?1) "
            "ORDER BY favorite DESC, title COLLATE NOCASE", (system,))
        needle = search.casefold()
        return [dict(r, missing=not os.path.exists(r["path"])) for r in rows
                if needle in r["title"].casefold()]

    def get(self, game_id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        return dict(row) if row else None

    def counts(self) -> dict[str, int]:
        return dict(self.db.execute(
            "SELECT system, COUNT(*) FROM games GROUP BY system").fetchall())

    def toggle_favorite(self, game_id: int) -> None:
        with self.db:
            self.db.execute("UPDATE games SET favorite = 1 - favorite WHERE id=?", (game_id,))

    def played(self, game_id: int) -> None:
        with self.db:
            self.db.execute("UPDATE games SET last_played=? WHERE id=?", (time.time(), game_id))

    def forget(self, paths) -> None:
        """Retire des fichiers qu'une version précédente avait pris pour des jeux."""
        with self.db:
            self.db.executemany("DELETE FROM games WHERE path=?", ((p,) for p in paths))

    def remove(self, game_id: int) -> None:
        """Retire le jeu de la liste. Le fichier reste sur le disque."""
        with self.db:
            self.db.execute("DELETE FROM games WHERE id=?", (game_id,))
