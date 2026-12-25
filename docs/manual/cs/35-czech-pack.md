# 35. České balíčky a odkud pocházejí jejich hodnoty

[Obsah](index.md) · [English](../en/35-czech-pack.md)

Aplikace obsahuje čtyři katalogové balíčky se skutečnými hodnotami: `cz_rail`, příčné řezy, položky, sestavy,
pravidla rozmístění a balíček pravidel pro českou železnici, `cz_street`, dopravní a tramvajové značky (viz
[Uliční balíček](#uliční-balíček)), a `cz_tram` a `cz_trolleybus`, každý s jedním balíčkem pravidel. Každá hodnota
v nich uvádí svůj zdroj, český předpis nebo normu s vydáním a článkem, nebo říká, že ji žádný citovaný zdroj
neuvádí. Tato kapitola první balíček importuje a ukazuje, kde aplikace zdroje zobrazuje: u parametru řezu, pod
nálezem kontroly a v okně **Pack details…**. Potom uvádí [stavební pravidla](#stavební-pravidla), která balíčky
kontrolují, s jejich hodnotami.

Citované dokumenty nejsou součástí aplikace. Hodnoty byly přečteny z vydání, která balíček uvádí. Než se na
hodnotu spolehnete, ověřte ji podle platného vydání.

## Import přiloženého balíčku

![Dialog Import pack s otevřenou nabídkou Bundled vedle Choose…, ve které jsou CZ heavy rail (cz_rail), Czech street and tram signs (cz_street), CZ tram (cz_tram), CZ trolleybus (cz_trolleybus) a Example materials (example_materials)](../img/35-bundled-menu.png)

Příručka zatím popisuje anglické rozhraní, proto uvádíme anglické popisky.

1. Stiskněte **Import pack…** (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md#import-balíčku)).
2. Stiskněte **Bundled ▾** vedle **Choose…**. Nabídka uvádí balíčky přiložené k aplikaci podle názvu; když nad
   položku najedete ukazatelem, ukáže její popis.
3. Vyberte **CZ heavy rail (cz_rail)**. Dialog balíček přečte a ukáže jeho souhrn.
4. Zaškrtněte **Make its rule packs active**, aby se `CZ heavy rail` stal balíčkem pravidel pro železnici
   (heavy rail), a stiskněte **Import**.

![Souhrn přiloženého balíčku: 8 řezů, 74 položek, 2 sestavy, 7 pravidel rozmístění a 1 balíček pravidel pro heavy rail, se zaškrtnutým Make its rule packs active](../img/35-bundled-summary.png)

Import je stejný jako import každého balíčku: jeden příkaz, který vrátí **Undo**, a balíček se zkopíruje do
projektu. Soubor `README.md` balíčku uvádí jeho soubory, zdroje hodnot, hodnoty ponechané jako typické a otevřené
body.

## Co balíček obsahuje

| Druh | Co |
|---|---|
| Příčné řezy | jednokolejná trať na čtyřech typech kolejnic a pražců, dvoukolejná na dvou a staniční koleje s nástupištěm 550 mm a 760 mm |
| Položky a sestavy | deska, zastřešení, přístřešek, zábradlí a vodicí linie nástupiště, zarážedlo, námezník, osvětlovací stožár, návěsti a návěstidla popsaná níže, základ, stožár, konzola, příčník portálu, věšák a trolejový vodič trakčního vedení |
| Prvky přejezdu | výstražné kříže pro jednu a pro více kolejí, výstražník, břevno závory, tři návěstní desky a technologický domek |
| Pravidla rozmístění | nástupiště a jeho vybavení, trakční vedení, hlavní návěstidla, seřaďovací návěstidla, rychlostníky a názvy stanic podél trati a železniční přejezd |
| Balíček pravidel | meze převýšení, nedostatku převýšení, osové vzdálenosti kolejí, sklonů svahů, pláně a odvodnění, meze pravidel rozmístění a pět evidenčních prostorů jako průjezdné obrysy |

![České rychlostníky, předvěstník, návěsti pro pomalou jízdu, kilometrovník a sklonovník v řadě](../img/35-signs.png)

Návěsti a návěstidla najdete v knihovně ve skupinách **Signs** a **Signals** a hledat je můžete česky: rychlostníky
a předvěstníky, kilometrovníky a hektometrovníky, sklonovníky, vzdálenostní upozorňovadla, tabule před zakázaným
úsekem a pro pískání, označníky a námezníky, návěsti pro elektrický provoz a pro ETCS a tabule ve stanici s názvem,
číslem koleje, sektorem a východem. Návěstidla jsou vjezdové, odjezdové, oddílové, předvěst a opakovací
předvěst, dvě seřaďovací a přejezdník. Každé ukazuje návěsti, které jeho světla dovolují (viz [Návěsti
a návěstidla](18-library-and-placement.md#návěsti-a-návěstidla)); přerušované světlo se kreslí jako stálé.
Pravidlo pro hlavní návěstidla rozmisťuje vjezdové návěstidlo. Pravidlo pro návěsti podél trati staví sklonovník
tam, kde začíná sklon větší než 5 ‰.

Každý jednokolejný řez má v přímé hrany pláně 3,0 m a 3,2 m od osy (celkem 6,20 m) a každý dvoukolejný vnější
hrany 3,2 m od vnějších os. Násyp vyšší než 6 m se láme do mírnějšího sklonu. U jednokolejné trati se příčný
sklon pláně v oblouku a jeho přechodnici obrací dovnitř oblouku.

## Odkud hodnota pochází

Definiční soubor uvádí zdroje svých hodnot v mapě `sources:` (ADR 0030). Klíčem je jméno hodnoty: parametr řezu,
mez balíčku pravidel (`cant.max`, nebo `bands.160.radius.min` pro rychlostní pásmo), průjezdný obrys
(`gauges.ep_2_2_45`), nebo pole položky, sestavy či pravidla rozmístění (`parameters/height`). Záznam je odkaz,
nebo mapa s poznámkou:

```yaml
sources:
  ballast_slope: SŽDC S3 díl X, čl. 44, Obr. 4 to 11
  sleeper_height:
    typical: true
    note: S3 díl V refers to SR 103/3(S), not among the sources
```

`typical: true` označuje hodnotu, kterou žádný citovaný zdroj neuvádí. Klíč, který nejmenuje žádnou hodnotu
souboru, se odmítne i s číslem řádku. Vlastní balíčky mohou zdroje uvádět stejně; soubor bez nich se načte jako
dřív.

## Parametr řezu a jeho zdroj

![Úseky řezu v Inspektoru s otevřenými přepisy parametrů úseku: každý parametr se svým polem, typické hodnoty se štítkem typical a fill_slope se štítkem overridden](../img/35-section-sources.png)

Vyberte návrh, který používá některý řez balíčku. V úsecích řezu v Inspektoru otevřete **Parameter overrides**
úseku:

- Když najedete ukazatelem nad jméno parametru, bublina ukáže jeho zdroj a poznámku.
- Hodnota, kterou žádný citovaný zdroj neuvádí, má malý štítek **typical**.
- Parametr, který úsek přepisuje, má štítek **overridden**. Jeho bublina dál uvádí zdroj vlastní hodnoty řezu,
  takže vidíte, co přepis nahrazuje.

Inspektor umístěné položky nebo sestavy ukazuje zdroje jejích parametrů stejně.

## Nález s pravidlem a zdrojem

![Panel Issues s vybraným nálezem převýšení: pod větou a staničením řádek cant.max a jeho zdroj](../img/35-issue-source.png)

Když je balíček aktivní, každý nález, který překračuje některou jeho mez, uvádí na třetím řádku mez a její zdroj,
například `cant.max · Učební texty pro kurz mistrů tratí (2025) kap. 8.2 …`. Dlouhý odkaz se zkrátí třemi
tečkami; celý i s poznámkou ukáže bublina nálezu. Mez, kterou balíček označuje jako typickou, se čte
**typical value**. Nález průjezdného obrysu uvádí obrys (`gauges.ep_2_2_45`), protože do obrysu objekt zasahuje.

Pravidlo a zdroj jdou s nálezem i do připomínky k revizi: její popis má řádek **Rule:** a **Source:** (viz
[Připomínky k revizi](27-review-topics.md)). Uvádí je i prostředek MCP `coypu://issues`.

## Pack details…

![Pack details balíčku CZ heavy rail: jeho popis, každá mez s hodnotou a zdrojem a průjezdné obrysy podle jména s počtem bodů a zdrojem](../img/35-pack-details.png)

**Pack details…** v nabídce balíčku pravidel skupiny Checks (na kartě **Review**) uvádí aktivní balíček
vybraného režimu: jeho popis, každou mez s hodnotou, jak ji balíček zapisuje, a jejím zdrojem, a každý průjezdný
obrys podle jména s počtem bodů a zdrojem. Seznam je jen ke čtení. **Copy** ho vloží do schránky jako text
oddělený tabulátory, se záhlavím, k vložení do tabulky.

## Průjezdné obrysy

Průjezdné obrysy balíčku jsou pět evidenčních prostorů podle SŽ S11 (EP 2,2 a EP 2,5 nad spodními částmi EP 45 a
GIC3 a EP 3,0), odečtených z kótovaných obrázků jejích příloh. Evidenční prostor je prostor, ve kterém se
překážky evidují, širší než průjezdný průřez. Hrana nástupiště nebo trpasličí návěstidlo v něm stojí, proto je
kontrola obrysu hlásí jako nálezy k posouzení, ne jako chyby k odstranění. Samotný průjezdný průřez v balíčku
není; README ho uvádí mezi otevřenými body.

## Stavební pravidla

![Panel Issues s aktivním českým balíčkem pro železnici: nálezy hrany nástupiště, sklonu ve stanici a přejezdu, každý s pravidlem a zdrojem](../img/35-building-checks.png)

Balíčky pravidel tří režimů jsou v nabídce bez importu: v nabídce balíčků pravidel skupiny Checks pod nadpisem
**Bundled packs (values with sources)**, pro návrh jejich režimu. Výběrem se balíček stane aktivním; projekt si
pak uloží vlastní kopii.

Tyto kontroly běží tam, kde aktivní balíček uvádí jejich mez, a mlčí tam, kde ji neuvádí. Nález proti hodnotě
z vyhlášky je **chyba** (error). Nález proti **typické hodnotě**, tedy převzaté z druhotného zdroje nebo ze
staršího znění, je **varování** (warning): než podle něj budete jednat, hodnotu ověřte.

### Co kontrolám zadat

Vyberte kolejový návrh. Inspektor má dva údaje, které kontroly čtou, oba nepovinné:

- **Track category** (kategorie koleje): hlavní trať, regionální trať, vlečka nebo tramvajová kolej. Balíček pro
  železnici má pro vlečku vlastní meze. Bez kategorie platí obecné meze.
- **In a station (from–to in km)** (ve stanici, od–do v km): úseky návrhu, které leží ve stanici, například
  `1.200-1.850; 2.400-2.600`. Staniční meze platí jen v nich.

Dvě rychlostní meze přejezdu potřebují traťovou rychlost návrhu (**Line speed**). Meze, které se mění k určitému
dni, se řídí polem **Date for rules** v okně **Settings…** (nastavení projektu `rules.date`); když je prázdné,
řídí se dnešním datem.

### Železnice

| Kontrola | Mez | Zdroj | Nález je |
|---|---|---|---|
| Nejmenší poloměr | 190 m do 50 km/h, 300 m nad ni; 190 m na vlečce | Vyhl. 177/1995 Sb. § 13 odst. 2, 4 a 5 | chyba |
| Poloměr ve stanici | 600 m | § 13 odst. 2 a 4 | chyba |
| Poloměr podél nástupiště | 600 m; 300 m u nástupiště do 100 m | § 13 odst. 2 až 4 | chyba |
| Sklon ve stanici | 1 ‰ | § 13 odst. 8 | chyba |
| Osová vzdálenost kolejí | 4 m na trati, 4,75 m ve stanici | § 11 odst. 2 | chyba |
| Výška hrany nástupiště | nejméně 0,55 m nad kolejnicí | § 16 odst. 4 | chyba |
| Vzdálenost hrany nástupiště | 1,67 m od osy, v oblouku 1,68 m | ČSN 73 4959, z druhotných zdrojů | varování |
| Štěrk pod pražcem | betonový 0,35 m, dřevěný 0,30 m; na vlečce 0,25 m a 0,20 m; rozhoduje typ pražce v řezu | § 18 odst. 5 | chyba |
| Šířka koruny kolejového lože | 3,4 m | § 18 odst. 7 | chyba |
| Volný prostor vedle koleje | 2,5 m od osy, ve stanici 3 m, do výšky 3,05 m | § 11 odst. 6 a 7, dřívější znění | varování |
| Bezpečnostní pás podél hrany nástupiště | do 0,8 m od hrany nesmí stát žádný objekt | § 16 odst. 1, šířka z druhotného zdroje | varování |
| Zarážedlo na konci koleje | do 5 m od volného konce kusé koleje | typická hodnota | varování |
| Traťová rychlost na přejezdu | nejvýše 160 km/h | § 17 odst. 5 | chyba |
| Zabezpečení přejezdu | jen výstražné kříže do 60 km/h | § 4 odst. 1 a 2 | chyba |
| Úhel křížení na přejezdu | nejméně 75° | ČSN 73 6380, z druhotného zdroje | varování |
| Šířka komunikace na přejezdu | nejméně 5 m | ČSN 73 6380, z druhotného zdroje | varování |
| Sklon komunikace u přejezdu | nejvýše 3 % do 4 m od osy | ČSN 73 6380, z druhotného zdroje | varování |
| Zařízení přejezdu vedle koleje | nejméně 4 m od osy | ČSN 73 6380 a ČSN 34 2650, z druhotného zdroje | varování |

Paragraf bez názvu předpisu je z vyhl. 177/1995 Sb.

### Tramvaje a trolejbusy

| Režim | Kontrola | Mez | Zdroj | Nález je |
|---|---|---|---|---|
| Tramvaj | Největší sklon | 80 ‰ do 31. prosince 2026, 90 ‰ od 1. ledna 2027 | § 54 odst. 2 a jeho změna vyhl. 237/2026 Sb. | chyba |
| Tramvaj | Nejmenší osová vzdálenost kolejí | 3 m | § 53 odst. 2 | chyba |
| Tramvaj | Nejmenší poloměr | 25 m | ČSN 73 6412, z druhotného zdroje | varování |
| Tramvaj | Největší převýšení | 150 mm | typická hodnota | varování |
| Tramvaj | Největší nedostatek převýšení | 100 mm | typická hodnota | varování |
| Tramvaj | Vzdálenost hrany nástupiště | 1,35 m od osy | ČSN 73 6425 a ČSN 28 0318, z druhotného zdroje | varování |
| Tramvaj | Výška hrany nástupiště | 0,16 m až 0,24 m | ČSN 73 6425, z druhotného zdroje | varování |
| Trolejbus | Největší sklon komunikace | 12 % | § 66 odst. 3 | chyba |

### Co pravidla balíčku nechávají volné

Pravidla balíčku čtou stejné meze, takže to, co umístí, jeho kontrolami projde:

- Návěstidlo, návěst nebo stožár stojí ve vzdálenosti podle svého pravidla, nebo dál, kde to žádá volný prostor nebo
  průjezdný průřez: hlavní návěstidlo 2,9 m od osy na širé trati a 3,3 m ve staničním úseku. Staniční úseky nastavte
  v Inspectoru, pravidla se jim přizpůsobí.
- Návěst, která by stála příliš blízko sousední koleje, přejde na vnější stranu své koleje a výsledek to uvede.
- Stožáry vedle nástupiště stojí za ním a jejich konzoly se prodlouží.
- Přístřešky, světla a tabule s názvem stojí mimo bezpečnostní pás. Co stojí na nástupišti, se neměří jako objekt
  vedle koleje.

Návěstidlo nebo rychlostník, jehož místo leží podél nástupiště, stojí stále uvnitř nástupiště: posuňte konec nástupiště
nebo návěstidlo a vzdálenost nastavte ručně.

### Co nekontrolují

- Přejezd jen s výstražnými kříži potřebuje také nízký dopravní moment, který model neobsahuje.
- Dvě osy, které se kříží v úrovni, se počítají jako přejezd bez zabezpečení, dokud tam **Systems** přejezd
  neumístí. Zabezpečení se čte z toho, co pravidlo přejezdu umísťuje: závoru, světlo, jinak výstražné kříže.
- Větší osová vzdálenost tramvajových ani železničních kolejí v ostrém oblouku v balíčcích není, stejně jako
  rozhledové trojúhelníky přejezdu.
- Meze nerozlišují novou trať od rekonstruované: balíček obsahuje mírnější hodnotu a jeho poznámka uvádí druhou.

## Uliční balíček

Druhý přiložený balíček je **Czech street and tram signs (cz_street)**. Importuje se stejně. Balíček pravidel
v něm není, proto není co aktivovat: jeho pravidlo rozmístění čte tramvajový balíček pravidel vašeho projektu.

| Druh | Co |
|---|---|
| Dopravní značky | P 4, P 6, P 2, B 20a, B 21a, A 25, A 29, A 30, návěstní desky A 31a až A 31c, výstražné kříže A 32a a A 32b, IP 6, IP 4b, IP 11a a směrová tabule |
| Tramvajové prvky | označník se značkou IJ 4d, tabule s názvem zastávky, rychlostníky a předvěstní štít, zóna, světelné signály, návěstidlo výhybky a tři značky trolejového vedení |
| Pravidlo rozmístění | `cz_tram_signs`: rychlostníky, předvěstní štíty před poklesem o 30 km/h a více a názvy zastávek |

Podoba a význam dopravních značek a tramvajových světelných signálů odpovídají Vyhl. 294/2015 Sb. Rozměry
jsou typické hodnoty a každý to u sebe uvádí. Obrazce jsou zjednodušené: než značku vytisknete, ověřte ji podle
vyhlášky. Tramvajové tabule se mezi provozy liší, proto si ověřte předpisy svého dopravce.

![Všech 31 prvků uličního balíčku: ve dvou horních řadách dopravní značky, pod nimi značky trolejového vedení, světelné signály a rychlostníky, dole tabule s názvem zastávky, označník, návěstidlo výhybky a značka zóny](../img/35-street-signs.png)

Líc značky míří proti provozu, který jede po směru staničení. Pro druhý směr ji otočte o 180°.

---

Předchozí: [Cíle řezu a výběr v koridoru](34-targets-and-picking.md) · [Obsah](index.md) · Další: [Materiály a
textury](36-materials-and-textures.md)
