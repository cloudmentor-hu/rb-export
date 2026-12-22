#!/usr/bin/env python3
"""Rekordbox 7 lejátszási listák zenefájljainak exportálása mappákba (macOS).

Az adatbázist csak olvassa, az eredeti zenefájlokhoz nem nyúl.
"""

import argparse
import ctypes
import errno
import os
import shlex
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pyrekordbox import MasterDatabase

DEFAULT_DB = Path.home() / "Library/Pioneer/rekordbox/master.db"


@dataclass
class Playlist:
    id: str
    path: tuple[str, ...]  # mappák + a lista neve
    is_folder: bool
    is_smart: bool
    row: object

    @property
    def label(self) -> str:
        return "/".join(self.path)


# --- adatbázis -------------------------------------------------------------


def open_database(db_path: Path | None) -> MasterDatabase:
    if db_path:
        return MasterDatabase(path=db_path)
    try:
        return MasterDatabase()
    except Exception:
        # ha a Rekordbox konfigurációja nem olvasható, a macOS alaphely még jó lehet
        if DEFAULT_DB.exists():
            return MasterDatabase(path=DEFAULT_DB)
        raise


def load_playlists(db: MasterDatabase) -> list[Playlist]:
    """A lejátszási listák és mappák, a Rekordbox-ban látható sorrendben."""
    children: dict[str, list] = {}
    for row in db.get_playlist():
        if not row.rb_local_deleted:
            children.setdefault(str(row.ParentID), []).append(row)

    result: list[Playlist] = []

    def walk(parent_id: str, prefix: tuple[str, ...]) -> None:
        for row in sorted(children.get(parent_id, []), key=lambda r: r.Seq or 0):
            path = (*prefix, row.Name or "Névtelen")
            if row.is_folder:
                result.append(Playlist(row.ID, path, True, False, row))
                walk(str(row.ID), path)
            elif row.is_playlist or row.is_smart_playlist:
                result.append(Playlist(row.ID, path, False, row.is_smart_playlist, row))

    walk("root", ())
    return result


def playlist_tracks(db: MasterDatabase, playlist: Playlist) -> list:
    if playlist.is_smart:
        tracks = db.get_playlist_contents(playlist.row).all()
    else:
        entries = db.get_playlist_songs(PlaylistID=playlist.id).all()
        entries.sort(key=lambda e: e.TrackNo or 0)
        tracks = [e.Content for e in entries if not e.rb_local_deleted]
    return [t for t in tracks if t is not None and not t.rb_local_deleted]


# --- fájlnevek -------------------------------------------------------------


def safe_name(name: str, max_bytes: int = 240) -> str:
    """macOS-en és exFAT meghajtón is használható fájl-/mappanév."""
    name = "".join("-" if c in '/\\:*?"<>|' or ord(c) < 32 else c for c in name)
    name = name.strip().lstrip(".").rstrip(". ") or "Névtelen"
    stem, ext = os.path.splitext(name)
    while len((stem + ext).encode()) > max_bytes and stem:
        stem = stem[:-1]
    return stem + ext


def name_key(name: str) -> str:
    """Az APFS alapból nem különbözteti meg a kis/nagybetűt és az NFC/NFD alakot."""
    return unicodedata.normalize("NFC", name).casefold()


def folder_names(playlists: list[Playlist]) -> dict[str, str]:
    """Listaazonosító -> célmappa neve.

    Azonos nevű listáknál a Rekordbox mappák neve is bekerül, így nem olvadnak
    össze, és a név nem függ attól, hogy éppen mit választottál ki.
    """
    lists = [p for p in playlists if not p.is_folder]
    counts = Counter(name_key(safe_name(p.path[-1])) for p in lists)
    used: set[str] = set()
    result = {}
    for p in lists:
        unique = counts[name_key(safe_name(p.path[-1]))] == 1
        base = safe_name(p.path[-1] if unique else " - ".join(p.path))
        name, n = base, 2
        while name_key(name) in used:
            name, n = f"{base} ({n})", n + 1
        used.add(name_key(name))
        result[p.id] = name
    return result


# --- másolás ---------------------------------------------------------------


def find_source(track) -> Path | None:
    for raw in (track.FolderPath, track.rb_LocalFolderPath):
        if not raw or not raw.startswith("/"):  # streaming / felhő azonosító
            continue
        for candidate in (raw, unicodedata.normalize("NFC", raw), unicodedata.normalize("NFD", raw)):
            path = Path(candidate)
            if path.is_file():
                return path
    return None


def clone_or_copy(source: Path, target: Path) -> None:
    """APFS klón (azonnali, nem foglal helyet), különben sima másolás."""
    partial = target.with_name(f".rb-export-{os.getpid()}.partial")
    partial.unlink(missing_ok=True)
    try:
        cloned = False
        if sys.platform == "darwin":
            libc = ctypes.CDLL(None, use_errno=True)
            cloned = libc.clonefile(os.fsencode(source), os.fsencode(partial), 0) == 0
        if not cloned:
            shutil.copy2(source, partial)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def same_file(source: Path, target: Path) -> bool:
    a, b = source.stat(), target.stat()
    # az exFAT 2 mp-nél pontatlanabbul nem tárolja az időt
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) <= 2


@dataclass
class Result:
    copied: int
    skipped: int
    kept: list[str]  # meglévő, a forrástól eltérő fájlok, amelyek megmaradtak
    missing: list[str]


def export_playlist(tracks: list, folder: Path, dry_run: bool, overwrite: bool = False) -> Result:
    result = Result(0, 0, [], [])
    seen: set[Path] = set()
    used: set[str] = set()
    if not dry_run:
        folder.mkdir(parents=True, exist_ok=True)

    for track in tracks:
        source = find_source(track)
        if source is None:
            result.missing.append(f"{track.Title or '?'}  [{track.FolderPath or 'nincs útvonal'}]")
            continue
        if source in seen:  # ugyanaz a szám többször van a listában
            continue
        seen.add(source)

        base = safe_name(source.name)
        stem, ext = os.path.splitext(base)
        name, n = base, 2
        while name_key(name) in used:  # a lista két eltérő fájlja ugyanazon a néven
            name, n = f"{stem} ({n}){ext}", n + 1
        used.add(name_key(name))
        target = folder / name

        if target.exists():
            if target.samefile(source):  # a célmappa maga az eredeti hely
                result.skipped += 1
                continue
            if not overwrite:
                if target.is_file() and same_file(source, target):
                    result.skipped += 1
                else:
                    result.kept.append(name)
                continue
        if not dry_run:
            clone_or_copy(source, target)
        result.copied += 1

    return result


# --- felület ---------------------------------------------------------------


def print_tree(playlists: list[Playlist]) -> list[Playlist]:
    """Kiírja a fát, visszaadja a sorszámozott (választható) listákat."""
    numbered: list[Playlist] = []
    for p in playlists:
        indent = "  " * (len(p.path) - 1)
        if p.is_folder:
            print(f"      {indent}📁 {p.path[-1]}")
        else:
            numbered.append(p)
            mark = "  (intelligens)" if p.is_smart else ""
            print(f"{len(numbered):4}. {indent}{p.path[-1]}{mark}")
    return numbered


def parse_selection(text: str, count: int) -> list[int]:
    """'1,3-5' -> [0, 2, 3, 4]"""
    picked: dict[int, None] = {}
    for part in text.replace(",", " ").split():
        first, sep, last = part.partition("-")
        start, end = int(first), int(last if sep else first)
        if not 1 <= start <= end <= count:
            raise ValueError(part)
        picked.update(dict.fromkeys(range(start - 1, end)))
    return list(picked)


def select_by_name(playlists: list[Playlist], names: list[str]) -> list[Playlist]:
    lists = [p for p in playlists if not p.is_folder]
    selected: dict[str, Playlist] = {}
    for wanted in names:
        key = name_key(wanted)
        matches = [p for p in lists if name_key(p.label) == key]
        matches = matches or [p for p in lists if name_key(p.path[-1]) == key]
        if not matches:
            sys.exit(f"Nincs ilyen lejátszási lista: {wanted}")
        if len(matches) > 1:
            options = ", ".join(p.label for p in matches)
            sys.exit(f"Több lista is illik erre: {wanted}. Add meg mappával együtt: {options}")
        selected[matches[0].id] = matches[0]
    return list(selected.values())


def ask_destination() -> Path:
    """Finder mappaválasztó; ha nem elérhető, gépelt (vagy behúzott) útvonal."""
    if sys.platform == "darwin":
        result = subprocess.run(
            ["osascript", "-e", 'POSIX path of (choose folder with prompt "Hova másoljam a zenéket?")'],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return Path(result.stdout.rstrip("\n"))
        if "-128" in result.stderr:  # Mégse gomb
            sys.exit("Megszakítva.")
    text = input("Célmappa (ide is húzhatod Finderből): ").strip()
    try:
        parts = shlex.split(text)  # a Terminal '\ ' és idézőjeles alakja
    except ValueError:
        parts = [text]
    if not text:
        sys.exit("Nem adtál meg célmappát.")
    return Path(parts[0] if len(parts) == 1 else text).expanduser()


def main() -> None:
    parser = argparse.ArgumentParser(description="Rekordbox 7 lejátszási listák exportálása mappákba.")
    parser.add_argument("-l", "--list", action="store_true", help="csak a lejátszási listák kiírása")
    parser.add_argument(
        "-p", "--playlist", action="append", metavar="NÉV",
        help="exportálandó lista neve vagy 'Mappa/Név' (többször is megadható)",
    )
    parser.add_argument("-d", "--dest", type=Path, help="célmappa")
    parser.add_argument("-n", "--dry-run", action="store_true", help="próbafutás, nem másol")
    parser.add_argument(
        "-o", "--overwrite", action="store_true",
        help="a célmappában meglévő fájlok felülírása (alapból megmaradnak)",
    )
    parser.add_argument("--db", type=Path, help="master.db útvonala, ha nem a szokásos helyen van")
    args = parser.parse_args()

    try:
        db = open_database(args.db)
    except Exception as exc:
        sys.exit(f"Nem sikerült megnyitni a Rekordbox adatbázist: {exc}")

    with db:
        playlists = load_playlists(db)
        if args.list:
            print_tree(playlists)
            return

        if args.playlist:
            selected = select_by_name(playlists, args.playlist)
        else:
            numbered = print_tree(playlists)
            if not numbered:
                sys.exit("Nincs lejátszási lista az adatbázisban.")
            while True:
                text = input("\nMelyik listákat? (pl. 1,3-5; üres = kilépés): ").strip()
                if not text:
                    return
                try:
                    selected = [numbered[i] for i in parse_selection(text, len(numbered))]
                    if selected:
                        break
                except ValueError:
                    pass
                print("Érvénytelen választás.")

        dest = (args.dest or ask_destination()).expanduser()
        if dest.exists() and not dest.is_dir():
            sys.exit(f"A célútvonal nem mappa: {dest}")

        folders = folder_names(playlists)
        failed = False
        for p in selected:
            folder = dest / folders[p.id]
            print(f"\n{p.label} -> {folder}")
            try:
                tracks = playlist_tracks(db, p)
                result = export_playlist(tracks, folder, args.dry_run, args.overwrite)
            except OSError as exc:
                if exc.errno == errno.ENOSPC:
                    sys.exit("Betelt a célmeghajtó.")
                print(f"  HIBA: {exc}")
                failed = True
                continue
            except Exception as exc:  # pl. nem támogatott intelligens lista feltétel
                print(f"  HIBA: {exc}")
                failed = True
                continue
            verb = "másolandó" if args.dry_run else "másolva"
            print(f"  {result.copied} {verb}, {result.skipped} már megvolt, {len(result.missing)} hiányzik")
            if result.kept:
                print(f"  {len(result.kept)} eltérő fájl megmaradt (felülírás: --overwrite)")
                for item in result.kept:
                    print(f"    megmaradt: {item}")
            for item in result.missing:
                print(f"    hiányzik: {item}")
            failed = failed or bool(result.missing)

        if failed:
            sys.exit(1)


def main_cli() -> None:
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nMegszakítva.")


if __name__ == "__main__":
    main_cli()
