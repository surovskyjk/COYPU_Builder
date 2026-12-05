# 7. Obálka koridoru a mapové listy ČÚZK

[Obsah](index.md) · [English](../en/07-corridor-envelope.md)

**Obálka koridoru** je polygon kolem koleje: osa trasy v půdorysu rozšířená o obalovou zónu na každou stranu.
Slouží k tomu, abyste zjistili, které mapové listy terénu a leteckých snímků pokrývají vaši trať, a abyste
mohli území trati načíst do programu GIS. COYPU Builder obálku zapisuje jako GeoJSON nebo jako Shapefile.

ČÚZK (Český úřad zeměměřický a katastrální) zveřejňuje terén a letecké snímky po mapových listech. Druhá
polovina této kapitoly ukazuje, jak nástrojem backendu pro příkazový řádek vypsat a stáhnout mapové listy,
kterých se koridor dotýká, abyste je mohli importovat jako soubory.

## Export obálky z okna aplikace

1. Otevřete projekt s trasou.
2. Klikněte na **Export envelope…** (exportovat obálku) ve skupině **Corridor** (koridor) nebo stiskněte
   **Ctrl+E**.
3. Vyplňte okno **Export corridor envelope** (export obálky koridoru; viz tabulku).
4. Klikněte na **Export**.
5. Pokud soubor existuje, okno se zeptá *These files already exist: … Replace them?* (tyto soubory už
   existují: … Nahradit je?). Klikněte na **Replace** (nahradit), nebo na **Keep the existing file**
   (ponechat stávající soubor), pokud se chcete vrátit a zvolit jiný název.
6. Stavový řádek ohlásí výsledek, například
   *Envelope written: corridor_envelope.geojson (…) | 9.29 km² | 922 vertices* (obálka zapsána: … |
   9,29 km² | 922 vrcholů).

![Okno Export corridor envelope s hodnotou Buffer half-width 250 m, formátem GeoJSON, nezaškrtnutou volbou Limit to part of the alignment, prázdným polem Output CRS a názvem souboru corridor_envelope.geojson](../img/07-envelope-dialog.png)

| Pole | Význam | Výchozí hodnota |
|---|---|---|
| **Alignment** (trasa) | Zobrazí se, jen když má projekt více než jednu trasu: **All alignments** (všechny trasy) nebo jedna z nich. | **All alignments** |
| **Buffer half-width** (poloviční šířka obalové zóny) | Vzdálenost od osy k okraji polygonu, 1 až 5000 m. O stejnou vzdálenost polygon přesahuje i za každý konec trati (zaoblené konce). | 250 m |
| **Format** (formát) | **GeoJSON (.geojson)** nebo **Shapefile (.shp)**. | GeoJSON |
| **Station range** (rozsah staničení) | Chcete-li exportovat jen část, zaškrtněte **Limit to part of the alignment** (omezit na část trasy) a zadejte **From** (od) a **To** (do) v metrech. Vyžaduje jedinou trasu. | celá trasa |
| **Output CRS** (výstupní souřadnicový systém) | Číslo EPSG, například 4326 nebo 5514. Prázdné pole znamená EPSG:4326 (WGS 84) pro GeoJSON a souřadnicový systém projektu pro Shapefile. | prázdné |
| **Save to** (uložit do) | Soubor. Zadejte úplnou cestu nebo klikněte na **Browse…** (procházet). Soubor musí ležet **mimo** složku se zdrojovým kódem `<checkout>`. | `corridor_envelope.geojson` ve vaší složce Dokumenty |

Shapefile se skládá z pěti souborů zapsaných společně: `.shp`, `.shx`, `.dbf`, `.prj` a `.cpg`.

Chyby se zobrazí jako jedna věta v okně, které zůstane otevřené, abyste mohli hodnotu opravit; viz
[Řešení problémů](10-troubleshooting.md#export-obálky).

### Co soubor obsahuje

Jeden polygon (nebo multipolygon, pokud jsou některé trasy od sebe dál než dvojnásobek obalové zóny) s těmito
atributy:

| Atribut | Obsah |
|---|---|
| `name` | Názvy tras spojené oddělovačem `; ` |
| `buffer_m` | Poloviční šířka obalové zóny v metrech |
| `sta_from`, `sta_to` | Rozsah staničení v metrech, u celé trasy prázdné |
| `crs_src` | Souřadnicový systém projektu, `EPSG:<code>` |
| `created` | Datum a čas exportu (UTC) |
| `tool` | `coypu-builder` a verze |

Nápověda v okně uvádí, k čemu obálka slouží: *Load it in the ČÚZK Geoprohlížeč to find the terrain and imagery
sheets that cover your corridor.* (Načtěte ji do Geoprohlížeče ČÚZK a najděte mapové listy terénu a snímků,
které pokrývají váš koridor.)

## Vyhledání a stažení mapových listů ČÚZK

Příkaz backendu `cuzk` vyhledání mapových listů udělá za vás. Přečte seznam mapových listů ČÚZK, vybere listy,
kterých se koridor dotýká, a vypíše je nebo stáhne. Potřebuje přístup ke službám ČÚZK přes internet. Příkazy
se spouštějí ze složky backendu (viz [kapitola 8](08-command-line-tools.md), která vysvětluje i zástupný
symbol `$env:COYPU_DATA` pro vaši datovou složku).

Datové sady:

| `--dataset` | Obsah |
|---|---|
| `DMR5G` | Výškové body holého terénu z laserového skenování (LAZ) — digitální model reliéfu 5. generace |
| `DMR4G` | Mřížka výšek holého terénu s krokem 5 m (GeoTIFF) — digitální model reliéfu 4. generace |
| `DMP1G` | Digitální model povrchu: výšky včetně budov a vegetace (LAZ) |
| `ORTOFOTO` | Letecké ortofoto (JPEG se soubory world file) |

### Výpis mapových listů

1. Otevřete PowerShell a přejděte do složky backendu:

   ```powershell
   cd <checkout>\backend
   ```

2. Spusťte příkaz se svou trasou LandXML a datovou sadou:

   ```powershell
   uv run coypu-builder-backend cuzk sheets $env:COYPU_DATA\line.xml --dataset DMR5G
   ```

3. Přečtěte si seznam. U ukázkové trati Kralupy nad Vltavou – Neratovice s výchozí obalovou zónou 250 m končí
   takto:

   ```text
   KRAV71   -                 2.12 MB  Kralupy nad Vltavou 7-1
   KRAV52   -                 1.78 MB  Kralupy nad Vltavou 5-2
   sheets:   15, total 34.04 MB
   source:   © ČÚZK (CC BY 4.0)
   ```

Místo souboru LandXML můžete zadat dříve zapsanou obálku: `--envelope <file.geojson>`.

### Stažení mapových listů

1. Zvolte pro mapové listy složku **mimo** `<checkout>`, například `${COYPU_DATA}\CUZK`.
2. Spusťte:

   ```powershell
   uv run coypu-builder-backend cuzk download $env:COYPU_DATA\line.xml --dataset DMR5G --out $env:COYPU_DATA\CUZK
   ```

3. Počkejte na souhrn. Příkaz vypisuje každý mapový list, jakmile je hotov, potom počet listů (*downloaded* —
   staženo a *up to date* — aktuální), celkovou velikost, dobu trvání, cestu k souboru manifestu
   `cuzk_manifest.json` a uvedení autorství.

   Výběr větší než 500 MB se odmítne dřív, než se cokoli stáhne; limit zvýšíte volbou `--max-total-mb`.
   Opakované spuštění příkazu stáhne jen mapové listy, které chybějí nebo se změnily.

4. Stažené soubory `.zip` importujte v okně aplikace přes **Import…** → **Files…**
   ([kapitola 6](06-terrain-and-imagery.md#import-vlastních-souborů)). Protože jejich názvy začínají kódem
   mapového listu, dialog importu navrhne licenci a uvedení autorství ČÚZK.

Online zdroje **ČÚZK DMR 4G**, **ČÚZK DMR 5G** a **ČÚZK ortofoto (sheets)** v dialogu importu provádějí
stejný výběr a stažení přímo v aplikaci.

---

Předchozí: [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md) · Další:
[Nástroje backendu pro příkazový řádek](08-command-line-tools.md)
