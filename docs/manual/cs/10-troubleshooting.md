# 10. Řešení problémů

[Obsah](index.md) · [English](../en/10-troubleshooting.md)

Níže uvedená hlášení jsou citována tak, jak je aplikace zobrazuje (anglicky); český překlad je v závorce.
Většinu problémů okno aplikace ukazuje jako jednu větu ve stavovém řádku nebo v okně se zprávou. Podrobnosti
najdete v souboru protokolu backendu (pokud jste aplikaci spustili skriptem `tools\run_dev.ps1`, který
vypíše jeho cestu) nebo v konzoli, ze které jste spustili klienta.

## Spuštění

### Spouštěcí skript skončí chybou

| Hlášení | Co dělat |
|---|---|
| *uv not found; install with: winget install --id astral-sh.uv -e* (uv nenalezen; nainstalujte jej příkazem …) | Nainstalujte `uv` tímto příkazem, otevřete nové okno PowerShellu a zkuste to znovu. |
| *Godot not installed; run tools\install_godot.ps1 first* (Godot není nainstalován; nejprve spusťte tools\install_godot.ps1) | Spusťte `tools\install_godot.ps1` ([kapitola 1](01-installation.md#nastavení-krok-za-krokem)). |
| *the backend did not publish a discovery record on port 8765 within 60 s* (backend do 60 s nezveřejnil záznam pro vyhledání na portu 8765) | Backend se nespustil. Přečtěte si jeho soubor protokolu, jehož cestu uvádí hlášení i konzole. Obvyklé příčiny: nebylo vytvořeno prostředí backendu ([kapitola 1](01-installation.md#nastavení-krok-za-krokem)) nebo port používá jiný program; spusťte s jiným portem: `tools\run_dev.ps1 -Port 8766`. |

### Stavový řádek nedospěje k „Backend: ready“

| Stav | Význam a co dělat |
|---|---|
| **Backend: spawning**, **connecting**, **handshaking** (spouští se, připojuje se, navazuje spojení) | Klient spouští backend nebo se k němu připojuje. Počkejte; první spuštění po aktualizaci trvá déle. |
| **Backend: reconnecting** (znovu se připojuje) | Spojení se přerušilo a klient to zkouší znovu. Pokud backend spustil klient sám, zkusí to pětkrát (po 1, 2, 4, 8 a 10 s) a pak ukáže **Backend: failed**. Pokud se připojil k běžícímu backendu (`run_dev.ps1`, `--attach`), zkouší to tak dlouho, dokud se tento backend nevrátí. |
| **Backend: failed** (selhal) | Klient to vzdal. Zavřete okno a spusťte aplikaci znovu. Pokud klient nemůže najít `uv`, jeho konzole ukáže *Backend: could not locate the 'uv' executable* (nelze najít spustitelný soubor uv): nainstalujte `uv` ([kapitola 1](01-installation.md)). Klient hledá `uv` v proměnné `PATH` a ve složkách nástroje winget pod `%LOCALAPPDATA%\Microsoft\WinGet`. |
| **Backend: disconnected** (odpojen) | Žádný backend. S volbou `--attach` nejprve nějaký spusťte (`tools\run_dev.ps1` to udělá za vás). |

Hlášení *The backend restarted, so the project was closed.* (backend se restartoval, a proto byl projekt
zavřen; s doplněním *Changes since the last save are lost.* — změny od posledního uložení jsou ztraceny —,
pokud byly v projektu neuložené změny) znamená, že se backend zastavil a byl spuštěn znovu; otevřete projekt
znovu.

## Projekty a soubory

| Hlášení | Příčina a co dělat |
|---|---|
| *path must be outside the repository (…)* (cesta musí ležet mimo repozitář) | Pokusili jste se uložit projekt (nebo obálku) do složky se zdrojovým kódem `<checkout>`. Zvolte složku mimo ni, například `${COYPU_DATA}`. |
| *the project file must end in .coypub, got '…'* (projektový soubor musí končit na .coypub) | Dejte souboru příponu `.coypub`. |
| *no such folder: …* (složka neexistuje) | Složka neexistuje; vytvořte ji nebo zvolte jinou. |
| *'…' is not a COYPU Builder project file (…)* (není projektový soubor COYPU Builder) | Soubor není projekt `.coypub`. |
| *'…' is damaged: …* (je poškozen) | Projektový soubor je poškozený (například po nedokončeném kopírování). Použijte zálohu. |
| *'…' was made by a newer COYPU Builder (schema …, this version reads up to …)* (byl vytvořen novější verzí COYPU Builder) | Aktualizujte COYPU Builder ([kapitola 1](01-installation.md#aktualizace)). |
| *… no longer exists* (už neexistuje) | Soubor ze seznamu **Recent** (naposledy otevřené) byl přesunut nebo smazán; ze seznamu se odstraní. |
| *Opened with N warnings — see Data sources* (otevřeno s N varováními — viz Data sources) | Projekt se otevřel, ale něco se nenačetlo úplně, obvykle online zdroj v době, kdy nebyla k dispozici síť. Klikněte na uvedení autorství ve stavovém řádku (nebo stiskněte **Ctrl+Shift+D**) a přečtěte si **Project warnings** (varování projektu). Online zdroje se vrátí při příštím otevření projektu, kdy bude služba dosažitelná. |
| *The backend did not answer in time.* (backend neodpověděl včas) | Otevírání a ukládání čeká až deset minut. U velmi velkých importovaných souborů to zkuste znovu, až skončí jiná práce. |
| *The backend is busy with other work; try again when it finishes.* (backend je zaneprázdněn jinou prací; zkuste to znovu, až ji dokončí) | Ještě běží import. Počkejte na jeho dokončení. |

### Open run… skončí prázdným projektem

Po neúspěšném **Open run…** (otevřít jízdu) Builder ponechá nový prázdný projekt a důvod ukáže ve stavovém
řádku. Hlášení *not a COYPU project file* (není projektový soubor COYPU) znamená, že soubor není projekt
`.coypu` programu COYPU.

### Po Open run… zůstane časová osa prázdná

Karta **Timeline** (časová osa) stále uvádí *Compute runs on the Animate tab, or open a COYPU run, to
play a train here* (vypočtěte jízdy na kartě Animate, nebo otevřete jízdu COYPU), přestože se soubor otevřel a kolej
je vykreslena: projekt programu COYPU byl uložen bez jízd
a stavový řádek to při otevření oznámil. Vypočtěte je v Builderu: vyberte trasu a klikněte na **Compute runs**
(vypočítat jízdy) na kartě **Animate** ([kapitola 5](05-kinematic-playback.md#výpočet-jízd)).

Jízdy vypočtené v Builderu se neukládají do projektového souboru. Po dalším otevření projektu je vypočtěte znovu.

Vozidlo, které není v katalogu aplikace Builder, není důvodem prázdné časové osy: vykreslí se jako obecný vlak jeho
délky.

### Soubor LandXML zadaný volbou --project nic nezobrazí

Stavový řádek ukazuje **Alignments: none** (trasy: žádné). Důvod se vypíše jen do konzole klienta. Soubor
zkontrolujte příkazem `uv run coypu-builder-backend inspect <file>`
([kapitola 8](08-command-line-tools.md#inspect--kontrola-souboru-landxml)). Nejčastějším důvodem je soubor
bez souřadnicového systému (*file carries no CRS; pass --crs*): doplňte do souboru element
`CoordinateSystem` s atributem `epsgCode`.

## Import terénu a snímků

| Hlášení | Příčina a co dělat |
|---|---|
| *The project has no coordinate system yet — import an alignment first* (projekt zatím nemá souřadnicový systém — nejprve importujte trasu) | Před importem terénu nebo snímků otevřete jízdu nebo trasu. |
| *An online source is cut to a corridor around an alignment — import an alignment first* (online zdroj se ořezává na koridor kolem trasy — nejprve importujte trasu) | Totéž pro online zdroje. |
| *No coordinate system declared — choose one in Settings* / *This file declares no coordinate system — choose one* (souřadnicový systém není uveden — zvolte jej) | V kroku 3 zvolte **Horizontal CRS** (polohový souřadnicový systém). |
| *Nothing of this data lies inside the clip — widen the clip or choose none* (žádná z těchto dat neleží uvnitř ořezu — ořez rozšiřte nebo zvolte none) | Data leží mimo koridor nebo obdélník. Nejprve zkontrolujte **Horizontal CRS** a **Coordinate order** (pořadí souřadnic); pak ořez rozšiřte nebo zvolte **None** (žádný). |
| *A file could not be found — choose it again* (soubor nelze najít — vyberte jej znovu) | Soubor byl po výběru přesunut nebo smazán. |
| *Backend busy, retrying…* (backend je zaneprázdněn, zkouší se znovu) | Dialog to zkouší znovu sám. |
| *The backend stayed busy — try again in a moment.* (backend zůstal zaneprázdněn — zkuste to za chvíli) | Zkuste to o něco později. |
| *The import is taking longer than expected — it may still finish; check the data sources before importing again* (import trvá déle, než se čekalo — ještě může skončit; před dalším importem zkontrolujte zdroje dat) | Nespouštějte hned stejný import znovu; podívejte se do panelu **Layers** (vrstvy), zda se zdroj objevil. |
| *The backend did not answer in time — try again, or import fewer files* (backend neodpověděl včas — zkuste to znovu, nebo importujte méně souborů) | Importujte najednou méně souborů nebo použijte užší ořez. |
| *The online sources could not be listed — the backend did not answer.* (online zdroje nelze vypsat — backend neodpověděl) | Počkejte, až stavový řádek ukáže **Backend: ready**, a dialog otevřete znovu. |
| hlášení, které uvádí `uv sync --extra …` | Chybí doplněk backendu. Spusťte celý příkaz `uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx` ve složce `<checkout>\backend` a aplikaci restartujte. Kratší příkaz by odebral ostatní doplňky. |
| *Something went wrong in the backend — the log has the details* (v backendu se něco pokazilo — podrobnosti jsou v protokolu) | Přečtěte si okno konzole backendu. |

U online zdroje, který se stahuje předem, může limit stahování import zastavit dřív, než se cokoli stáhne.
Zvyšte v kroku 3 **Download limit** (limit stahování) nebo koridor zužte.

## Export obálky

| Hlášení | Co dělat |
|---|---|
| *Choose where to save the file first.* (nejprve zvolte, kam soubor uložit) | Vyplňte **Save to** (uložit do). |
| *The file must be saved outside the project folder. Choose another folder, for example Documents.* (soubor je nutné uložit mimo složku projektu; zvolte jinou složku, například Dokumenty) | Cíl leží uvnitř `<checkout>`. |
| *Enter the full path of the file, including its folder.* (zadejte úplnou cestu k souboru včetně složky) | Zadejte úplnou cestu nebo použijte **Browse…** (procházet). |
| *The buffer half-width must be between 1 and 5000 m.* (poloviční šířka obalové zóny musí být 1 až 5000 m) | Opravte šířku obalové zóny. |
| *Choose a single alignment to limit the station range.* (pro omezení rozsahu staničení zvolte jedinou trasu) | Při více trasách nejprve jednu zvolte v poli **Alignment** (trasa). |
| *The From station must be smaller than the To station.* (staničení From musí být menší než staničení To) | Hodnoty prohoďte nebo opravte. |
| *Enter the output CRS as an EPSG number such as 4326, or leave it empty for the default.* (zadejte výstupní souřadnicový systém jako číslo EPSG, nebo pole ponechte prázdné) | Zadejte jen číslice. |
| *That output CRS cannot be used. Enter a projected or geographic 2D EPSG code such as 4326 or 5514, or leave it empty.* (tento výstupní souřadnicový systém nelze použít; zadejte kód EPSG rovinného nebo zeměpisného 2D systému) | Kód patří výškovému, 3D nebo složenému systému. |
| *The backend is missing its GIS add-on. Run "uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx" in the backend folder, restart, then try again.* (backendu chybí doplněk GIS; spusťte ve složce backendu „uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx“, restartujte a zkuste to znovu) | Spusťte příkaz z hlášení, který je stejný jako v [kapitole 1](01-installation.md#nastavení-krok-za-krokem), a aplikaci restartujte. |
| *The project has no alignments to export. Import an alignment first.* (projekt nemá žádné trasy k exportu; nejprve importujte trasu) | Nejprve otevřete jízdu nebo trasu. |

## Karta Profile

| Hlášení | Co dělat |
|---|---|
| *Import an alignment to see its ground profile* (importujte trasu a uvidíte podélný řez terénem) | Projekt nemá žádnou trasu. |
| *No terrain covers this alignment — import terrain to see the ground* (trasu nepokrývá žádný terén — importujte terén) | Importujte terén ([kapitola 6](06-terrain-and-imagery.md)). |
| *Only a surface model covers this alignment (…) — import bare-ground terrain for cut and fill* (trasu pokrývá jen model povrchu — pro zářezy a násypy importujte holý terén) | Copernicus GLO-30 ani jiný digitální model povrchu se pro zářezy a násypy nepoužívá. Importujte holý terén (digitální model reliéfu), například ČÚZK DMR 5G nebo DMR 4G. |
| *The ground profile could not be computed* (podélný řez terénem nelze vypočítat) | Klikněte na **Retry** (zkusit znovu). |

## Otázky a odpovědi

**Klávesy Space, šipky nebo V nic nedělají.**
Fokus má textové pole, nebo je otevřen dialog či nabídka. Klikněte do 3D pohledu a zkuste to znovu.

**Kolej v dálce vypadá zubatě nebo se mihotá.**
Zvyšte **Anti-aliasing** (vyhlazování hran) v okně **Settings** (nastavení) nebo zapněte
**Temporal anti-aliasing** (časové vyhlazování hran; [kapitola 4](04-viewport-and-navigation.md#nastavení)).

**3D pohled je pomalý.**
Snižte **Anti-aliasing**, vypněte **Temporal anti-aliasing**, skryjte okem snímky, které nepotřebujete, a online
koridor udržujte úzký.

**Terén zakrývá kolej.**
Snižte **Terrain opacity** (neprůhlednost terénu) v panelu **Layers** nebo klávesou **V** přepněte do režimu
**X-ray** (rentgen).

**Mohu upravovat geometrii koleje?**
Ano, v návrhu trasy vytvořeném z importované osy: táhněte jeho body vrcholu (PI) a nastavte jejich
poloměry, přechodnice a převýšení (viz [Úprava trasy](12-editing-an-alignment.md)) a v podélném profilu
táhněte jeho výškové body vrcholu (VPI) (viz [Editor podélného profilu a půdorysný
pohled](15-profile-and-plan-view.md)). Importovaný soubor LandXML zůstane, jak byl.

**Mohu exportovat do IFC?**
Ano: **Export IFC…** v nabídce **IFC** na kartě **Model** zapíše soubor IFC 4.3 a zkontroluje ho. Viz
[IFC](26-ifc.md).

**Mohu přehrát druhou jízdu projektu?**
Ano: zvolte ji ve výběru jízdy vlevo v řádku posuvníku na kartě **Timeline**
([kapitola 5](05-kinematic-playback.md#jízdy-seskupené-podle-vozidla)).

**Kam se posílají moje data?**
Klient komunikuje jen s backendem na vašem vlastním počítači (`127.0.0.1`). Backend se připojuje k internetu
jen kvůli online zdrojům, které importujete (data Copernicus v jejich veřejném úložišti, služby ČÚZK,
server OpenStreetMap), a kvůli příkazům `cuzk`. Projekt čte také asistent s umělou inteligencí, pokud jej sami připojíte
([kapitola 8](08-command-line-tools.md#server-mcp-pro-asistenty-s-umělou-inteligencí-experimentální)).

---

Předchozí: [Formáty souborů](09-file-formats.md) · Další: [Obsah](index.md)
