# rb-export

Copy the music files of your Rekordbox 7 playlists into folders.
Each playlist gets its own folder. Works on macOS, Windows and Linux, needs Python 3.13 or newer.

```
output folder/
├── Playlist name/
│   ├── track1.mp3
│   └── track2.flac
└── Another playlist/
```

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/).
It installs Python and everything else for you.

```bash
uv run rb-export
```

The program shows your playlists, asks which ones you want, and then asks for the output folder.

Full guide: [How to use rb-export](docs/USAGE.md)

## Good to know

- Rekordbox does not run on Linux. There you need `--db` and music paths that exist on that computer.
- The Rekordbox database is only read. Your original music files are never changed.
- Files that already exist in the output folder are kept. Use `--overwrite` to replace them.

## Checks

GitHub runs these on every pull request. You can run them yourself:

```bash
uv run ruff check .
```

```bash
uv run ruff format --check .
```

```bash
uv run pytest
```
