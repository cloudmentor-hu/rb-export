# rb-export – használati útmutató

Az rb-export a Rekordbox 7 lejátszási listáinak zenefájljait másolja át egy általad
választott mappába, listánként külön almappába. Az adatbázist csak olvassa, az eredeti
fájlokhoz nem nyúl.

## 1. Telepítés (egyszer kell)

Szükséges: macOS, telepített Rekordbox 7 és a [uv](https://docs.astral.sh/uv/).
A Pythont (3.13+) és a függőségeket a uv intézi.

```bash
brew install uv
```

```bash
git clone https://github.com/cloudmentor-hu/rb-export.git
```

```bash
cd rb-export
```

Amíg a módosítás nincs a fő ágban, válts át a fejlesztői ágra:

```bash
git switch claude/focused-cray-ftukb0
```

## 2. Az első futtatás

Zárd be a Rekordboxot, majd indíts próbafutást (nem másol semmit):

```bash
uv run rb-export --dry-run
```

1. Megjelenik a lejátszási listák fája. A mappák (📁) nem választhatók, csak a sorszámozott listák.

   ```
         📁 Klub
      1.   Warm up
      2.   Peak time  (intelligens)
      3. Esküvő
   ```

2. Írd be a kívánt sorszámokat, majd nyomj Entert. Üres válasszal kilépsz.

   | Beírás | Eredmény |
   |---|---|
   | `3` | csak a 3. lista |
   | `1,3` | az 1. és a 3. |
   | `1-3` | az 1., 2. és 3. |
   | `1,3-5` | az 1., 3., 4. és 5. |

3. Válaszd ki a célmappát a felugró Finder ablakban. Ha az ablak nem nyílik meg,
   a program útvonalat kér; a mappát Finderből a Terminalba is húzhatod.

4. Ellenőrizd az összesítést. Ha rendben van, futtasd `--dry-run` nélkül:

```bash
uv run rb-export
```

## 3. Parancssori használat

| Kapcsoló | Jelentés |
|---|---|
| `-l`, `--list` | csak kilistázza a listákat |
| `-p NÉV`, `--playlist NÉV` | exportálandó lista; többször is megadható |
| `-d MAPPA`, `--dest MAPPA` | célmappa (ha nem létezik, létrejön) |
| `-n`, `--dry-run` | próbafutás |
| `-o`, `--overwrite` | a célmappában meglévő fájlok felülírása |
| `--db FÁJL` | a `master.db` helye, ha a program nem találja |
| `-h`, `--help` | súgó |

Listák megtekintése:

```bash
uv run rb-export --list
```

Egy lista pendrive-ra (a `PENDRIVE` helyére a meghajtó neve kerül):

```bash
uv run rb-export -p "Esküvő" -d /Volumes/PENDRIVE/Zene
```

Több lista egyszerre, mappán belüli listával:

```bash
uv run rb-export -p "Klub/Warm up" -p "Esküvő" -d ~/Desktop/Export
```

A névben a kis- és nagybetű nem számít. Ha több mappában is van ugyanilyen nevű lista,
`Mappa/Név` alakban add meg.

## 4. Mi kerül a célmappába?

```
Export/
├── Warm up/
│   ├── Artist - Track.mp3
│   └── intro.wav
└── Esküvő/
    └── ...
```

- A fájlnevek az eredetiek maradnak, a lista sorrendje nem látszik bennük.
- Két azonos nevű lista esetén a mappanév tartalmazza a Rekordbox mappát is (`Klub - Set`).
- Két különböző, de azonos nevű fájl közül a második ` (2)` utótagot kap.
- A névben nem használható karakterek (`/ \ : * ? " < > |`) helyére `-` kerül.
- Egy listában többször szereplő fájl egyszer másolódik át.

## 5. Meglévő fájlok és újrafuttatás

Ha a célmappában már van ilyen nevű fájl, a program **alapértelmezésben nem írja felül**.
Ugyanabba a célmappába bármikor futtathatod újra:

- az azonos méretű és módosítási idejű fájlokat „már megvolt” néven számolja,
- az eltérő tartalmúakat is meghagyja, és `megmaradt:` sorban kiírja,
- csak az új számokat másolja,
- semmit nem töröl: a listából kivett számok a mappában maradnak.

Felülíráshoz add meg az `--overwrite` (`-o`) kapcsolót. Ekkor a listában szereplő
összes meglévő fájlt újramásolja:

```bash
uv run rb-export -p "Esküvő" -d ~/Desktop/Export --overwrite
```

Előtte a `--overwrite --dry-run` párossal megnézheted, hány fájlt érintene.
A felülírt fájl korábbi változata nem állítható vissza.

## 6. Az összesítés értelmezése

```
Klub/Warm up -> /Users/te/Desktop/Export/Warm up
  12 másolva, 3 már megvolt, 1 hiányzik
    hiányzik: Track címe  [/Users/te/Music/regi/track.mp3]
```

A **hiányzik** azt jelenti, hogy a fájl nincs meg a megadott helyen. Ha bármi hiányzik
vagy hiba történt, a program 1-es kilépési kóddal fejeződik be.

## 7. Hibaelhárítás

| Jelenség | Teendő |
|---|---|
| „Nem sikerült megnyitni a Rekordbox adatbázist” | Add meg kézzel: `--db ~/Library/Pioneer/rekordbox/master.db`. Áthelyezett könyvtárnál annak a `master.db` fájlját. |
| „Rekordbox is running!” figyelmeztetés | Zárd be a Rekordboxot, és futtasd újra. |
| Sok a hiányzó fájl | Ellenőrizd, hogy a zenét tartalmazó külső meghajtó csatlakoztatva van-e. Rekordboxban a *Relocate* funkcióval javíthatók az útvonalak. |
| Streaming számok hiányoznak (Beatport, Tidal stb.) | Ezekhez nincs helyi zenefájl, nem exportálhatók. |
| „Operation not permitted” | Rendszerbeállítások → Adatvédelem és biztonság → Fájlok és mappák: engedélyezd a Terminalt. |
| „Betelt a célmeghajtó” | Szabadíts fel helyet, majd futtasd újra; onnan folytatja. |
| „command not found: uv” | `brew install uv`, majd nyiss új Terminal ablakot. |

## 8. Telepítés parancsként (nem kötelező)

A projekt mappájában:

```bash
uv tool install .
```

Ezután bárhonnan indítható `rb-export` néven. Ha a Terminal nem találja, futtasd a
`uv tool update-shell` parancsot, és nyiss új ablakot. Frissítés után:

```bash
uv tool install --reinstall .
```
