# 21. Výhybky a křížení

[Obsah](index.md) · [English](../en/21-junctions.md)

**Kolejová spojení** propojují koleje: z výhybky odbočuje jiná kolej, kolejová spojka propojí dvě koleje vedle
sebe, na křížení se dvě koleje protínají a křižovatková výhybka k němu přidává jízdní cesty z jedné koleje na
druhou. Spojení umístíte na koleje návrhu; Builder vytvoří jeho nové koleje, **větve**, a vykreslí jeho
kolejnice a pražce. Když upravíte kolej, její spojení se posunou s ní.

Každé spojení patří do **rodiny**: ta určuje typ spojení, poloměr, úhel křížení a délky. Builder obsahuje
vymyšlené rodiny pro železnici a tramvaj se zaokrouhlenými hodnotami. Jsou to příklady, které nepocházejí z
žádné normy ani předpisu; skutečné typy spojení načtete z vlastních souborů rodin.

Vše najdete na kartě pásu karet **Výhybky** (Junctions):

| Skupina | Ovládací prvek | Co dělá |
|---|---|---|
| **Rodina** | seznam rodin | Vybere rodinu, kterou nástroje umísťují |
| | **Importovat rodinu…** | Načte soubor rodiny do projektu |
| **Umístit** | **Výhybka** | Umístí výhybku nebo souměrnou výhybku |
| | **Kolejová spojka** | Umístí kolejovou spojku mezi dvěma kolejemi |
| | **Dvojitá kolejová spojka** | Umístí dvojitou (křižnou) kolejovou spojku mezi dvěma kolejemi |
| | **Křížení** | Umístí křížení tam, kde se dvě koleje kříží |
| | **Křižovatková** | Umístí jednoduchou nebo dvojitou křižovatkovou výhybku tam, kde se dvě koleje kříží |
| **Síť** | **Zkontrolovat topologii** | Zkontroluje síť kolejí a spojení a vypíše závady |

Použít lze jen nástroj, který odpovídá druhu vybrané rodiny: vyberete-li rodinu kolejové spojky, můžete použít nástroj
**Kolejová spojka**.

## Výběr rodiny

Seznam rodin ukazuje rodiny druhu dopravy vybrané koleje, nebo všech druhů dopravy, když není vybraná žádná
kolej. Rodiny jsou seskupené podle druhu (výhybky, souměrné výhybky, kolejové spojky, dvojité kolejové spojky,
křížení, jednoduché a dvojité křižovatkové výhybky) a každý řádek uvádí název rodiny, její poloměr **R** a
úhel křížení **1:n**. Nápověda k tomu přidá délky *a* a *b*, popis rodiny a údaj, zda byla importována do projektu.
Vybraná rodina se uloží do nastavení, takže bude vybraná i při dalším spuštění aplikace.

**Importovat rodinu…** otevře soubor rodiny (YAML nebo JSON, schéma `coypu/junction/1`). Když ho Builder
nedokáže přečíst, uvede stavový řádek důvod, například na kterém řádku souboru je chyba. Importovaná rodina se
rovnou vybere.

## Umístění výhybky

1. Vyberte rodinu výhybky a klikněte na **Výhybka**.
2. Přesuňte ukazatel nad kolej. Průsvitný **náhled** ukáže výhybku: její větve, kolejnice a
   pražce. Karta vedle ukazatele uvádí rodinu, staničení (km), stranu, směr, R a 1:n.
3. **Strana** odbočení se řídí ukazatelem: ukažte vlevo od koleje a větev odbočí doleva. Klávesa `Tab` otočí
   směr, takže výhybka bude podél koleje obrácená opačně.
4. Staničení se přichytává na celé metry. Se stisknutým `Shift` se přichytává na 0,1 m, se stisknutým
   `Alt` se výhybka umístí přesně pod ukazatel.
5. Kliknutím ji umístíte. `Esc` nástroj ukončí.

Když se výhybka na místo nevejde, například v oblouku nebo příliš blízko jiného spojení, místo náhledu se ukáže
červený obrys úseku koleje, který by zabrala, a karta červeně uvede důvod. Posuňte ukazatel jinam; nástroj
zůstává zapnutý. Pokud se výhybka vejde, ale je k ní poznámka, například že větev vede blízko jiné koleje, ukáže
se poznámka v kartě oranžově.

**Souměrná výhybka** leží na konci koleje: nástroj ji umístí na konec, který je blíž ukazateli, a otočí ji
směrem ven z koleje.

## Umístění kolejové spojky

1. Vyberte rodinu kolejové spojky nebo dvojité kolejové spojky a klikněte na **Kolejová spojka** nebo
   **Dvojitá kolejová spojka**.
2. Klikněte na první kolej ve staničení, kde spojka začíná. Značka ukáže staničení.
3. Přesuňte ukazatel na druhou kolej a klikněte. Náhled ukáže spojku a karta uvede osovou vzdálenost
   změřenou mezi oběma kolejemi.

## Umístění křížení nebo křižovatkové výhybky

Vyberte rodinu křížení nebo křižovatkové výhybky a klikněte na **Křížení** nebo **Křižovatková**. Přesuňte
ukazatel k místu, kde se dvě koleje kříží: nástroj se přichytí k průsečíku nejbližšímu ukazateli, do 20 m od
něj. Kliknutím spojení umístíte. Křižovatkovou výhybku lze umístit jen na dvě přímé koleje; `Tab` otočí
jednoduchou křižovatkovou výhybku.

## Umístěné spojení

Umístění spojení je jeden krok historie: jedno **Zpět** ho odebere i s jeho větvemi.

Kolejnice, přídržnice, hroty srdcovek a pražce spojení se vykreslí ve 3D pohledu a jeho větve se vykreslí jako
koleje. Pražce koleje v tom místě nahradí pražce spojení. Kolejnice jsou na nich upevněny podle řezu hlavní
koleje a mění se s ním. Spojení na koleji v ulici, která pražce nemá, je také neukazuje.

Kliknutím spojení vyberete. Inspektor ukáže:

| Řádek | Co dělá |
|---|---|
| **Rodina** | Druh a rozměr, například *Výhybka 1:9-300*. Vlastní rodina ukáže svůj název a druh |
| **Staničení** | Staničení na hlavní koleji; zadejte hodnotu a stiskněte `Enter`, spojení se posune |
| **Strana**, **Otočit stranu** | Na kterou stranu větev odbočuje, a tlačítko, které ji změní |
| **Směr**, **Otočit směr** | Kterým směrem je spojení obrácené, a tlačítko, které ho otočí |
| **Stav** | **V pořádku**, nebo **Označeno** s důvodem |
| **Větve** | Odkaz na každou větev; kliknutím větev vyberete |
| **Smazat spojení** | Smaže spojení i s jeho větvemi |

Každá změna je jeden krok historie.

**Větev** je kolej, kterou vytvořilo spojení, a proto se jím také řídí. Její úchyty v pohledu a v podélném
profilu jsou uzamčené, nejdou táhnout a jejich nápověda radí upravit místo toho spojení.

## Když se kolej změní

Když upravíte kolej, její spojení se posunou s ní v tomtéž kroku: spojení zůstane na stejném místě v terénu a
jeho staničení se přizpůsobí. Když spojení na svém místě už nelze sestavit, například protože do něj nově
zasahuje přechodnice, Builder ponechá jeho poslední platné větve a **označí** je:

- pohled ukáže oranžový obrys úseku, který spojení zabírá, a nad ním výstražnou značku;
- jeho řádek v panelu **Vrstvy** (Layers) má výstražnou ikonu a nápověda uvádí důvod;
- stav v **Inspektoru** (Inspector) je **Označeno** a uvádí důvod.

Vraťte úpravu zpět, nebo posuňte spojení tam, kde se vejde, a označení zmizí.

## Půdorysný pohled

V půdorysném pohledu ([kapitola 15](15-profile-and-plan-view.md)) má každé spojení značku, vidlici pro
výhybku a X pro křížení, a popis s druhem, rozměrem a staničením. Popisy, které by se překrývaly s jiným popisem, se
vynechají.

## Kontrola topologie

**Zkontrolovat topologii** zkontroluje síť aktuálního druhu dopravy: koleje, jejich konce a spojení, která je
propojují. Dialog vypíše závady, například označené spojení nebo konec koleje, který na nic nenavazuje.
Kliknutím na řádek vyberete spojení nebo kolej, kterou uvádí; kurzor staničení se tam přesune.

## Vrstvy

Panel **Vrstvy** má skupinu **Kolejová spojení** s řádkem pro každé spojení. Ikona oka spojení skryje nebo
zobrazí; řádek označeného spojení má výstražnou ikonu.

## Styl rozhraní Sandbox

Ve stylu **Sandbox** má pás karet jen jeden řádek. Místo záhlaví karet je na jeho levém konci tlačítko s názvem
aktuální karty; klikněte na ně a vyberte jinou kartu. Styl **Technický** má řadu záhlaví karet.

## Klávesnice

| Klávesa | Kde | Co dělá |
|---|---|---|
| `Tab` | Všechny nástroje spojení | Otočí směr |
| `Shift` | **Výhybka**, **Kolejová spojka**, **Dvojitá kolejová spojka** | Přichytává staničení na 0,1 m |
| `Alt` | **Výhybka**, **Kolejová spojka**, **Dvojitá kolejová spojka** | Umístí pod ukazatel bez přichycení |
| `Esc` | Všechny nástroje spojení | Ukončí nástroj |

---

Předchozí: [Systémy podle pravidla](20-systems.md) · [Obsah](index.md) · Další: [Příčné řezy a zemní
práce](22-sections-and-earthworks.md)
