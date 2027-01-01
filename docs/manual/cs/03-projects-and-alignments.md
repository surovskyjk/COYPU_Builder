# 3. Projekty, trasy a základní bod projektu

[Obsah](index.md) · [English](../en/03-projects-and-alignments.md)

**Projekt** je vše, co COYPU Builder v danou chvíli drží: trasy, jízdy vlaků s jejich vlaky a zdroje terénu
a leteckých snímků, které jste importovali. Otevřený je vždy jen jeden projekt. Uchovává jej backend a při
uložení se zapíše do jednoho souboru `<name>.coypub`.

## Jak dostat trasu do projektu

| Máte | Jak jej otevřít | Co získáte |
|---|---|---|
| Projekt COYPU Builder, `.coypub` | **Otevřít…** (`Ctrl+O`), seznam **Nedávné** nebo `--project <file>` při spuštění | Projekt ve stavu, v jakém byl uložen. |
| Projekt programu COYPU s jízdou, `.coypu` | **Otevřít jízdu…** nebo `--project <file>` při spuštění | Nový projekt s trasou, jízdami, zastaveními a vlakem. |
| Trasu LandXML, `.xml` | **Nový** (`Ctrl+N`) a **Z LandXML**, nebo `--project <file>` při spuštění | Nový projekt s trasou, při použití **Nový** i s návrhem, který z ní vznikne. Jízdu nemá, dokud ji [nevypočtete](05-kinematic-playback.md#výpočet-jízd). |
| Soubor IFC 4.3 s trasami, `.ifc` | **Nový** a **Z tras IFC 4.3**, nebo **Importovat trasy IFC…** do otevřeného projektu | Totéž ze souboru IFC ([kapitola 26](26-ifc.md#import-tras)). |
| Zatím nic | **Nový** a **Prázdný** nebo **Ze šablony** | Prázdný projekt, ve kterém trať nakreslíte ([kapitola 13](13-starting-a-design.md)). |

### Otevření jízdy z programu COYPU (`.coypu`)

1. Na kartě **Projekt** klikněte na šipku vedle **Otevřít…** a zvolte **Otevřít jízdu…**.
2. V dialogu **Otevřít jízdu COYPU** vyberte soubor `.coypu` a potvrďte.
3. Pokud má otevřený projekt neuložené změny, odpovězte na otázku *Uložit změny v projektu …?* (viz [Neuložené
   změny](#neuložené-změny)).
4. Počkejte, dokud je zobrazeno okno *Otevírá se …*. Velký projekt může chvíli trvat; klient
   čeká na backend až deset minut.

Builder poté založí nový projekt s názvem *Bez názvu* a ze souboru `.coypu` načte:

- geometrii trasy ze souboru LandXML, který COYPU do projektu vložil;
- každou simulovanou jízdu (čas, staničení a rychlost podél trati), její zastavení a doby jejich pobytu;
- vozidla. Vozidlo, jehož název je ve vestavěném katalogu aplikace Builder, se vykreslí podle katalogu, každé jiné
  jako obecný vlak jeho délky ([kapitola 5](05-kinematic-playback.md#která-jízda-se-přehrává)).

Pokud COYPU trasu optimalizoval (a tím posunul její staničení), Builder sestaví optimalizovanou geometrii
z projektu, jestliže její data projdou sadou kontrol konzistence. Jinak ponechá původní vloženou geometrii,
jízdu na ni převede zpět a oznámí to varováním.

3D pohled vykresluje každou trasu projektu podle jejího druhu dopravy a přehrávání začíná první jízdou
projektu. Trasa železnice nebo tramvaje se kreslí jako kolej s kolejnicemi a pražci, v panelu **Vrstvy**
(Layers) ve skupině **Koleje**. Trasa trolejbusu nebo obslužné komunikace se kreslí jako pás vozovky bez
kolejnic, ve skupině **Komunikace**. Jinou jízdu zvolíte ve výběru jízdy na kartě **Jízda** (Ride) pod
pohledem, nebo klikněte na vlak ve stavovém řádku.

### Otevření trasy LandXML (`.xml`)

Stiskněte **Nový** (`Ctrl+N`), zvolte **Z LandXML**, soubor a jeho souřadnicový systém a stiskněte **Vytvořit**
([kapitola 13](13-starting-a-design.md#dialog-nový-projekt)). Obsahuje-li soubor více tras, vyberete tu, ze
které návrh vznikne.

Soubor LandXML lze také uvést při spuštění klienta. Ze složky `<checkout>`:

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --project <full path>\line.xml
```

Builder založí nový projekt a importuje všechny prvky `<Alignment>` ze souboru: směrové řešení (přímé,
směrové oblouky, přechodnice), výškové řešení (niveletu) a převýšení.

Při takovém spuštění nechá soubor, který nelze importovat, okno prázdné (v panelu **Vrstvy** není
žádná kolej); důvod se vypíše jen do konzole klienta. Takový soubor nejprve zkontrolujte nástrojem pro příkazový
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
| `rail_export` | název aplikace je „Rail“ | Export z programu jiného výrobce pro navrhování železnic. |
| `generic` | cokoli jiného | Čte se podle stejných pravidel. |

Pravidla, na kterých záleží při přípravě souboru:

- **Souřadnicový systém.** Soubor musí uvádět, jaký souřadnicový systém používá: element
  `CoordinateSystem` s atributem `epsgCode` nebo s textem `EPSG:<code>` v atributu `desc` či `name`. Soubor
  bez něj klient odmítne. Na příkazovém řádku jej můžete doplnit volbou `--crs`.
- **Pořadí souřadnic.** LandXML zapisuje každý bod jako *severní souřadnice, východní souřadnice* (N, E).
  Builder se tím řídí.
- **Souřadnice S-JTSK (Křovák).** U systémů s Křovákovým zobrazením (EPSG 5514, 2065, 5513, 5221, 8352, 8353) se
  přijímají oba způsoby zápisu. Jsou-li všechny hodnoty souřadnic v souboru kladné (tradiční zápis Y, X, kde Y
  směřuje na západ a X na jih), Builder čte `E = −second value`, `N = −first value` (E je záporná druhá hodnota,
  N je záporná první hodnota). Jsou-li záporné, jde už o východní a severní souřadnici a použijí se tak, jak
  jsou zapsány.
- **Jednotky.** Element `Units` uvádí délkovou jednotku souboru. Metry, milimetry, centimetry, kilometry, stopy,
  americké zeměměřické stopy, palce a míle se převedou na metry a import jednotku uvede. Jiná jednotka je odmítnuta.
- **Staničení** je v absolutních metrech, počítaných od atributu `staStart` trasy. **Skok staničení** (`StaEquation`)
  mění od svého místa dál staničení, které se zobrazuje a exportuje, a návrh odvozený z trasy ho převezme. Skok, který
  převzít nejde, například protože by staničení klesalo, uvede import ve varování i s jeho polohou.
- **Přechodnice** jsou klotoidy, Blossovy křivky nebo kubické paraboly, podle atributu `spiType` v souboru.
  Přechodnice neznámého typu, nebo kubická parabola, kterou import nedokáže umístit, se počítá jako klotoida,
  a import to uvede jako varování. Každý prvek se umístí do svého
  vlastního počátečního bodu; kde se konec prvku vypočtený aplikací Builder liší od koncového bodu
  zapsaného v souboru o více než 0,01 m, přidá import varování.
- **Výškové oblouky.** `ParaCurve` i `CircCurve` se vyhodnocují jako symetrická parabola.
- **Převýšení** se přebírá z atributu `appliedCant` jako absolutní hodnota v milimetrech. Rozchod koleje je
  výchozí 1435 mm a základna převýšení (vzdálenost styčných kružnic, podle které se převýšení převádí na úhel)
  1500 mm, pokud je soubor neuvádí. Úhel příčného sklonu koleje je `asin(cant / cant base)`, tj. arkussinus
  podílu převýšení a základny převýšení, směrem dovnitř oblouku.

## Souřadnicový systém projektu

Projekt má jeden souřadnicový systém (CRS). Přebírá se z první importované trasy a ukazuje jej stavový řádek,
například *EPSG:5514*. Vše, co se importuje později — terén a letecké snímky —, se při importu
převede do tohoto systému. Výšky se nikdy nepřevádějí; použijí se tak, jak je soubory uvádějí.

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

Základní bod zobrazíte tak, že v panelu **Vrstvy** kliknete na nadpis některé skupiny (**Koleje**, **Terén** nebo
**Snímky**), takže není vybrána žádná jednotlivá položka. Panel **Inspektor** (Inspector) pak ukazuje projekt a
jeho řádek **Základní bod** zní například *E -733000,000 · N -1024800,000 · H 200,000*.

## Prohlížení trasy

1. Klikněte na řádek trasy pod položkou **Koleje** v panelu **Vrstvy**.
2. Přečtěte si panel **Inspektor**.

![Panel Inspektor se zobrazenou trasou: název, druh dopravy, staničení, délka a zaškrtávací políčko idealizovaného výškového řešení](../img/03-inspector-alignment.png)

| Řádek | Význam |
|---|---|
| **Název** | Název trasy. Můžete zadat nový (1 až 120 znaků). |
| **Druh dopravy** | Druh trati: *Železnice*, *Tramvaj*, *Trolejbus* nebo *Obslužná komunikace*. Podle něj se volí meze pro zobrazení **Diagnostika** (kapitola 4). |
| **Staničení** | Počáteční a koncové staničení v km. |
| **Délka** | Délka v metrech. |
| **Podélný profil** (Profile) | Zaškrtávací políčko **Výškové řešení je idealizované**. Zaškrtněte je, když jsou výšky trasy návrhovým přiblížením, a ne zaměřením. Karta **Podélný profil** to pak uvede. Volba `--profile-idealised` nastaví stejné označení při spuštění. |
| **Varování** | Co import u této trasy zaznamenal, je-li co hlásit. |
| **Další vlastnosti** | Otevře další řádky: interní identifikátor trasy a její přesné počáteční a koncové staničení. |

**Zápis staničení.** Každé pole pro staničení je ukazuje v kilometrech, `km 13,306`, a všechny tyto zápisy čte
jako stejné místo: `13,306`, `13.306`, `km 13,306`, `13306` a `13 306 m`. Celé číslo jsou metry, číslo s
desetinnými místy kilometry; je-li uvedena jednotka, rozhoduje ona. Pole ukazuje celé metry, ale uchovává
přesnou hodnotu; tu uvádí jeho nápověda.

Přejmenování trasy nebo změna zaškrtávacího políčka je změnou projektu, kterou je třeba uložit.

## Ukládání a otevírání projektů

| Příkaz | Klávesová zkratka | Co dělá |
|---|---|---|
| **Nový** | `Ctrl+N` | Zavře otevřený projekt a založí prázdný. |
| **Otevřít…** | `Ctrl+O` | Otevře soubor `.coypub`. |
| **Uložit** | `Ctrl+S` | Uloží projekt do jeho souboru. U projektu, který ještě nebyl uložen, se nejprve zeptá na název. |
| **Uložit jako…** | `Ctrl+Shift+S` | Uloží projekt do nového souboru `.coypub`, který se stane souborem projektu. |
| **Zabalit projekt…** | — | Zapíše kopii projektu s připojenými soubory, k odeslání někomu dalšímu ([kapitola 38](38-working-in-a-team.md#zabalení-projektu)). |
| **Otevřít jízdu…** | — | Otevře soubor `.coypu` jako nový projekt. |
| **Nedávné** | — | Uvádí posledních osm projektových souborů; kliknutím soubor otevřete. Soubor, který už neexistuje, se ohlásí jako *… už neexistuje* a ze seznamu se odstraní. |

Pravidla pro název a umístění souboru:

- Název musí končit na `.coypub`; když příponu vynecháte, **Uložit jako…** ji doplní.
- Složka musí existovat a musí ležet **mimo** složku se zdrojovým kódem `<checkout>`.
- Ukládání je odolné proti přerušení: Builder zapíše vedle cílového souboru dočasný soubor a cílový soubor
  nahradí, až když je dočasný soubor kompletní.
- Když se uložení nepodaří, například na plný disk, stojí nad prací zpráva s důvodem, dokud projekt neuložíte.
  Vaše změny zůstávají otevřené; **Uložit znovu** to zkusí ještě jednou a **Uložit jako…** uloží jinam.

Co obsahuje soubor `.coypub`:

- trasy, jízdy a vlaky;
- u každého zdroje importovaného **ze souborů** kopii těchto souborů, pokud je vložen, takže projekt lze otevřít
  i na jiném počítači, nebo odkaz na ně, pokud je připojen odkazem ([kapitola 38](38-working-in-a-team.md));
- u každého **online zdroje** pouze jeho nastavení. Při otevření projektu se z místní mezipaměti vezmou přesně
  ty soubory, které přečetl import. Pokud tam už nejsou, data se stáhnou znovu. Bez připojení k síti se takový
  zdroj otevře jako nedostupný a znovu bude k dispozici, až projekt otevřete se službou v dosahu.

Pokud služba mezitím zveřejnila jiné výšky, otevře se online terén, který se musí stáhnout znovu, také jako
nedostupný: vaše kubatury nebyly vypočítány na nových výškách. Důvod je v okně **Zdroje dat**. Chcete-li nové
výšky použít, importujte terén znovu a pak znovu sestavte koridory ([Terén, který není
dostupný](22-sections-and-earthworks.md#terén-který-není-dostupný)). Chcete-li projekt s online terénem
přenést na jiný počítač bez tohoto rizika, stáhněte listy a importujte je ze souborů.

Pokud otevření projektu vyvolalo varování, stavový řádek uvede *Otevřeno s N varováními – viz Zdroje dat*;
jejich seznam je v okně **Zdroje dat**.

Titulek okna ukazuje název projektu; dokud jsou v projektu neuložené změny, je před ním tečka
(`• name — COYPU Builder`).

### Neuložené změny

Když spustíte **Nový**, **Otevřít…**, **Otevřít jízdu…**, soubor ze seznamu **Nedávné** nebo když zavíráte okno
a projekt má neuložené změny, Builder se zeptá *Uložit změny v projektu <name>?*:

- **Uložit** nejprve uloží a pak pokračuje;
- **Neukládat** pokračuje a změny zahodí;
- **Zrušit** (také `Esc` nebo zavírací tlačítko okna) vrátí do projektu.

### Soubor projektu nahrazený na disku

Zatímco pracujete, může jiný program dát na místo souboru projektu jeho jinou verzi, třeba synchronizovaná složka.
Builder si toho všimne, když se vrátíte do jeho okna, nejpozději však při ukládání. Nový soubor nikdy nepřepíše bez
zeptání.

Když se vrátíte do okna, Builder oznámí, že byl soubor nahrazen:

- **Pokračovat v práci** nic nezmění. Stále vidíte dřívější verzi;
- **Otevřít nový soubor** otevře to, co je na disku teď. Máte-li neuložené změny, Builder se na ně nejprve zeptá.

Při ukládání se nic nezapíše, dokud si nevyberete:

- **Uložit jako…** uloží vaši verzi pod jiným názvem, takže zůstanou obě;
- **Přepsat** dá vaši verzi na místo nového souboru, který se tím ztratí;
- **Zrušit** (také `Esc`) nechá oba soubory, jak jsou, a vaše změny zůstanou neuložené.

Soubor, který byl jen zkopírován zpět se stejným obsahem, žádnou otázku nevyvolá.

### Zachované neuložené změny

Když Builder skončí dřív, než stihnete uložit, například po pádu, ponechá vaše neuložené změny v tomto počítači. Při
dalším spuštění se zeptá, co s nimi:

- **Otevřít je** otevře projekt i se změnami. Dál jsou neuložené: chcete-li je, uložte je. Pokud byl soubor projektu
  mezitím uložen nebo už není na svém místě, projekt se otevře bez souboru, takže se nic novějšího nepřepíše;
- **Smazat je…** se zeptá ještě jednou a pak je smaže natrvalo;
- **Později** je ponechá a zeptá se znovu při dalším spuštění.

Zachované změny se smažou po 30 dnech a drží se jen deset nejnovějších. Samotný soubor projektu se nikdy nezmění.
Změny, kterých jste se vzdali volbou **Neukládat**, se nezachovají.

---

Předchozí: [Rychlý start](02-quick-start.md) · Další:
[Okno, kamery a režimy zobrazení](04-viewport-and-navigation.md)
