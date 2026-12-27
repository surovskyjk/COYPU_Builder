# 3. Projekty, trasy a základní bod projektu

[Obsah](index.md) · [English](../en/03-projects-and-alignments.md)

**Projekt** je vše, co COYPU Builder v danou chvíli drží: trasy, jízdy vlaků s jejich vlaky a zdroje terénu
a leteckých snímků, které jste importovali. Otevřený je vždy jen jeden projekt. Uchovává jej backend a při
uložení se zapíše do jednoho souboru `<name>.coypub`.

## Jak dostat trasu do projektu

| Máte | Jak jej otevřít | Co získáte |
|---|---|---|
| Projekt COYPU Builder, `.coypub` | **Open…** (otevřít, **Ctrl+O**), seznam **Recent** (naposledy otevřené) nebo `--project <file>` při spuštění | Projekt ve stavu, v jakém byl uložen. |
| Projekt programu COYPU s jízdou, `.coypu` | **Open run…** (otevřít jízdu) nebo `--project <file>` při spuštění | Nový projekt s trasou, jízdami, zastaveními a vlakem. |
| Trasu LandXML, `.xml` | **New** (nový, **Ctrl+N**) a **From LandXML** (z LandXML), nebo `--project <file>` při spuštění | Nový projekt s trasou, při použití **New** i s návrhem, který z ní vznikne. Jízdu nemá, dokud ji [nevypočtete](05-kinematic-playback.md#výpočet-jízd). |
| Soubor IFC 4.3 s trasami, `.ifc` | **New** a **From IFC 4.3 alignments** (z tras IFC 4.3), nebo **Import IFC alignments…** do otevřeného projektu | Totéž ze souboru IFC ([kapitola 26](26-ifc.md#import-os)). |
| Zatím nic | **New** a **Blank** (prázdný) nebo **From a template** (ze šablony) | Prázdný projekt, ve kterém trať nakreslíte ([kapitola 13](13-starting-a-design.md)). |

### Otevření jízdy z programu COYPU (`.coypu`)

1. Klikněte na **Open run…** ve skupině **File** (soubor).
2. V dialogu **Open a COYPU run** (otevřít jízdu COYPU) vyberte soubor `.coypu` a potvrďte.
3. Pokud má otevřený projekt neuložené změny, odpovězte na otázku *Save changes to …?* (uložit změny v …?;
   viz [Neuložené změny](#neuložené-změny)).
4. Počkejte, dokud je zobrazeno okno *Opening …* (otevírá se …). Velký projekt může chvíli trvat; klient
   čeká na backend až deset minut.

Builder poté založí nový projekt s názvem *Untitled* (bez názvu) a ze souboru `.coypu` načte:

- geometrii trasy ze souboru LandXML, který COYPU do projektu vložil;
- každou simulovanou jízdu (čas, staničení a rychlost podél trati), její zastavení a doby jejich pobytu;
- vozidla. Vozidlo, jehož název je ve vestavěném katalogu aplikace Builder, se vykreslí podle katalogu, každé jiné
  jako obecný vlak jeho délky ([kapitola 5](05-kinematic-playback.md#která-jízda-se-přehrává)).

Pokud COYPU trasu optimalizoval (a tím posunul její staničení), Builder sestaví optimalizovanou geometrii
z projektu, jestliže její data projdou sadou kontrol konzistence. Jinak ponechá původní vloženou geometrii,
jízdu na ni zpětně namapuje a oznámí to varováním.

3D pohled vykresluje každou trasu projektu podle jejího režimu a začíná jeho první jízdou. Trasa
těžké železnice nebo tramvaje se kreslí jako kolej s kolejnicemi a pražci, v panelu **Layers** (vrstvy) pod
**Track**. Trolejbusová nebo silniční trasa se kreslí jako silnice, pás vozovky bez kolejnic, pod **Road**.
Jinou jízdu zvolíte ve výběru jízdy na kartě **Timeline** (časová osa).

### Otevření trasy LandXML (`.xml`)

Stiskněte **New** (**Ctrl+N**), zvolte **From LandXML**, soubor a jeho souřadnicový systém a stiskněte **Create**
(vytvořit; [kapitola 13](13-starting-a-design.md#dialog-new-project-nový-projekt)). Obsahuje-li soubor více tras,
vyberete tu, ze které návrh vznikne.

Soubor LandXML lze také uvést při spuštění klienta. Ze složky `<checkout>`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --project <full path>\line.xml
```

Builder založí nový projekt a importuje všechny prvky `<Alignment>` ze souboru: směrové řešení (přímé,
směrové oblouky, přechodnice), výškové řešení (niveletu) a převýšení.

Při takovém spuštění nechá soubor, který nelze importovat, okno prázdné (stavový řádek ukazuje **Alignments: none**, tj. trasy:
žádné); důvod se vypíše jen do konzole klienta. Takový soubor nejprve zkontrolujte nástrojem pro příkazový
řádek, který důvod vypíše přímo:

```powershell
cd <checkout>\backend
uv run coypu-builder-backend inspect <full path>\line.xml
```

Jeho výstup popisuje kapitola [Nástroje backendu pro příkazový řádek](08-command-line-tools.md).

## Co Builder z LandXML čte

Builder čte trasy LandXML 1.2: `Alignment` / `CoordGeom` s prvky `Line`, `Curve` a `Spiral`, výškové řešení
(`Profile` / `ProfAlign` s prvky `PVI`, `ParaCurve`, `CircCurve`) a blok `Cant`. Podle názvu v elementu
`Application` v záhlaví souboru rozpozná, který program soubor zapsal, a přizpůsobí několik podrobností:

| Dialekt (jak jej vypíše `inspect`) | Rozpoznán podle | Poznámka |
|---|---|---|
| `coypu_feeder` | název aplikace obsahuje „feeder“ | Soubory zapsané programem COYPU Feeder. |
| `coypu` | název aplikace je „COYPU“ | Soubory zapsané programem COYPU. |
| `rail_export` | název aplikace je „Rail“ | Export z železničního návrhového programu třetí strany. |
| `generic` | cokoli jiného | Čte se podle stejných pravidel. |

Pravidla, na kterých záleží při přípravě souboru:

- **Souřadnicový systém.** Soubor musí uvádět, jaký souřadnicový systém používá: element
  `CoordinateSystem` s atributem `epsgCode` nebo s textem `EPSG:<code>` v atributu `desc` či `name`. Soubor
  bez něj klient odmítne. Na příkazovém řádku jej můžete doplnit volbou `--crs`.
- **Pořadí souřadnic.** LandXML zapisuje každý bod jako *severní souřadnice, východní souřadnice*
  (northing easting). Builder se tím řídí.
- **Souřadnice S-JTSK (Křovák).** U systémů Křovák (EPSG 5514, 2065, 5513, 5221, 8352, 8353) se přijímají
  oba způsoby zápisu. Jsou-li všechny hodnoty souřadnic v souboru kladné (tradiční zápis Y, X, kde Y
  směřuje na západ a X na jih), Builder čte `E = −second value`, `N = −first value` (E je záporná druhá
  hodnota, N je záporná první hodnota). Jsou-li záporné, jde už o východní a severní souřadnici a použijí
  se tak, jak jsou zapsány.
- **Staničení** je v absolutních metrech, počítaných od atributu `staStart` trasy.
- **Přechodnice** jsou klotoidy, Blossovy křivky nebo kubické paraboly, podle atributu `spiType` v souboru.
  Přechodnice neznámého typu, nebo kubická parabola, kterou import nedokáže umístit, se počítá jako klotoida,
  a import to uvede jako varování. Každý prvek se umístí do svého
  vlastního počátečního bodu; kde se konec prvku vypočtený aplikací Builder liší od koncového bodu
  zapsaného v souboru o více než 0,01 m, přidá import varování.
- **Zakružovací oblouky.** `ParaCurve` i `CircCurve` se vyhodnocují jako symetrická parabola.
- **Převýšení** se přebírá z atributu `appliedCant` jako absolutní hodnota v milimetrech. Rozchod koleje je
  výchozí 1435 mm a základna převýšení (vzdálenost podpor kolejnic, pomocí které se převýšení převádí na
  úhel) 1500 mm, pokud je soubor neuvádí. Úhel naklopení koleje je `asin(cant / cant base)`, tj. arkussinus
  podílu převýšení a základny převýšení, směrem dovnitř oblouku.

## Souřadnicový systém projektu

Projekt má jeden souřadnicový systém (CRS). Přebírá se z první importované trasy a ukazuje jej stavový
řádek, například **CRS: EPSG:5514**. Vše, co se importuje později — terén a letecké snímky —, se při
importu převede do tohoto systému. Výšky se nikdy nepřevádějí; použijí se tak, jak je soubory uvádějí.

## Základní bod projektu

Národní souřadnicové sítě používají velmi velké souřadnice: bod v S-JTSK leží stovky kilometrů od počátku
systému. 3D grafický engine počítá s čísly, jejichž přesnost je pro takové hodnoty příliš hrubá, a kolej
vykreslená v takových souřadnicích by se viditelně chvěla. COYPU Builder tomu předchází stejně jako
software pro BIM:

- Při importu první trasy zvolí Builder pro projekt jeden vztažný bod: začátek této trasy, s východní
  souřadnicí, severní souřadnicí i výškou zaokrouhlenými na 100 m. To je **základní bod projektu**
  (Project Base Point).
- Backend uchovává všechny souřadnice v plné přesnosti. Jen to, co se posílá do 3D pohledu, je vyjádřeno
  relativně k základnímu bodu, takže pohled pracuje s malými čísly.
- Základní bod nenastavujete ani neposouváte. Soubory, které Builder zapisuje pro jiné programy (obálka
  koridoru), obsahují skutečné souřadnice, ne souřadnice pohledu.

Základní bod zobrazíte tak, že v panelu **Layers** kliknete na nadpis některé skupiny (**Track** — kolej,
**Terrain** — terén nebo **Imagery** — snímky), aby nebyla vybrána žádná jednotlivá položka. Panel
**Inspector** (inspektor) pak ukazuje projekt a jeho řádek **Base point** (základní bod) zní například
*E -733000.000 · N -1024800.000 · H 200.000*.

## Prohlížení trasy

1. Klikněte na řádek trasy pod položkou **Track** v panelu **Layers**.
2. Přečtěte si panel **Inspector**.

![Panel Inspector se zobrazenou trasou: název, druh dopravy, staničení, délka a zaškrtávací políčko idealizovaného výškového řešení](../img/03-inspector-alignment.png)

| Řádek | Význam |
|---|---|
| **Name** (název) | Název trasy. Můžete zadat nový (1 až 120 znaků). |
| **Mode** (druh dopravy) | Druh trati: *Heavy rail* (železnice), *Tram* (tramvaj), *Trolleybus* (trolejbus) nebo *Service road* (obslužná komunikace). Určuje meze zobrazení Diagnostics (kapitola 4). |
| **Stations** (staničení) | Počáteční a koncové staničení v km. |
| **Length** (délka) | Délka v metrech. |
| **Profile** (výškové řešení) | Zaškrtávací políčko **Vertical profile is idealised** (výškové řešení je idealizované). Zaškrtněte je, když jsou výšky trasy návrhovým přiblížením, a ne zaměřením. Karta **Profile** to pak uvede. Volba `--profile-idealised` nastaví stejné označení při spuštění. |
| **Warnings** (varování) | Co import u této trasy zaznamenal, pokud vůbec něco. |
| **Details ▸** (podrobnosti) | Otevře další řádky: interní identifikátor trasy a její přesné počáteční a koncové staničení. |

**Zápis staničení.** Každé pole pro staničení je ukazuje v kilometrech, `km 13.306`, a všechny tyto zápisy čte jako
stejné místo: `13.306`, `km 13.306`, `13306` a `13 306 m`. Celé číslo jsou metry, číslo s desetinnými místy
kilometry; je-li uvedena jednotka, rozhoduje ona. Pole ukazuje celé metry a drží přesnou hodnotu, kterou uvádí jeho
nápověda.

Přejmenování trasy nebo změna zaškrtávacího políčka mění projekt, který se tím stane neuloženým.

## Ukládání a otevírání projektů

| Příkaz | Klávesová zkratka | Co dělá |
|---|---|---|
| **New** (nový) | **Ctrl+N** | Zavře otevřený projekt a založí prázdný. |
| **Open…** (otevřít) | **Ctrl+O** | Otevře soubor `.coypub`. |
| **Save** (uložit) | **Ctrl+S** | Uloží projekt do jeho souboru. Projekt, který ještě nebyl uložen, se nejprve zeptá na název. |
| **Save As…** (uložit jako) | **Ctrl+Shift+S** | Uloží projekt do nového souboru `.coypub`, který se stane souborem projektu. |
| **Pack project…** (zabalit projekt) | — | Zapíše kopii projektu s připojenými soubory, k odeslání někomu dalšímu ([kapitola 38](38-working-in-a-team.md#zabalení-projektu)). |
| **Open run…** (otevřít jízdu) | — | Otevře soubor `.coypu` jako nový projekt. |
| **Recent** (naposledy otevřené) | — | Uvádí posledních osm projektových souborů; kliknutím soubor otevřete. Soubor, který už neexistuje, se ohlásí jako *… no longer exists* (… už neexistuje) a ze seznamu se odstraní. |

Pravidla pro název a umístění souboru:

- Název musí končit na `.coypub`; když příponu vynecháte, **Save As…** ji doplní.
- Složka musí existovat a musí ležet **mimo** složku se zdrojovým kódem `<checkout>`.
- Ukládání je odolné proti přerušení: Builder zapíše vedle cílového souboru dočasný soubor a cílový soubor
  nahradí, až když je dočasný soubor kompletní.

Co obsahuje soubor `.coypub`:

- trasy, jízdy a vlaky;
- u každého zdroje importovaného **ze souborů** kopii těchto souborů, pokud je vložen, takže projekt lze otevřít
  i na jiném počítači, nebo odkaz na ně, pokud je připojen odkazem ([kapitola 38](38-working-in-a-team.md));
- u každého **online zdroje** pouze jeho nastavení. Při otevření projektu se z místní mezipaměti vezmou přesně
  ty soubory, které přečetl import. Pokud tam už nejsou, data se stáhnou znovu. Bez připojení k síti se pak
  takový zdroj otevře jako nedostupný a vrátí se při příštím otevření projektu, kdy bude služba dosažitelná.

Pokud služba mezitím zveřejnila jiné výšky, otevře se online terén, který se musí stáhnout znovu, také jako
nedostupný: vaše kubatury nebyly spočítány na nových výškách. Důvod je v okně **Data sources**. Chcete-li nové
výšky použít, importujte terén znovu a pak znovu sestavte koridory
([Terén, který není dostupný](22-sections-and-earthworks.md#teren-ktery-neni-dostupny)). Chcete-li projekt
s online terénem přenést na jiný počítač bez tohoto rizika, stáhněte listy a importujte je ze souborů.

Pokud otevření projektu vyvolalo varování, stavový řádek uvede *Opened with N warnings — see Data sources*
(otevřeno s N varováními — viz Data sources); jejich seznam je v okně **Data sources** (zdroje dat,
kapitola 6).

Titulek okna ukazuje název projektu; dokud jsou v projektu neuložené změny, je před ním tečka
(`• name — COYPU Builder`).

### Neuložené změny

Když spustíte **New**, **Open…**, **Open run…**, soubor ze seznamu **Recent** nebo zavíráte okno a projekt
má neuložené změny, Builder se zeptá *Save changes to <name>?* (uložit změny v <name>?):

- **Save** (uložit) nejprve uloží a pak pokračuje;
- **Don't Save** (neukládat) pokračuje a změny zahodí;
- **Cancel** (zrušit; také **Esc** nebo zavírací tlačítko okna) vrátí do projektu.

---

Předchozí: [Rychlý start](02-quick-start.md) · Další:
[Okno, kamery a režimy zobrazení](04-viewport-and-navigation.md)
