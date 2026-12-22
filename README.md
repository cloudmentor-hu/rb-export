# rb-export

Rekordbox 7 lejátszási listák zenefájljainak átmásolása mappákba, macOS-en, Python 3.13+ alatt.

```
célmappa/
├── Lista neve/
│   ├── szám1.mp3
│   └── szám2.flac
└── Másik lista/
```

## Indítás

[uv](https://docs.astral.sh/uv/) segítségével (a függőségeket maga telepíti):

```bash
uv run rb_export.py
```

Vagy sima Pythonnal:

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python rb_export.py
```

## Használat

Paraméterek nélkül kilistázza a lejátszási listákat, bekéri a sorszámokat (pl. `1,3-5`),
majd Finder ablakban a célmappát.

| Kapcsoló | Mit csinál |
|---|---|
| `-l`, `--list` | csak kilistázza a lejátszási listákat |
| `-p NÉV`, `--playlist NÉV` | lista neve vagy `Mappa/Név`, többször is megadható |
| `-d MAPPA`, `--dest MAPPA` | célmappa |
| `-n`, `--dry-run` | próbafutás, nem másol |
| `--db FÁJL` | `master.db` útvonala, ha a program nem találja |

## Működés

- Az adatbázist csak olvassa, az eredeti fájlokhoz nem nyúl. Érdemes közben bezárni a Rekordboxot.
- APFS köteten belül klónoz (azonnali, nem foglal extra helyet), egyébként másol.
- Újrafuttatáskor a már meglévő fájlokat kihagyja. Eltérő tartalmú fájlt nem ír felül,
  hanem ` (2)` utótaggal másol.
- Azonos nevű listáknál a célmappa neve tartalmazza a Rekordbox mappát is (`Klub - Set`).
- A listából eltávolított számokat a célmappából nem törli.
- A hiányzó és streaming számokat kiírja; ilyenkor a kilépési kód 1.

## Teszt

```bash
uv run --with 'pyrekordbox>=0.5,<0.6' --with pytest pytest
```
