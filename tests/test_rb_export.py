"""End-to-end tests with a small, encrypted, hand-made master.db."""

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
        (music / rel).write_text(rel)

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
        paths = [
            str(music / "a/track.mp3"),
            str(music / "b/track.mp3"),
            str(music / "c/Árvíztűrő.wav"),
            str(music / "gone.mp3"),
        ]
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
    answers = iter(["9", "1-3", str(tmp_path / "my\\ out")])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert run(monkeypatch, "--db", library, "-n") == 1
    out = capsys.readouterr().out
    assert "Invalid" in out and "3 to copy" in out
    assert not (tmp_path / "my out").exists()


@pytest.mark.parametrize("text,expected", [("1,3-5", [0, 2, 3, 4]), ("2 2", [1])])
def test_parse_selection(text, expected):
    assert rb_export.parse_selection(text, 5) == expected


@pytest.mark.parametrize("text", ["0", "6", "3-1", "x"])
def test_parse_selection_invalid(text):
    with pytest.raises(ValueError):
        rb_export.parse_selection(text, 5)
