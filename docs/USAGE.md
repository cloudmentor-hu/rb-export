# How to use rb-export

rb-export copies the music files of your Rekordbox 7 playlists into a folder you choose.
Each playlist gets its own folder inside it. The Rekordbox database is only read, and
your original music files are never changed.

## 1. Install (only once)

You need [uv](https://docs.astral.sh/uv/) and a Rekordbox 7 library.
uv installs Python (3.13 or newer) and the other parts for you.

Install uv on macOS:

```bash
brew install uv
```

On Windows (PowerShell):

```powershell
winget install astral-sh.uv
```

On Linux:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then, on every system:

```bash
git clone https://github.com/cloudmentor-hu/rb-export.git
```

```bash
cd rb-export
```

Until the program is in the main branch, switch to the development branch:

```bash
git switch claude/focused-cray-ftukb0
```

### Differences between systems

| System | Database found automatically | How you choose the output folder |
|---|---|---|
| macOS | yes | Finder window |
| Windows | yes | type or drag the path |
| Linux | no, use `--db FILE` | type or drag the path |

Rekordbox does not run on Linux. The program can read a copy of `master.db` there, but it
only finds music files if the paths stored in the database exist on that computer. A library
made on a Mac or Windows computer usually has paths that do not exist on Linux.

On Windows, write paths like this: `-d E:\\Music`.

## 2. Your first run

Close Rekordbox. Then start a test run. A test run copies nothing.

```bash
uv run rb-export --dry-run
```

1. You see your playlists. Folders (📁) cannot be selected, only playlists with a number.

   ```
         📁 Club
      1.   Warm up
      2.   Peak time  (smart)
      3. Wedding
   ```

2. Type the numbers you want and press Enter. Press Enter without a number to quit.

   | You type | You get |
   |---|---|
   | `3` | only playlist 3 |
   | `1,3` | playlists 1 and 3 |
   | `1-3` | playlists 1, 2 and 3 |
   | `1,3-5` | playlists 1, 3, 4 and 5 |

3. Choose the output folder. On macOS a Finder window opens. On other systems (or if no
   window opens) the program asks for a path. You can drag a folder into the terminal.

4. Check the result. If it looks good, run it again without `--dry-run`:

```bash
uv run rb-export
```

## 3. Options

| Option | What it does |
|---|---|
| `-l`, `--list` | only shows the playlists |
| `-p NAME`, `--playlist NAME` | playlist to copy; can be used many times |
| `-d FOLDER`, `--dest FOLDER` | output folder (created if it does not exist) |
| `-n`, `--dry-run` | test run, nothing is copied |
| `-o`, `--overwrite` | replaces files that already exist |
| `--db FILE` | where `master.db` is, if the program cannot find it |
| `-h`, `--help` | shows help |

Show your playlists:

```bash
uv run rb-export --list
```

Copy one playlist to a USB drive (replace `USBDRIVE` with the name of your drive):

```bash
uv run rb-export -p "Wedding" -d /Volumes/USBDRIVE/Music
```

Copy several playlists. `Club/Warm up` means the playlist `Warm up` in the folder `Club`:

```bash
uv run rb-export -p "Club/Warm up" -p "Wedding" -d ~/Desktop/Export
```

Upper and lower case letters do not matter. If two playlists have the same name,
write it as `Folder/Name`.

## 4. What you get

```
Export/
├── Warm up/
│   ├── Artist - Track.mp3
│   └── intro.wav
└── Wedding/
    └── ...
```

- Files keep their original names. The playlist order is not shown in the names.
- If two playlists have the same name, the folder name also has the Rekordbox folder (`Club - Set`).
- If two different files in one playlist have the same name, the second one gets ` (2)`.
- Characters that are not allowed in names (`/ \ : * ? " < > |`) become `-`.
- A file that is in a playlist twice is copied only once.

## 5. Files that already exist

If a file with the same name is already in the output folder, the program **keeps it**.
You can run the program again with the same output folder at any time:

- files with the same size and date are counted as `already there`,
- files that are different are also kept, and listed as `kept:`,
- only new tracks are copied,
- nothing is deleted: tracks you removed from a playlist stay in the folder.

To replace existing files, add `--overwrite` (or `-o`). Then all files of the selected
playlists are copied again:

```bash
uv run rb-export -p "Wedding" -d ~/Desktop/Export --overwrite
```

To see how many files would be copied, use `--overwrite --dry-run` first.
**A replaced file cannot be restored.**

## 6. Reading the result

```
Club/Warm up -> /Users/you/Desktop/Export/Warm up
  12 copied, 3 already there, 1 missing
    missing: Track title  [/Users/you/Music/old/track.mp3]
```

**missing** means the file is not at the place Rekordbox remembers.
If something is missing or an error happens, the program ends with exit code 1.

## 7. Problems and solutions

| Problem | What to do |
|---|---|
| "Cannot open the Rekordbox database" | Give the path yourself with `--db`. macOS: `~/Library/Pioneer/rekordbox/master.db`. Windows: `%APPDATA%\Pioneer\rekordbox\master.db` (in PowerShell: `$env:APPDATA\Pioneer\rekordbox\master.db`). If you moved your library, use the `master.db` there. |
| Warning "Rekordbox is running!" | Close Rekordbox and run the program again. |
| Many missing files | Check that the drive with your music is connected. In Rekordbox, *Relocate* can fix the paths. |
| Streaming tracks are missing (Beatport, Tidal, etc.) | They have no music file on your computer, so they cannot be copied. |
| "Operation not permitted" (macOS) | System Settings → Privacy & Security → Files and Folders: allow Terminal. |
| "The destination drive is full" | Free some space and run again. It continues where it stopped. |
| "uv" is not found | Install uv (see section 1), then open a new terminal window. |

## 8. Install as a command (optional)

In the project folder:

```bash
uv tool install .
```

Now you can type `rb-export` from any folder. If Terminal cannot find it, run
`uv tool update-shell` and open a new window. After an update:

```bash
uv tool install --reinstall .
```
