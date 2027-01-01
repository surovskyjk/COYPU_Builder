# COYPU Builder — uživatelská příručka

[English](../en/index.md) · [Volba jazyka](../README.md)

## Co je COYPU Builder

COYPU Builder je 3D nástroj pro návrh tratí a ulic: železnic, tramvají, trolejbusových ulic a obslužných
komunikací. Začnete trasou (LandXML nebo IFC), projektem programu COYPU s jízdami vlaků (`.coypu`) nebo úplně od
nuly a navrhnete trať, její kolej i to, co stojí kolem ní. Vlaky po ní pak jezdí ve 3D, ve správný čas na správném
místě, s převýšením a sklonem.

Co s ním dnes můžete dělat:

- **Prohlížet a přehrávat**: vidět trať ve 3D, v půdorysu a v podélném profilu, počítat jízdy vlaků a přehrávat je
  (kapitoly [4](04-viewport-and-navigation.md), [5](05-kinematic-playback.md) a [15](15-profile-and-plan-view.md));
- **Doplnit okolí**: terén, snímky, budovy, vegetaci, vodu, výkresy a modely
  ([6](06-terrain-and-imagery.md), [9](09-file-formats.md));
- **Navrhovat trasy**: nakreslit nebo odvodit návrh, upravovat jeho půdorys, podélný profil a převýšení a přidávat
  souběžné koleje ([12](12-editing-an-alignment.md), [13](13-starting-a-design.md), [16](16-parallel-tracks.md));
- **Navrhovat trať kolem nich**: výhybky a křížení ([21](21-junctions.md)), příčné řezy a zemní práce
  ([22](22-sections-and-earthworks.md)), mosty, tunely, propustky a zdi ([19](19-structures.md)), nástupiště,
  trakční vedení, přejezdy, návěstidla a značky ([18](18-library-and-placement.md), [20](20-systems.md)) a kabely
  ([37](37-cables.md));
- **Kontrolovat, počítat a porovnávat**: kontroly podle balíčku pravidel ([17](17-checks.md)), výměry a náklady
  ([24](24-quantities-and-cost.md)), varianty a stavební etapy ([14](14-history-and-variants.md));
- **Předávat výsledky**: výkresové listy ([25](25-drawings.md)), IFC ([26](26-ifc.md)), DXF
  ([9](09-file-formats.md)), sestavy, připomínky k revizi ([27](27-review-topics.md)), obrázky a video
  ([28](28-presentation-and-output.md)) a prohlídku ve virtuální realitě ([30](30-vr-review.md)).

Aplikace má dvě části, které se spouštějí společně:

- **klient** — aplikace v Godotu 4.7: okno, 3D pohled, kamery a panely;
- **backend** — služba v Pythonu 3.13: čte soubory, počítá geometrii a uchovává projekt. Backend funguje
  i samostatně jako program pro příkazový řádek.

> **Vývojové sestavení.** COYPU Builder je v rané fázi vývoje. Nemá instalátor ani zveřejněné vydání: spouští se
> ze zdrojového kódu, jak popisuje kapitola 1. Příručka popisuje jen to, co v kódu dnes funguje. Uživatelské
> rozhraní je české nebo anglické ([Nastavení](04-viewport-and-navigation.md#nastavení)). Příručka jmenuje
> příkazy, panely a volby tučně a přesně tak, jak je ukazuje české rozhraní; u karet a panelů je v každé
> kapitole jednou v závorce i anglický název. Snímky obrazovky zatím ukazují anglické popisky.

## Místo v rodině COYPU

| Krok | Nástroj | Co předává dál |
|---|---|---|
| 1 | **COYPU Feeder** | Trasu ve formátu LandXML 1.2 vytvořenou z železničních tratí OpenStreetMap. |
| 2 | **COYPU** | Převýšení, průběh dovolené rychlosti a simulaci jízdy vlaku, uložené jako projekt `.coypu`. |
| 3 | **COYPU Builder** | Čte trasu LandXML nebo projekt `.coypu`; navrhujete v něm trať a vidíte ji i s jízdami ve 3D. |

COYPU Builder čte LandXML zapsané programy COYPU Feeder a COYPU a projektový soubor `.coypu` programu COYPU.
Tyto soubory nemění. Jeho vlastní projektový soubor má příponu `.coypub` (viz
[Formáty souborů](09-file-formats.md)).

## Obsah

1. [Zprovoznění ze zdrojového kódu](01-installation.md) — požadavky, první spuštění, kde jsou nastavení a
   data, aktualizace, odstranění
2. [Rychlý start](02-quick-start.md) — jedno celé první sezení s ukázkovou jízdou
3. [Projekty, trasy a základní bod projektu](03-projects-and-alignments.md) — otevírání `.coypub`, `.coypu` a
   LandXML, souřadnicové systémy, ukládání
4. [Okno, kamery a režimy zobrazení](04-viewport-and-navigation.md) — pás karet, panely, stavový řádek,
   kamery Volně, Od trati, Z kabiny a Čelo, kabina řidiče, kruhová nabídka pravého tlačítka, režimy zobrazení, jména ve 3D pohledu, nastavení
5. [Přehrávání jízdy vlaku](05-kinematic-playback.md) — výpočet jízd, výběr jízdy, časová osa,
   zastavení, rychlost přehrávání, klávesy
6. [Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md) — import souborů a online
   zdrojů, vrstvy, katastrální mapa, uvádění autorství dat, karta Podélný profil
7. [Obálka koridoru a mapové listy ČÚZK](07-corridor-envelope.md) — export obalového polygonu, vyhledání a
   stažení mapových listů pokrývajících trať
8. [Nástroje backendu pro příkazový řádek](08-command-line-tools.md) — všechny příkazy programu
   `coypu-builder-backend` a server pro asistenty s umělou inteligencí
9. [Formáty souborů](09-file-formats.md) — všechny soubory, které aplikace čte a zapisuje
10. [Řešení problémů](10-troubleshooting.md) — chybová hlášení, časové limity, otázky a odpovědi
11. [Klávesnice](11-keyboard.md) — oblasti okna, přepínání mezi nimi klávesou `F6` a klávesy každé z nich
12. [Úprava trasy](12-editing-an-alignment.md) — návrh z importu, tažení PI, hodnoty v Inspektoru, zachování
    staničení, vracení změn
13. [Začátek návrhu](13-starting-a-design.md) — způsoby, jak začít nový projekt, šablony projektu, kreslení návrhu, body PI a VPI v CSV
14. [Historie, varianty a stavební etapy](14-history-and-variants.md) — karta Historie a přechod na změnu,
    přepínač variant, dialogy Varianty, Porovnat varianty a Etapy výstavby, stav, etapa a vlastnosti objektu
    návrhu
15. [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md) — tažení VPI, pásy pod profilem,
    půdorysný pohled a jeho popisy, sdílený kurzor
16. [Souběžné koleje](16-parallel-tracks.md) — přidání odvozené koleje, osová vzdálenost a rozšíření, zamčené úchyty, odpojení
17. [Kontroly](17-checks.md) — balíčky pravidel a ukázkové balíčky, spuštění kontrol, průběžné kontroly při
    úpravách, seznam nálezů, kontroly v pohledu a v pásech, traťová rychlost návrhu
18. [Knihovna a umísťování objektů](18-library-and-placement.md) — panel knihovny, import modelu, umístění jednoho
    objektu, řada podél koleje, rozptýlení v ploše, úchyty, objekty sledující úpravu koleje
19. [Stavební objekty](19-structures.md) — umístění mostu, tunelu, propustku nebo zdi dvěma kliknutími, vliv na
    zemní práce, profil a pásy, jak objekty sledují úpravu návrhu
20. [Systémy podle pravidla](20-systems.md) — příkazy, umístění trakčního vedení, nástupiště,
    trolejbusových vodičů nebo přejezdu podle pravidla, náhled, tažené nástupiště, oddíl pravidla v Inspektoru
21. [Výhybky a křížení](21-junctions.md) — rodiny spojení a jejich import, umístění výhybek, kolejových spojek,
    křížení a křižovatkových výhybek, Inspektor, označená spojení, značky v půdorysu, kontrola topologie
22. [Příčné řezy a zemní práce](22-sections-and-earthworks.md) — úseky řezů, parametry řezu a soubor řezu,
    sestavení koridoru, zastaralý koridor, panel příčného řezu, řádek Kubatury
23. [Měření](23-measure.md) — vzdálenosti, lomené čáry, plochy a staničení, odsazení a výška bodu na návrhu,
    přichytávání, zadaná délka a úhel, kopírování výsledků
24. [Výkaz výměr a náklady](24-quantities-and-cost.md) — výpočet výměr, panel výměr s jeho seskupením a filtry,
    ceníky a rozpočet, výběr objektů řádku v pohledu
25. [Výkresy](25-drawings.md) — karta Výkresy, stránka listů a seznam listů, přibližování a posun listu, vytvoření
    sady podle definice sady výkresů, export PDF, DXF a SVG, import šablon
26. [IFC](26-ifc.md) — export IFC 4.3 a jeho volby, ověření a `ifc validate`, třída IFC objektu a její přepsání,
    import tras z IFC a jejich nový import, modely IFC jako okolí
27. [Připomínky k revizi](27-review-topics.md) — přidání připomínky z pohledu, panel připomínek, komentáře,
    přechod do pohledu, import a export souborů BCF i s otevřenými nálezy z kontrol
28. [Prezentace a výstupy](28-presentation-and-output.md) — prezentační vzhled, slunce, panel Výstup, snímky,
    panoramata 360°, kamerové dráhy a jejich náhled, video jako řada obrázků PNG
29. [Vykreslování v Blenderu](29-offline-rendering.md) — instalace Blenderu, podporované verze, fotorealistické
    snímky, panoramata a kamerové dráhy, kódování do MP4, soukromí
30. [Prohlídka ve virtuální realitě](30-vr-review.md) — prvních pět minut, co dělá které tlačítko, když VR
    nezačne, panel, kabina, chůze a model na stole, měření a poznámky, nastavení pohodlí, záznam doby vykreslování
    snímků
31. [Zdvoukolejnění úseku trati](31-doubling-a-section.md) — návod: druhá kolej, spojky, výhybka a vlečka,
    zastávka, trakční vedení a návěstidla, nový most, etapy, ceny, výkresy, varianta, jízdy a kontroly
32. [Tramvajová trať od prázdného projektu](32-a-tram-line.md) — návod: dvoukolejná tramvajová trať se zastávkou,
    výhybka do odbočky přes křížení, příčná ulice, trolejové vedení, trolejbusová spojka a obslužná komunikace, pak
    etapy, rozpočet, výkresy a kontroly
33. [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md) — import balíčku a jeho konflikty,
    nástupiště různých výšek, brána trakčního vedení nad dvěma kolejemi, stožáry mimo objekty, návěstidla podle
    druhu, kilometrovníky, barvy značek a dvoukolejný řez
34. [Cíle řezu a výběr v koridoru](34-targets-and-picking.md) — body, které sledují čáru, plocha, na které končí
    svahy úseku, kliknutí na koridor nebo do příčného řezu, jeho určující parametry v Inspektoru, výběr objektu
35. [České balíčky a odkud pocházejí jejich hodnoty](35-czech-pack.md) — balíčky dodávané s aplikací, zdroje
    jejich hodnot u parametru řezu, pod nálezem a v okně Podrobnosti balíčku…, průjezdné průřezy a stavební
    pravidla, která kontrolují
36. [Materiály a textury](36-materials-and-textures.md) — import obrázku, jeho velikost a mapování, použití pro
    povrch nebo objekt, ukázkové materiály
37. [Kabely a jejich zapojení](37-cables.md) — trasa ve výkopu, ve žlabu, v chráničkách nebo na sloupech,
    rozvaděče a šachty, připojení objektů k rozvaděči, tabulka a kontroly, schéma zapojení na listu
38. [Práce v týmu](38-working-in-a-team.md) — vložené a připojené soubory, okno Odkazy a stavy souborů,
    pojmenované složky, rozdělení práce, zabalení projektu
39. [Jízdní řády](39-timetables.md) — linkový a vozový jízdní řád jako tabulky, zápis a vkládání, výkony,
    kontrola, spoje jako vlaky, tabulkové soubory a GTFS
40. [Jak je to přesné?](40-accuracy.md) — k čemu čísla stačí, délky v mapě a ve skutečnosti, výškové systémy,
    vytyčovací tabulka
41. [Průvodce](41-walkthrough.md) — lekce průvodce, který je v aplikaci: rozhlédnutí, vlastní trasa, řez a objemy,
    co stojí podél trasy, vlaky a jízdní řády, výkresy a exporty, VR
42. [Odvodnění](42-drainage.md) — příkopy koridoru, trubky, trativody, šachty a vyústění, jejich výšky a sklony, tabulka
    a kontroly

---

Další: [Zprovoznění ze zdrojového kódu](01-installation.md)
