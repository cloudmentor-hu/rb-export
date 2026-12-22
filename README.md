# rb-export

Rekordbox 7 lejátszási listák zenefájljainak átmásolása mappákba, macOS-en, Python 3.13+ alatt.

```
célmappa/
├── Lista neve/
│   ├── szám1.mp3
│   └── szám2.flac
└── Másik lista/
```

Részletes leírás: [használati útmutató](docs/HASZNALAT.md).

## Indítás

[uv](https://docs.astral.sh/uv/) kell hozzá (`brew install uv`). A Pythont és a függőségeket
a `pyproject.toml` alapján maga telepíti:

```bash
uv run rb-export
```

Ha bárhonnan indítható parancsként szeretnéd, a projekt mappájában:

```bash
uv tool install .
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
| `-o`, `--overwrite` | meglévő fájlok felülírása (alapból megmaradnak) |
| `--db FÁJL` | `master.db` útvonala, ha a program nem találja |

## Működés

- Az adatbázist csak olvassa, az eredeti fájlokhoz nem nyúl. Érdemes közben bezárni a Rekordboxot.
- APFS köteten belül klónoz (azonnali, nem foglal extra helyet), egyébként másol.
- A célmappában meglévő fájlt alapból nem ír felül; `--overwrite` kapcsolóval igen.
- Azonos nevű listáknál a célmappa neve tartalmazza a Rekordbox mappát is (`Klub - Set`).
- A listából eltávolított számokat a célmappából nem törli.
- A hiányzó és streaming számokat kiírja; ilyenkor a kilépési kód 1.

## Teszt

```bash
uv run pytest
```
