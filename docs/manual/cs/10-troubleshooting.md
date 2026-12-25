# 10. Řešení problémů

[Obsah](index.md) · [English](../en/10-troubleshooting.md)

Hlášení jsou níže uvedena tak, jak je aplikace zobrazuje. Některá hlášení backendu a spouštěcích skriptů jsou i
v českém rozhraní anglicky; u nich je český překlad v závorce. Většinu problémů ukazuje okno aplikace jako jednu
větu ve stavovém řádku nebo v okně s hlášením. Podrobnosti najdete v souboru protokolu backendu (pokud jste
aplikaci spustili skriptem `tools\run_dev.ps1`, který vypíše jeho cestu) nebo v konzoli, ze které jste spustili
klienta.

## Spuštění

### Spouštěcí skript skončí chybou

| Hlášení | Co dělat |
|---|---|
| *uv not found; install with: winget install --id astral-sh.uv -e* (nástroj uv nebyl nalezen; nainstalujte ho příkazem …) | Nainstalujte `uv` tímto příkazem, otevřete nové okno PowerShellu a zkuste to znovu. |
| *Godot not installed; run tools\install_godot.ps1 first* (Godot není nainstalován; nejprve spusťte tools\install_godot.ps1) | Spusťte `tools\install_godot.ps1` ([kapitola 1](01-installation.md#nastavení-krok-za-krokem)). |
| *the backend did not publish a discovery record on port 8765 within 60 s* (backend do 60 s nezveřejnil záznam pro vyhledání na portu 8765) | Backend se nespustil. Přečtěte si jeho soubor protokolu, jehož cestu uvádí hlášení i konzole. Obvyklé příčiny: nebylo vytvořeno prostředí backendu ([kapitola 1](01-installation.md#nastavení-krok-za-krokem)) nebo port používá jiný program; spusťte s jiným portem: `tools\run_dev.ps1 -Port 8766`. |

### Stavový řádek nedospěje k „Backend: ready“

| Stav | Význam a co dělat |
|---|---|
| **Backend: spawning**, **connecting**, **handshaking** (spouští se, připojuje se, navazuje spojení) | Klient spouští backend nebo se k němu připojuje. Počkejte; první spuštění po aktualizaci trvá déle. |
| **Backend: reconnecting** | Spojení se přerušilo a klient to zkouší znovu. Pokud backend spustil klient sám, zkusí to pětkrát (po 1, 2, 4, 8 a 10 s) a pak ukáže **Backend: failed**. Pokud se připojil k běžícímu backendu (`run_dev.ps1`, `--attach`), zkouší to tak dlouho, dokud se tento backend nevrátí. |
| **Backend: failed** | Klient to vzdal. Zavřete okno a spusťte aplikaci znovu. Pokud klient nemůže najít `uv`, jeho konzole ukáže *Backend: could not locate the 'uv' executable* (nelze najít spustitelný soubor uv): nainstalujte `uv` ([kapitola 1](01-installation.md)). Klient hledá `uv` v proměnné `PATH` a ve složkách nástroje winget pod `%LOCALAPPDATA%\Microsoft\WinGet`. |
| **Backend: disconnected** | Žádný backend. S volbou `--attach` nejprve nějaký spusťte (`tools\run_dev.ps1` to udělá za vás). |

Hlášení *Backend se restartoval, proto se projekt zavřel.* (s doplněním *Změny od posledního uložení jsou
ztracené.*, pokud byly v projektu neuložené změny) znamená, že se backend zastavil a byl spuštěn znovu; otevřete
projekt znovu.

## Projekty a soubory

| Hlášení | Příčina a co dělat |
|---|---|
| *path must be outside the repository (…)* (cesta musí ležet mimo repozitář) | Pokusili jste se uložit projekt (nebo obálku) do složky se zdrojovým kódem `<checkout>`. Zvolte složku mimo ni, například `${COYPU_DATA}`. |
| *the project file must end in .coypub, got '…'* (projektový soubor musí končit na .coypub) | Dejte souboru příponu `.coypub`. |
| *no such folder: …* (složka neexistuje) | Složka neexistuje; vytvořte ji nebo zvolte jinou. |
| *'…' is not a COYPU Builder project file (…)* (není projektový soubor COYPU Builder) | Soubor není projekt `.coypub`. |
| *'…' is damaged: …* (je poškozen) | Projektový soubor je poškozený (například po nedokončeném kopírování). Použijte zálohu. |
| *'…' was made by a newer COYPU Builder (schema …, this version reads up to …)* (byl vytvořen novější verzí COYPU Builder) | Aktualizujte COYPU Builder ([kapitola 1](01-installation.md#aktualizace)). |
| *… už neexistuje* | Soubor ze seznamu **Nedávné** byl přesunut nebo smazán; ze seznamu se odstraní. |
| *Otevřeno s N varováními – viz Zdroje dat* | Projekt se otevřel, ale něco se nenačetlo úplně, obvykle online zdroj v době, kdy nebyla k dispozici síť. Klikněte na uvedení autorství ve stavovém řádku (nebo stiskněte `Ctrl+Shift+D`) a přečtěte si **Varování projektu**. Online zdroje se vrátí při příštím otevření projektu, kdy bude služba dosažitelná. |
| *Backend neodpověděl včas.* | Otevírání a ukládání čeká až deset minut. U velmi velkých importovaných souborů to zkuste znovu, až skončí jiná práce. |
| *Backend je zaneprázdněn jinou prací; zkuste to, až skončí.* | Ještě běží import. Počkejte na jeho dokončení. |

### Příkaz Otevřít jízdu skončí prázdným projektem

Po neúspěšném **Otevřít jízdu…** Builder ponechá nový prázdný projekt a důvod ukáže ve stavovém řádku. Hlášení
*not a COYPU project file* znamená, že soubor není projekt `.coypu` programu COYPU.

### Po příkazu Otevřít jízdu zůstane časová osa prázdná

Karta **Časová osa** (Timeline) stále uvádí *Chcete-li tu přehrát vlak, vypočítejte jízdy na kartě Animace, nebo
otevřete jízdu COYPU*, přestože se soubor otevřel a kolej je vykreslena: projekt programu COYPU byl uložen bez
jízd a stavový řádek to při otevření oznámil. Vypočtěte je v Builderu: vyberte trasu a klikněte na **Vypočítat
jízdy** na kartě **Animace** ([kapitola 5](05-kinematic-playback.md#výpočet-jízd)).

Jízdy vypočtené v Builderu se neukládají do projektového souboru. Po dalším otevření projektu je vypočtěte znovu.

Vozidlo, které není v katalogu aplikace Builder, není důvodem prázdné časové osy: vykreslí se jako obecný vlak jeho
délky.

### Soubor LandXML zadaný volbou --project nic nezobrazí

Stavový řádek ukazuje **Trasy: žádné**. Důvod se vypíše jen do konzole klienta. Soubor zkontrolujte příkazem
`uv run coypu-builder-backend inspect <file>` ([kapitola
8](08-command-line-tools.md#inspect--kontrola-souboru-landxml)). Nejčastějším důvodem je soubor bez
souřadnicového systému (*file carries no CRS; pass --crs*): doplňte do souboru element `CoordinateSystem` s
atributem `epsgCode`.

## Import terénu a snímků

| Hlášení | Příčina a co dělat |
|---|---|
| *Projekt zatím nemá souřadnicový systém – nejdřív importujte trasu* | Před importem terénu nebo snímků otevřete jízdu nebo trasu. |
| *Online zdroj se ořízne koridorem kolem trasy – nejdřív importujte trasu* | Totéž pro online zdroje. |
| *Není uveden souřadnicový systém – zvolte ho na kroku Nastavení* / *Soubor neuvádí souřadnicový systém – zvolte ho* | V kroku 3 zvolte **Polohový souřadnicový systém**. |
| *V ořezu neleží žádná část těchto dat – zvětšete ořez, nebo zvolte žádný* | Data leží mimo koridor nebo obdélník. Nejprve zkontrolujte **Polohový souřadnicový systém** a **Pořadí souřadnic**; pak ořez zvětšete nebo zvolte **Žádné**. |
| *Některý soubor nelze najít – zvolte ho znovu* | Soubor byl po výběru přesunut nebo smazán. |
| *Backend je zaneprázdněn, zkouší se to znovu…* | Dialog to zkouší znovu sám. |
| *Backend je stále zaneprázdněn – zkuste to za chvíli znovu.* | Zkuste to o něco později. |
| *Import trvá déle, než se čekalo – ještě může skončit; než budete importovat znovu, podívejte se do zdrojů dat* | Nespouštějte hned stejný import znovu; podívejte se do panelu **Vrstvy** (Layers), zda se zdroj objevil. |
| *Backend neodpověděl včas – zkuste to znovu, nebo importujte méně souborů* | Importujte najednou méně souborů nebo použijte užší ořez. |
| *Seznam online zdrojů se nepodařilo získat – backend neodpověděl.* | Počkejte, až stavový řádek ukáže **Backend: ready**, a dialog otevřete znovu. |
| hlášení, které uvádí `uv sync --extra …` | Chybí doplněk backendu. Spusťte celý příkaz `uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx` ve složce `<checkout>\backend` a aplikaci restartujte. Kratší příkaz by odebral ostatní doplňky. |
| *V backendu se něco pokazilo – podrobnosti jsou v protokolu* | Přečtěte si okno konzole backendu. |

U online zdroje, který se stahuje předem, může limit stahování import zastavit dřív, než se cokoli stáhne.
Zvyšte v kroku 3 **Limit stahování** nebo koridor zužte.

## Export obálky

| Hlášení | Co dělat |
|---|---|
| *Nejdřív zvolte, kam se má soubor uložit.* | Vyplňte **Uložit do**. |
| *Soubor musí být uložen mimo složku projektu. Zvolte jinou složku, například Dokumenty.* | Cíl leží uvnitř `<checkout>`. |
| *Zadejte úplnou cestu k souboru včetně složky.* | Zadejte úplnou cestu nebo použijte **Procházet…**. |
| *Poloviční šířka koridoru musí být od 1 do 5000 m.* | Opravte šířku obalové zóny. |
| *Chcete-li omezit rozsah staničení, zvolte jedinou trasu.* | Při více trasách nejprve jednu zvolte v poli **Trasa**. |
| *Staničení Od musí být menší než Do.* | Hodnoty prohoďte nebo opravte. |
| *Zadejte výstupní souřadnicový systém jako číslo EPSG, například 4326, nebo nechte pole prázdné pro výchozí.* | Zadejte jen číslice. |
| *Tento výstupní souřadnicový systém nelze použít. Zadejte kód EPSG rovinného nebo zeměpisného 2D systému, například 4326 nebo 5514, nebo nechte pole prázdné.* | Kód patří výškovému, 3D nebo složenému systému. |
| *Backendu chybí doplněk GIS. Ve složce backend spusťte „uv sync --extra gis --extra mcp --extra ifc --extra pdf --extra xlsx“, restartujte a zkuste to znovu.* | Spusťte příkaz z hlášení, který je stejný jako v [kapitole 1](01-installation.md#nastavení-krok-za-krokem), a aplikaci restartujte. |
| *Projekt nemá trasy k exportu. Nejdřív importujte trasu.* | Nejprve otevřete jízdu nebo trasu. |

## Karta Podélný profil

| Hlášení | Co dělat |
|---|---|
| *Importujte trasu, ukáže se podélný řez terénem* | Projekt nemá žádnou trasu. |
| *Tuto trasu nepokrývá žádný terén – importujte terén, aby byl vidět* | Importujte terén ([kapitola 6](06-terrain-and-imagery.md)). |
| *Tuto trasu pokrývá jen model povrchu (…) – pro zářez a násyp importujte terén bez staveb a porostu* | Copernicus GLO-30 ani jiný digitální model povrchu se pro zářezy a násypy nepoužívá. Importujte holý terén (digitální model reliéfu), například ČÚZK DMR 5G nebo DMR 4G. |
| *Podélný řez terénem se nepodařilo spočítat* | Klikněte na **Zkusit znovu**. |

## Otázky a odpovědi

**Mezerník, šipky nebo klávesa V nic nedělají.** Fokus má textové pole, nebo je otevřen dialog či nabídka.
Klikněte do 3D pohledu a zkuste to znovu.

**Kolej v dálce vypadá zubatě nebo se mihotá.** Zvyšte **Vyhlazování hran** v okně **Nastavení** nebo zapněte
**Časové vyhlazování hran** ([kapitola 4](04-viewport-and-navigation.md#nastavení)).

**3D pohled je pomalý.** Snižte **Vyhlazování hran**, vypněte **Časové vyhlazování hran**, skryjte okem snímky,
které nepotřebujete, a online koridor udržujte úzký.

**Terén zakrývá kolej.** Snižte **Neprůhlednost terénu** v panelu **Vrstvy** nebo klávesou `V` přepněte do
režimu **Rentgen**.

**Mohu upravovat geometrii koleje?** Ano, v návrhu vytvořeném z importované trasy: táhněte jeho vrcholy (PI) a
nastavte jejich poloměry, přechodnice a převýšení (viz [Úprava trasy](12-editing-an-alignment.md)) a v podélném
profilu táhněte lomy nivelety (VPI) (viz [Editor podélného profilu a půdorysný
pohled](15-profile-and-plan-view.md)). Importovaný soubor LandXML zůstane beze změny.

**Mohu exportovat do IFC?** Ano: **Exportovat IFC…** v nabídce **IFC** na kartě **Model** zapíše soubor IFC 4.3
a zkontroluje ho. Viz [IFC](26-ifc.md).

**Mohu přehrát druhou jízdu projektu?** Ano: zvolte ji ve výběru jízdy vlevo na liště jízdy na kartě **Časová
osa** ([kapitola 5](05-kinematic-playback.md#jízdy-seskupené-podle-vozidla)).

**Kam se posílají moje data?**
Klient komunikuje jen s backendem na vašem vlastním počítači (`127.0.0.1`). Backend se připojuje k internetu
jen kvůli online zdrojům, které importujete (data Copernicus v jejich veřejném úložišti, služby ČÚZK,
server OpenStreetMap), a kvůli příkazům `cuzk`. Projekt čte také asistent s umělou inteligencí, pokud jej sami připojíte
([kapitola 8](08-command-line-tools.md#server-mcp-pro-asistenty-s-umělou-inteligencí-experimentální)).

---

Předchozí: [Formáty souborů](09-file-formats.md) · Další: [Obsah](index.md)
