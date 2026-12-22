#!/usr/bin/env python3
"""Copy the music files of Rekordbox 7 playlists into folders (macOS, Windows, Linux).

The database is only read. Your original music files are never changed.
"""

import argparse
import ctypes
import errno
import os
import shlex
import shutil
import stat
import subprocess
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pyrekordbox import MasterDatabase

# names that Windows does not allow, with any extension
WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{port}{number}" for port in ("com", "lpt") for number in range(1, 10)
}


@dataclass
class Playlist:
    id: str
    path: tuple[str, ...]  # folder names + playlist name
    is_folder: bool
    is_smart: bool
    row: object

    @property
    def label(self) -> str:
        return "/".join(self.path)


def default_db_path() -> Path | None:
    """The usual place of master.db. Rekordbox does not exist on Linux."""
    if sys.platform == "darwin":
        return Path.home() / "Library/Pioneer/rekordbox/master.db"
    if sys.platform == "win32" and (appdata := os.environ.get("APPDATA")):
        return Path(appdata) / "Pioneer/rekordbox/master.db"
    return None


# --- database --------------------------------------------------------------


def open_database(db_path: Path | None) -> MasterDatabase:
    if db_path:
        return MasterDatabase(path=db_path)
    default = default_db_path()
    if default is None:
        raise FileNotFoundError("Rekordbox is not available on this system. Use --db FILE.")
    try:
        return MasterDatabase()
    except Exception:
        # if the Rekordbox settings cannot be read, try the usual location
        if default.exists():
            return MasterDatabase(path=default)
        raise


def load_playlists(db: MasterDatabase) -> list[Playlist]:
    """All playlists and folders, in the same order as in Rekordbox."""
    children: dict[str, list] = {}
    for row in db.get_playlist():
        if not row.rb_local_deleted:
            children.setdefault(str(row.ParentID), []).append(row)

    result: list[Playlist] = []

    def walk(parent_id: str, prefix: tuple[str, ...]) -> None:
        for row in sorted(children.get(parent_id, []), key=lambda r: r.Seq or 0):
            path = (*prefix, row.Name or "Unnamed")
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


# --- file names ------------------------------------------------------------


def safe_name(name: str, max_bytes: int = 240) -> str:
    """A file or folder name that works on macOS, Windows, Linux and exFAT drives."""
    name = "".join("-" if c in '/\\:*?"<>|' or ord(c) < 32 else c for c in name)
    name = name.strip().lstrip(".").rstrip(". ") or "Unnamed"
    if name.split(".")[0].rstrip().casefold() in WINDOWS_RESERVED:
        name = f"_{name}"
    stem, ext = os.path.splitext(name)
    while len((stem + ext).encode()) > max_bytes and stem:
        stem = stem[:-1]
    return stem + ext


def name_key(name: str) -> str:
    """By default APFS ignores letter case and Unicode form (NFC/NFD)."""
    return unicodedata.normalize("NFC", name).casefold()


def folder_names(playlists: list[Playlist]) -> dict[str, str]:
    """Playlist ID -> name of its output folder.

    If two playlists have the same name, the Rekordbox folder names are added.
    So they are not mixed, and the name does not depend on what you selected.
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


# --- copying ----------------------------------------------------------------


def find_source(track) -> Path | None:
    for raw in (track.FolderPath, track.rb_LocalFolderPath):
        if not raw or not Path(raw).is_absolute():  # streaming or cloud ID
            continue
        for candidate in (
            raw,
            unicodedata.normalize("NFC", raw),
            unicodedata.normalize("NFD", raw),
        ):
            path = Path(candidate)
            if path.is_file():
                return path
    return None


def make_writable(path: Path) -> None:
    """Windows cannot replace or delete a read-only file."""
    if sys.platform == "win32" and path.is_file():
        path.chmod(stat.S_IWRITE | stat.S_IREAD)


def clone_or_copy(source: Path, target: Path) -> None:
    """Make an APFS clone (instant, uses no extra space). If not possible, copy."""
    partial = target.with_name(f".rb-export-{os.getpid()}.partial")
    partial.unlink(missing_ok=True)
    try:
        cloned = False
        if sys.platform == "darwin":
            libc = ctypes.CDLL(None, use_errno=True)
            cloned = libc.clonefile(os.fsencode(source), os.fsencode(partial), 0) == 0
        if not cloned:
            shutil.copy2(source, partial)
        make_writable(target)
        os.replace(partial, target)
    finally:
        make_writable(partial)
        partial.unlink(missing_ok=True)


def same_file(source: Path, target: Path) -> bool:
    a, b = source.stat(), target.stat()
    # exFAT stores file times with only 2 seconds precision
    return a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) <= 2


@dataclass
class Result:
    copied: int
    skipped: int
    kept: list[str]  # existing files that differ from the source and were not changed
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
            result.missing.append(f"{track.Title or '?'}  [{track.FolderPath or 'no path'}]")
            continue
        if source in seen:  # the same track is in the playlist twice
            continue
        seen.add(source)

        base = safe_name(source.name)
        stem, ext = os.path.splitext(base)
        name, n = base, 2
        while name_key(name) in used:  # two different files with the same name
            name, n = f"{stem} ({n}){ext}", n + 1
        used.add(name_key(name))
        target = folder / name

        if target.exists():
            if target.samefile(source):  # the output folder is where the original is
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


# --- user interface------------------------------------------------------------


def print_tree(playlists: list[Playlist]) -> list[Playlist]:
    """Print the tree. Return the numbered playlists (the ones you can select)."""
    numbered: list[Playlist] = []
    for p in playlists:
        indent = "  " * (len(p.path) - 1)
        if p.is_folder:
            print(f"      {indent}📁 {p.path[-1]}")
        else:
            numbered.append(p)
            mark = "  (smart)" if p.is_smart else ""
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
            sys.exit(f"Playlist not found: {wanted}")
        if len(matches) > 1:
            options = ", ".join(p.label for p in matches)
            sys.exit(f"More than one playlist matches: {wanted}. Add the folder name: {options}")
        selected[matches[0].id] = matches[0]
    return list(selected.values())


def parse_typed_path(text: str) -> Path:
    """Handle paths that were dragged into the terminal."""
    text = text.strip()
    if sys.platform == "win32":
        # backslashes are part of the path here, only remove the quotes
        return Path(text.strip("\"'")).expanduser()
    try:
        parts = shlex.split(text)  # the terminal adds '\\ ' or quotes
    except ValueError:
        parts = [text]
    return Path(parts[0] if len(parts) == 1 else text).expanduser()


def ask_destination() -> Path:
    """Show the Finder folder picker. If that fails, ask for a typed or dragged path."""
    if sys.platform == "darwin":
        result = subprocess.run(
            [
                "osascript",
                "-e",
                'POSIX path of (choose folder with prompt "Where should I copy the music?")',
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return Path(result.stdout.rstrip("\n"))
        if "-128" in result.stderr:  # Cancel button
            sys.exit("Cancelled.")
    text = input("Output folder (you can drag it here): ").strip()
    if not text:
        sys.exit("No output folder given.")
    return parse_typed_path(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy Rekordbox 7 playlists into folders.")
    parser.add_argument("-l", "--list", action="store_true", help="only show the playlists")
    parser.add_argument(
        "-p",
        "--playlist",
        action="append",
        metavar="NAME",
        help="playlist name or 'Folder/Name' (can be used many times)",
    )
    parser.add_argument("-d", "--dest", type=Path, help="output folder")
    parser.add_argument("-n", "--dry-run", action="store_true", help="test run, nothing is copied")
    parser.add_argument(
        "-o",
        "--overwrite",
        action="store_true",
        help="replace files that already exist (default: keep them)",
    )
    parser.add_argument(
        "--db", type=Path, help="path of master.db, if it is not in the usual place"
    )
    args = parser.parse_args()

    try:
        db = open_database(args.db)
    except Exception as exc:
        sys.exit(f"Cannot open the Rekordbox database: {exc}")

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
                sys.exit("There are no playlists in the database.")
            while True:
                text = input("\nWhich playlists? (e.g. 1,3-5; empty = quit): ").strip()
                if not text:
                    return
                try:
                    selected = [numbered[i] for i in parse_selection(text, len(numbered))]
                    if selected:
                        break
                except ValueError:
                    pass
                print("Invalid choice.")

        dest = (args.dest or ask_destination()).expanduser()
        if dest.exists() and not dest.is_dir():
            sys.exit(f"The output path is not a folder: {dest}")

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
                    sys.exit("The destination drive is full.")
                print(f"  ERROR: {exc}")
                failed = True
                continue
            except Exception as exc:  # e.g. an unsupported smart playlist rule
                print(f"  ERROR: {exc}")
                failed = True
                continue
            verb = "to copy" if args.dry_run else "copied"
            missing = len(result.missing)
            print(f"  {result.copied} {verb}, {result.skipped} already there, {missing} missing")
            if result.kept:
                print(f"  {len(result.kept)} different file(s) kept (to replace: --overwrite)")
                for item in result.kept:
                    print(f"    kept: {item}")
            for item in result.missing:
                print(f"    missing: {item}")
            failed = failed or bool(result.missing)

        if failed:
            sys.exit(1)


def main_cli() -> None:
    # an old Windows code page must not crash the program on a special character
    sys.stdout.reconfigure(errors="replace")
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled.")


if __name__ == "__main__":
    main_cli()
