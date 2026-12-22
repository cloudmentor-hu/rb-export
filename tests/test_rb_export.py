"""End-to-end tests with a small, encrypted, hand-made master.db."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from pyrekordbox.masterdb import models
from pyrekordbox.masterdb.database import BLOB
from pyrekordbox.utils import deobfuscate
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlcipher3 import dbapi2

sys.path.insert(0, str(Path(__file__).parent.parent))
import rb_export


@pytest.fixture
def library(tmp_path):
    music = tmp_path / "music"
    for rel in ("a/track.mp3", "b/track.mp3", "c/Árvíztűrő.wav"):  # non-ASCII name on purpose
        (music / rel).parent.mkdir(parents=True, exist_ok=True)
        (music / rel).write_text(rel, encoding="utf-8")

    db_path = tmp_path / "master.db"
    engine = create_engine(f"sqlite+pysqlcipher://:{deobfuscate(BLOB)}@/{db_path}?", module=dbapi2)
    # the model type hints would make every column required; a real DB is not like that
    for table in models.Base.metadata.tables.values():
        for column in table.columns:
            if not column.primary_key:
                column.nullable = True
    models.Base.metadata.create_all(engine)
    with Session(engine) as s:

        def playlist(id, name, attr, parent="root", seq=1, deleted=0):
            s.add(
                models.DjmdPlaylist.create(
                    ID=id,
                    Name=name,
                    Attribute=attr,
                    ParentID=parent,
                    Seq=seq,
                    rb_local_deleted=deleted,
                )
            )

        playlist("1", "Club", 1)
        playlist("2", "Warm/up", 0, parent="1")
        playlist("3", "Set", 0, seq=2)
        playlist("4", "Set", 0, parent="1", seq=2)
        playlist("5", "Deleted", 0, seq=3, deleted=1)
        # Rekordbox stores forward slashes on every system
        names = ["a/track.mp3", "b/track.mp3", "c/Árvíztűrő.wav", "gone.mp3"]
        paths = [(music / name).as_posix() for name in names]
        for i, path in enumerate(paths, 1):
            s.add(models.DjmdContent.create(ID=str(i), Title=f"T{i}", FolderPath=path))
            s.add(
                models.DjmdSongPlaylist.create(
                    ID=str(i), PlaylistID="2", ContentID=str(i), TrackNo=i
                )
            )
        s.commit()
    engine.dispose()
    return db_path


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["rb_export.py", *map(str, args)])
    try:
        rb_export.main()
    except SystemExit as exc:
        return exc.code
    return 0


def test_tree_and_folder_names(library):
    with rb_export.open_database(library) as db:
        playlists = rb_export.load_playlists(db)
    assert [p.label for p in playlists] == ["Club", "Club/Warm/up", "Club/Set", "Set"]
    assert rb_export.folder_names(playlists) == {"2": "Warm-up", "4": "Club - Set", "3": "Set"}


def test_export_and_rerun(library, tmp_path, monkeypatch, capsys):
    dest = tmp_path / "out"
    args = ("--db", library, "-d", dest, "-p", "Warm/up")
    assert run(monkeypatch, *args) == 1  # one file is missing
    folder = dest / "Warm-up"
    assert sorted(p.name for p in folder.iterdir()) == [
        "track (2).mp3",
        "track.mp3",
        "Árvíztűrő.wav",
    ]
    assert (folder / "track (2).mp3").read_text() == "b/track.mp3"
    assert "3 copied, 0 already there, 1 missing" in capsys.readouterr().out

    run(monkeypatch, *args)
    assert "0 copied, 3 already there, 1 missing" in capsys.readouterr().out
    assert len(list(folder.iterdir())) == 3


def test_existing_file_kept_unless_overwrite(library, tmp_path, monkeypatch, capsys):
    dest = tmp_path / "out"
    target = dest / "Warm-up" / "track.mp3"
    target.parent.mkdir(parents=True)
    target.write_text("my own content")
    args = ("--db", library, "-d", dest, "-p", "Warm/up")

    run(monkeypatch, *args)
    assert target.read_text() == "my own content"
    assert "kept: track.mp3" in capsys.readouterr().out

    run(monkeypatch, *args, "--overwrite", "-n")
    assert target.read_text() == "my own content"

    run(monkeypatch, *args, "--overwrite")
    assert target.read_text() == "a/track.mp3"
    assert "3 copied, 0 already there" in capsys.readouterr().out.split("->")[-1]
    assert len(list(target.parent.iterdir())) == 3


def test_interactive_dry_run(library, tmp_path, monkeypatch, capsys):
    # never open a real folder window (macOS), use the typed path instead
    no_dialog = subprocess.CompletedProcess([], returncode=1, stdout="", stderr="")
    monkeypatch.setattr(rb_export.subprocess, "run", lambda *a, **k: no_dialog)
    answers = iter(["9", "1-3", f'"{tmp_path / "my out"}"'])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert run(monkeypatch, "--db", library, "-n") == 1
    out = capsys.readouterr().out
    assert "Invalid" in out and "3 to copy" in out
    assert not (tmp_path / "my out").exists()


def test_dragged_path(tmp_path):
    folder = tmp_path / "my out"
    assert rb_export.parse_typed_path(f'"{folder}" ') == folder
    if sys.platform != "win32":
        assert rb_export.parse_typed_path(str(folder).replace(" ", "\\ ")) == folder


@pytest.mark.parametrize(
    "name,expected",
    [("CON", "_CON"), ("aux.mp3", "_aux.mp3"), ("Console", "Console"), ('a:b?"c', "a-b--c")],
)
def test_safe_name(name, expected):
    assert rb_export.safe_name(name) == expected


def test_overwrite_read_only_file(tmp_path):
    source, target = tmp_path / "source.mp3", tmp_path / "target.mp3"
    source.write_text("new")
    target.write_text("old")
    target.chmod(0o444)
    rb_export.clone_or_copy(source, target)
    assert target.read_text() == "new"


def test_output_with_old_code_page(library):
    result = subprocess.run(
        [sys.executable, rb_export.__file__, "--db", str(library), "--list"],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert result.returncode == 0, result.stderr
    assert b"Warm/up" in result.stdout


@pytest.mark.parametrize("text,expected", [("1,3-5", [0, 2, 3, 4]), ("2 2", [1])])
def test_parse_selection(text, expected):
    assert rb_export.parse_selection(text, 5) == expected


@pytest.mark.parametrize("text", ["0", "6", "3-1", "x"])
def test_parse_selection_invalid(text):
    with pytest.raises(ValueError):
        rb_export.parse_selection(text, 5)
