# 21. Výhybky a křížení

[Obsah](index.md) · [English](../en/21-junctions.md)

**Kolejová spojení** (v aplikaci *junctions*) spojují koleje: výhybka odvede kolej z jiné koleje, kolejová
spojka spojí dvě koleje vedle sebe, křížení umožní dvěma kolejím se překřížit a křižovatková výhybka přidá ke
křížení jízdní cesty. Spojení umístíte na koleje návrhu; Builder vytvoří jeho nové koleje, **větve** (*legs*),
a vykreslí jeho kolejnice a pražce. Když upravíte kolej, její spojení se posunou s ní.

Každé spojení patří do **rodiny** (*family*): typu spojení s poloměrem, úhlem křížení a délkami. Builder
obsahuje smyšlené rodiny pro železnici a tramvaj s okrouhlými učebnicovými hodnotami. Jsou to příklady,
nejsou převzaté z žádné normy ani předpisu; vlastní typy spojení pocházejí z vašich vlastních souborů rodin.

Vše najdete na kartě pásu karet **Junctions** (příručka zatím popisuje anglické rozhraní, proto uvádíme anglické
popisky):

| Skupina | Ovládací prvek | Co dělá |
|---|---|---|
| Family | seznam rodin | Vybere rodinu, kterou nástroje umísťují |
| | **Import family…** | Načte soubor rodiny do projektu |
| Place | **Turnout** | Umístí výhybku nebo souměrnou výhybku |
| | **Crossover** | Umístí kolejovou spojku mezi dvěma kolejemi |
| | **Scissors** | Umístí dvojitou (křižnou) kolejovou spojku mezi dvěma kolejemi |
| | **Diamond** | Umístí křížení tam, kde se dvě koleje kříží |
| | **Slip** | Umístí jednoduchou nebo dvojitou křižovatkovou výhybku tam, kde se dvě koleje kříží |
| Network | **Validate topology** | Zkontroluje síť kolejí a spojení a vypíše, co je špatně |

K dispozici je jen nástroj druhu vybrané rodiny: vyberete-li rodinu kolejové spojky, můžete použít nástroj
**Crossover**.

## Výběr rodiny

Seznam rodin ukazuje rodiny druhu dopravy vybrané koleje, nebo všech druhů dopravy, když není vybraná žádná
kolej. Rodiny jsou seskupené podle druhu (výhybky, souměrné výhybky, kolejové spojky, dvojité kolejové spojky,
křížení, jednoduché a dvojité křižovatkové výhybky) a každý řádek uvádí název rodiny, její poloměr **R** a
úhel křížení **1:n**. Popisek k tomu přidá délky a a b, zda byla rodina importována do projektu, a její popis.
Vybraná rodina se uloží do nastavení, takže bude vybraná i při dalším spuštění aplikace.

**Import family…** otevře soubor rodiny (YAML nebo JSON, schéma `coypu/junction/1`). Když jej Builder
nedokáže přečíst, stavový řádek uvede proč, například na kterém řádku souboru je chyba. Importovaná rodina
se rovnou vybere.

## Umístění výhybky

1. Vyberte rodinu výhybky a klikněte na **Turnout**.
2. Přesuňte ukazatel nad kolej. Průsvitný **náhled** (*ghost*) ukáže výhybku: její větve, kolejnice a
   pražce. Karta vedle ukazatele uvádí rodinu, staničení (km), stranu, směr, R a 1:n.
3. **Strana** (*hand*) se řídí ukazatelem: ukažte vlevo od koleje a větev odbočí doleva. Klávesa **Tab**
   otočí směr, takže výhybka bude hledět opačně podél koleje.
4. Staničení se přichytává na celé metry. Se stisknutým **Shift** se přichytává na 0,1 m, se stisknutým
   **Alt** se výhybka umístí přesně pod ukazatel.
5. Kliknutím ji umístíte. **Esc** nástroj ukončí.

Když se výhybka na místo nevejde, například v oblouku nebo příliš blízko jiného spojení, náhled se změní
v červený obrys úseku koleje, který by zabrala, a karta červeně uvede proč. Posuňte ukazatel dál; nástroj
pokračuje. Umístění, které se vejde, ale má poznámku, například větev vedoucí blízko jiné koleje, ukáže
poznámku v kartě oranžově.

**Souměrná výhybka** leží na konci koleje: nástroj ji umístí na konec bližší ukazateli, otočenou ven z koleje.

## Umístění kolejové spojky

1. Vyberte rodinu kolejové spojky nebo dvojité kolejové spojky a klikněte na **Crossover** nebo **Scissors**.
2. Klikněte na první kolej ve staničení, kde spojka začíná. Značka ukáže staničení.
3. Přesuňte ukazatel na druhou kolej a klikněte. Náhled ukáže spojku a karta uvede osovou vzdálenost
   změřenou mezi oběma kolejemi.

## Umístění křížení nebo křižovatkové výhybky

Vyberte rodinu křížení nebo křižovatkové výhybky a klikněte na **Diamond** nebo **Slip**. Přesuňte ukazatel
k místu, kde se dvě koleje kříží: nástroj se přichytí ke křížení nejbližšímu ukazateli do 20 m. Kliknutím ho
umístíte. Křižovatková výhybka potřebuje dvě přímé koleje; **Tab** otočí jednoduchou křižovatkovou výhybku.

## Umístěné spojení

Umístění spojení je jeden krok historie: jedno **Undo** (zpět) ho odebere i s jeho větvemi.

Kolejnice, přídržnice, hroty srdcovek a pražce spojení se vykreslí ve 3D pohledu a jeho větve se vykreslí
jako koleje. Kolej pod spojením tam nemá pražce: nahrazují je pražce spojení. Každý z nich drží kolejnice
upevněním podle řezu hlavní koleje a mění se s ním. Přejezd na koleji v ulici, která pražce nemá, je také neukazuje.

Kliknutím spojení vyberete. Inspector ukáže:

| Řádek | Co dělá |
|---|---|
| Family | Název a druh rodiny |
| Station | Staničení na hlavní koleji; zadejte hodnotu a stiskněte Enter, spojení se posune |
| Hand, **Flip hand** | Na kterou stranu větev odbočuje, a tlačítko, které ji změní |
| Direction, **Flip direction** | Kterým směrem spojení hledí, a tlačítko, které ho otočí |
| Status | **Sound** (v pořádku), nebo **Flagged** (označené) s důvodem |
| Legs | Odkaz na každou větev; kliknutím větev vyberete |
| **Delete** | Smaže spojení i s jeho větvemi |

Každá změna je jeden krok historie.

**Větev** je kolej, kterou vytvořilo spojení, a proto se řídí spojením. Její úchyty v pohledu a v profilu jsou
zamčené a jejich popisek radí upravit místo toho spojení; tažení nic neudělá.

## Když se kolej změní

Když upravíte kolej, její spojení se posunou s ní v tomtéž kroku: spojení zůstane na stejném místě v terénu
a jeho staničení se přizpůsobí. Když spojení na svém místě už nejde postavit, například protože do něj nyní
zasahuje přechodnice, Builder ponechá jeho poslední platné větve a **označí** ho:

- pohled ukáže oranžový obrys úseku, který spojení zabírá, a nad ním varovnou značku;
- jeho řádek v panelu Layers má varovnou ikonu a popisek uvádí důvod;
- stav v Inspectoru zní **Flagged** a uvádí důvod.

Vraťte úpravu zpět, nebo posuňte spojení tam, kde se vejde, a označení zmizí.

## Půdorysný pohled

V půdorysném pohledu ([kapitola 15](15-profile-and-plan-view.md)) má každé spojení značku, vidlici pro
výhybku a X pro křížení, a popis s rodinou a staničením. Popisy, které by se překrývaly s jiným popisem, se
vynechají.

## Kontrola topologie

**Validate topology** zkontroluje síť aktuálního druhu dopravy: koleje, jejich konce a spojení, která je
spojují. Dialog vypíše, co je špatně, například označené spojení nebo konec koleje, který na nic nenavazuje.
Kliknutím na řádek vyberete spojení nebo kolej, kterou uvádí; kurzor staničení se tam přesune.

## Vrstvy

Panel Layers má skupinu **Junctions** s řádkem pro každé spojení. Oko je skryje nebo zobrazí; řádek
označeného spojení má varovnou ikonu.

## Rozvržení Sandbox

V rozvržení Sandbox je pás karet jeden řádek. Jeho karty jsou jedno tlačítko s nabídkou na jeho levém konci,
které uvádí aktuální kartu; klikněte na něj a vyberte jinou kartu. Rozvržení Engineering ponechává řadu
záhlaví karet.

## Klávesnice

| Klávesa | Kde | Co dělá |
|---|---|---|
| Tab | Všechny nástroje spojení | Otočí směr |
| Shift | Turnout, Crossover, Scissors | Přichytává staničení na 0,1 m |
| Alt | Turnout, Crossover, Scissors | Umístí pod ukazatel bez přichycení |
| Esc | Všechny nástroje spojení | Ukončí nástroj |

---

Předchozí: [Systémy podle pravidla](20-systems.md) · [Obsah](index.md) · Další: [Příčné řezy a zemní
práce](22-sections-and-earthworks.md)
