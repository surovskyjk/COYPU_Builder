# 8. Nástroje backendu pro příkazový řádek

[Obsah](index.md) · [English](../en/08-command-line-tools.md)

Backend aplikace COYPU Builder je zároveň program pro příkazový řádek, `coypu-builder-backend`. Bez otevírání
okna aplikace kontroluje soubory LandXML, zapisuje obálky koridoru a vyhledává mapové listy ČÚZK. Jeho hlášení
a výstupy jsou v angličtině.

## Jak jej spustit

1. Otevřete PowerShell.
2. Přejděte do složky backendu:

   ```powershell
   cd <checkout>\backend
   ```

3. Spusťte příkaz prostřednictvím `uv`:

   ```powershell
   uv run coypu-builder-backend <command> [options]
   ```

`uv run coypu-builder-backend --help` vypíše seznam příkazů a `--help` za příkazem vypíše jeho volby.
`uv run coypu-builder-backend --version` vypíše verzi a číslo protokolu, například
`coypu-builder-backend 0.1.0 (protocol 2)`.

V příkladech zastupuje `$env:COYPU_DATA` vaši datovou složku. Nastavte ji jednou v okně PowerShellu, například
`$env:COYPU_DATA = "<your data folder>"` (za `<your data folder>` dosaďte cestu ke své datové složce), nebo
místo toho pište úplné cesty. Výstupní soubory musí ležet mimo `<checkout>`.

| Příkaz | Co dělá |
|---|---|
| `inspect` | Přečte soubor LandXML a vypíše souhrn jeho tras. |
| `envelope` | Zapíše obálku koridoru souboru LandXML jako GeoJSON nebo Shapefile. |
| `cuzk sheets` | Vypíše mapové listy ČÚZK, kterých se koridor dotýká, s jejich velikostmi. |
| `cuzk download` | Tyto mapové listy stáhne. |
| `serve` | Spustí službu backendu pro okno aplikace. Obvykle ji sami nespouštíte. |

`envelope` a `cuzk` vyžadují doplněk GIS (`uv sync --extra gis`).

## inspect — kontrola souboru LandXML

```powershell
uv run coypu-builder-backend inspect $env:COYPU_DATA\line.xml
```

| Volba | Význam | Výchozí hodnota |
|---|---|---|
| `path` | Soubor LandXML. | — |
| `--crs <crs>` | Souřadnicový systém, pokud jej soubor neobsahuje: kód EPSG, WKT nebo řetězec PROJ. | ze souboru |
| `--spacing <m>` | Vzdálenost vzorkování tabulky rámců, jejíž souhrn je na posledním řádku, v metrech. | 100 |

Výstup pro ukázkovou trasu `backend\tests\fixtures\kralupy\kralupy_neratovice_092.xml`:

```text
file:        tests/fixtures/kralupy/kralupy_neratovice_092.xml
application: COYPU Feeder 1.1.0 (dialect: coypu_feeder)
crs:         ProjectCRS('EPSG:5514')

alignment 'Track 1': 65 elements, station 0.000 → 18184.972 m (length 18184.972 m)
  profile PVIs: 12, cant stations: 66, pivot: low_rail
  end-point closure max: 0.000661 m, max heading jump: 0.000156°
  frame table @ 100 m: 2009 rows; elevation 165.58–180.28 m; |curvature| max 0.003332 1/m
```

| Řádek | Význam |
|---|---|
| `application` | Program, který soubor zapsal, a dialekt, který Builder rozpoznal ([kapitola 3](03-projects-and-alignments.md#co-builder-z-landxml-čte)). |
| `crs` | Použitý souřadnicový systém. |
| `alignment …` | Název, počet prvků geometrie, počáteční a koncové staničení a délka. |
| `profile PVIs`, `cant stations`, `pivot` | Počet lomových bodů nivelety, počet bodů převýšení a kolejnice, kolem které se kolej kvůli převýšení natáčí. |
| `end-point closure max` | Největší rozdíl mezi koncem prvku, jak jej vypočte Builder, a koncovým bodem zapsaným v souboru. |
| `max heading jump` | Největší změna směru mezi dvěma sousedními prvky. |
| `frame table …` | Navzorkovaná trasa: počet řádků, rozsah výšek a největší křivost. |
| `warning: …` | Cokoli, co import zaznamenal, každé na jednom řádku. |

Soubor bez souřadnicového systému skončí hlášením *file carries no CRS; pass --crs* (soubor neuvádí
souřadnicový systém; zadejte --crs); soubor bez tras vypíše *no &lt;Alignment&gt; found* (žádný
&lt;Alignment&gt; nenalezen).

## envelope — zápis obálky koridoru

```powershell
uv run coypu-builder-backend envelope $env:COYPU_DATA\line.xml --buffer 250 -o $env:COYPU_DATA\Envelopes\line_250m.geojson
```

| Volba | Význam | Výchozí hodnota |
|---|---|---|
| `path` | Soubor LandXML. | — |
| `-o`, `--output <file>` | Povinná. Výstupní soubor: `.geojson` nebo `.json` pro GeoJSON, `.shp` pro Shapefile. | — |
| `--buffer <m>` | Poloviční šířka obalové zóny v metrech (nejvýše 5000). | 250 |
| `--alignment <name>` | Jen tato trasa; pro více tras volbu opakujte. | všechny trasy |
| `--from <m>`, `--to <m>` | Rozsah staničení v metrech (jen u jedné trasy). | celá trasa |
| `--cap round` / `--cap flat` | Konce polygonu: zaoblené, přesahující o obalovou zónu za konce trati, nebo rovně useknuté na koncích. | `round` |
| `--epsg <code>` | Souřadnicový systém výstupu. | 4326 pro GeoJSON, systém projektu pro Shapefile |
| `--crs <crs>` | Souřadnicový systém vstupu, pokud jej soubor neobsahuje. | ze souboru |
| `--force` | Nahradit existující výstupní soubory. | vypnuto |

Výstup pro ukázkovou trať:

```text
file:        tests/fixtures/kralupy/kralupy_neratovice_092.xml
crs:         ProjectCRS('EPSG:5514')
alignment:   'Track 1', station 0.000 -> 18184.972 m
buffer:      250 m half-width, round caps
area:        9.2885 km2
vertices:    922
output crs:  EPSG:4326
wrote:       <your data folder>\Envelopes\line_250m.geojson
```

Obsah souboru popisuje [kapitola 7](07-corridor-envelope.md#co-soubor-obsahuje).

## cuzk sheets a cuzk download — mapové listy ČÚZK

```powershell
uv run coypu-builder-backend cuzk sheets $env:COYPU_DATA\line.xml --dataset DMR5G
uv run coypu-builder-backend cuzk download $env:COYPU_DATA\line.xml --dataset DMR5G --out $env:COYPU_DATA\CUZK
```

| Volba | Význam | Výchozí hodnota |
|---|---|---|
| `path` | Soubor LandXML; nebo jej vynechte a zadejte `--envelope`. | — |
| `--envelope <file>` | GeoJSON nebo Shapefile zapsaný příkazem `envelope`, místo souboru LandXML. | — |
| `--dataset <name>` | Povinná: `DMR5G`, `DMR4G`, `DMP1G` nebo `ORTOFOTO`. | — |
| `--buffer <m>` | Poloviční šířka obalové zóny u souboru LandXML. | 250 |
| `--from <m>`, `--to <m>` | Rozsah staničení. | celá trasa |
| `--alignment <name>` | Jen tato trasa; lze opakovat. | všechny |
| `--crs <crs>` | Souřadnicový systém vstupu, pokud jej soubor neobsahuje. | ze souboru |
| `--refresh` | Znovu načíst seznam mapových listů ČÚZK místo kopie z mezipaměti. | vypnuto |
| `--out <folder>` | Jen `download`, povinná: cílová složka mimo `<checkout>`. | — |
| `--max-total-mb <MB>` | Jen `download`: odmítnout větší výběr. | 500 |
| `--concurrency <n>` | Jen `download`: počet souběžných stahování, 1 až 4. | 2 |

Postup a výstup popisuje
[kapitola 7](07-corridor-envelope.md#vyhledání-a-stažení-mapových-listů-čúzk). Seznam mapových listů se
ukládá do mezipaměti ve složce `%LOCALAPPDATA%\COYPU Builder\cache\cuzk-atom\`.

## check — kontrola projektu podle balíčků pravidel

`check` spustí [kontroly](17-checks.md) projektu a vypíše jeden řádek pro každé pravidlo: vyhovuje, s vadami, nebo
nezkontrolováno a proč, s mezí, nejhorší hodnotou a zdrojem.

```powershell
uv run coypu-builder-backend check line.coypub --report $env:COYPU_DATA\checks.pdf
```

| Volba | Význam | Výchozí |
|---|---|---|
| `path` | Soubor projektu (`.coypub`). Otevře se jen pro čtení. | — |
| `--report <file>` | Zapíše také protokol: soubor `.xlsx` nebo `.pdf`. | žádný soubor |
| `--language <en, cs>` | Jazyk souboru. | en |
| `--force` | Nahradí existující soubor protokolu. | vypnuto |
| `--no-corridors` | Nesestaví předem koridory. Pravidla zemních prací se pak nekontrolují. | vypnuto |
| `--fail-on-issues` | Skončí kódem 3, má-li některé pravidlo vadu závažnosti chyba. | vypnuto |
| `--json` | Vypíše řádky jako JSON. | vypnuto |

## serve — služba backendu

`serve` spouští službu, se kterou komunikuje okno aplikace. Spouštěcí skript i okno ji spouštějí za vás
([kapitola 1](01-installation.md#první-spuštění)); ručně ji spusťte, jen když chcete okno připojit k backendu,
který už běží (`tools\run_dev.ps1 -NoBackend` nebo volba klienta `--attach`).

| Volba | Význam | Výchozí hodnota |
|---|---|---|
| `--port <n>` | Místní port. 0 zvolí volný port. | 0 |
| `--exit-with-parent <PID>` | Ukončit se samočinně, jakmile skončí proces s tímto číslem. | — |

Služba naslouchá pouze na adrese `127.0.0.1`. Při spuštění vypíše jeden řádek se svým portem a číslem procesu
a zapíše záznam s portem a tokenem relace do souboru, který může číst jen váš uživatelský účet
([kapitola 1](01-installation.md#kde-jsou-uložena-nastavení-a-data)). Zastavíte ji klávesami **Ctrl+C**.

## Server MCP pro asistenty s umělou inteligencí (experimentální)

Repozitář obsahuje také `coypu-builder-mcp`, server pro Model Context Protocol (MCP). Díky němu může asistent
s umělou inteligencí, který MCP podporuje, číst uložený projekt COYPU Builder: jeho trasy, zdroje, jízdy
a podélný řez terénem. Server je pouze ke čtení, pokud není spuštěn s volbou `--allow-writes`, a pracuje se
soukromou kopií projektu, nikdy s projektem otevřeným v okně aplikace. Je experimentální. Jak jej nastavit,
popisuje dokument [docs/mcp.md](../../mcp.md) (v angličtině).

---

Předchozí: [Obálka koridoru a mapové listy ČÚZK](07-corridor-envelope.md) · Další:
[Formáty souborů](09-file-formats.md)
