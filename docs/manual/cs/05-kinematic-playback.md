# 5. Přehrávání jízdy vlaku

[Obsah](index.md) · [English](../en/05-kinematic-playback.md)

**Jízda** je vypočtený pohyb vlaku po trati: pro každý okamžik poloha a rychlost vlaku, a k tomu zastavení s
dobami pobytu. COYPU Builder přehrává jízdu přesně tak, jak byla vypočtena: vlak je ve správný čas ve správném
staničení, jeho vozidla sledují oblouky a naklánějí se podle převýšení i sklonu.

Jízdy pocházejí ze dvou míst:

- projekt programu COYPU (`.coypu`) přinese jízdy, které vypočetl COYPU, když jej otevřete tlačítkem **Otevřít
  jízdu…** ([kapitola 3](03-projects-and-alignments.md#otevření-jízdy-z-programu-coypu-coypu));
- **Vypočítat jízdy** je vypočte přímo v Builderu stejnými výpočetními jádry ([níže](#výpočet-jízd)).

Dokud projekt žádnou jízdu nemá, karta **Časová osa** (Timeline) uvádí *Chcete-li tu přehrát vlak, vypočítejte
jízdy na kartě Animace, nebo otevřete jízdu COYPU*.

## Která jízda se přehrává

Projekt programu COYPU může obsahovat několik jízd; **Inspektor** (Inspector) ukazuje jejich počet pod položkou
**Obsah** (například *1 trasa · 2 jízdy · 0 zdrojů*). Po otevření se přehrává první jízda. Jinou zvolíte ve
výběru jízdy na levém konci lišty jízdy na kartě **Časová osa** ([níže](#jízdy-seskupené-podle-vozidla)).

Každé vozidlo projektu COYPU se stane vlakem projektu a ponechá si název z COYPU, ať pro něj COYPU jízdu uložil,
nebo ne. Vlak se vykreslí podle vestavěného katalogu vozidel aplikace Builder, shoduje-li se název s některým
jeho vozidlem: *DMU BR 650 (CD 840)*, *Generic BEMU* (bateriová jednotka), *Generic low-floor tram*
(nízkopodlažní tramvaj) a další obecné soupravy (elektrická jednotka, lokomotiva s vozy, nákladní vlak,
tramvaje, trolejbus, autobus a služební automobil). Jiné vozidlo se vykreslí jako obecná souprava stejné délky.
Výpočetní jádra počítají vozidlo vždy s jízdními daty, která pro ně COYPU uložil, takže vzhled vozidla nemá na
jízdu vliv (viz také [Řešení
problémů](10-troubleshooting.md#po-příkazu-otevřít-jízdu-zůstane-časová-osa-prázdná)).

### Jak vozidla vypadají

Každé vozidlo je model, který Builder vytvoří z jeho rozměrů a barvy: tvarovaná skříň s dveřmi a stanovištěm
řidiče, podvozky, kola, která se otáčejí podle ujeté dráhy, spřáhla nebo přechodové měchy, které se v oblouku
ohýbají, a u elektrického vozidla sběrač zvednutý těsně pod obvyklou výšku trolejového vodiče (5,5 m). Okny je
vidět dovnitř na sedadla, madla a pult řidiče. Panel nad čelním sklem a vedle dveří ukazuje poslední zastavení
jízdy, nebo název vozidla, když jízda žádné zastavení nemá. Když je kamera uvnitř vozidla, vykreslí se podrobně jeho
sedadla, stolky, police na zavazadla, dveře, přechody mezi vozy a světla.

Bílá světla vpředu a červená vzadu ukazují, kterým směrem vlak jede. Když je slunce nízko nebo pod obzorem,
rozsvítí se světla uvnitř a čelní světla osvětlí trať. Čas slunce nastavíte v okně **Nastavení**
([kapitola 28](28-presentation-and-output.md#slunce)).

Modely představují obecné druhy vozidel, ne kopie skutečných, a čísla na nich jsou vymyšlená. Délka, šířka a
výška pocházejí z katalogu, takže skříň nikdy není větší, než uvádí katalog. Do 30 m od kamery se vlak kreslí
se všemi podrobnostmi, do 150 m jednodušeji a dál jen jako prostý tvar. Vzhled pro VR začíná druhým stupněm.

Nabídka **Nátěr** ve skupině **Jízdy** na kartě **Animace** natře zobrazený vlak jedním ze šesti vzorů:
**Pás**, **Šikmá čela**, **Dvě půlky**, **Stuha**, **Linky** nebo **Lamely**. Vzor si ponechá barvu vozidla a
volba **Obvyklý pro vozidlo** vrátí ten, který zvolil Builder. Volba se uloží s vozidlem do projektu; příkaz
**Zpět** ji vrátí.

![Čtyři vozidla, pohled šikmo zepředu: elektrická jednotka, lokomotiva s vozy, nízkopodlažní tramvaj a večer rozsvícený motorový vůz](../img/05-vehicles.png)

Otevře se i projekt COYPU uložený bez jízd: přijde jeho trasa, zastavení, nastavení i vozidla a stavový řádek
uvede *V archivu není uložena jízda pro …, proto jsou tato vozidla bez jízd; vypočítejte je příkazem Vypočítat
jízdy*. Projekt, ve kterém je uložena jen část jízdy, Builder odmítne, protože taková jízda není spolehlivá.

## Výpočet jízd

Builder umí jízdy také sám vypočítat, a to stejnými výpočetními jádry, jaká používá COYPU. Příkaz **Vypočítat
jízdy** najdete ve skupině **Jízdy** na kartě pásu karet **Animace**; ve stylu Sandbox se jmenuje
**Vypočítat**.

1. Vyberte trasu na panelu **Vrstvy** (Layers). V projektu s jedinou trasou není výběr potřeba.
2. Klikněte na **Vypočítat jízdy**. Otevře se dialog **Vypočítat jízdy** s názvem trasy a s tím, co se má počítat:
   - **Vozidla**: všechny vlaky projektu, u každého odkud pocházejí jeho jízdní data (*z archivu* nebo *Katalog
     Builderu*). **Vše** a **Nic** vyberou všechny vlaky nebo žádný. Nápověda u vlaku uvádí stupně, ve kterých
     smí jet. **Přidat vozidlo…** vloží do projektu vozidlo vestavěného katalogu, nejprve ta pro druh dopravy
     trasy, takže lze projet i trať, kterou jste nakreslili. Hodnoty katalogu jsou zaokrouhlené a vymyšlené;
   - **Stupně**: stupně návrhu převýšení **I100**, **I130**, **I150** a **K**, vybraný je návrhový
     stupeň podle nastavení projektu COYPU (bez nastavení I150). **TTP**, zveřejněná traťová rychlost, se
     nabízí, nese-li ji projekt COYPU; pro TTP výpočetní jádra převýšení nenavrhují a jet podle ní smí každé vozidlo;
   - **Vzor zastavování**: **Os** zastavuje ve všech zastaveních, **Sp** a **Ex** v těch,
     která jejich vzor uvádí. Vybraný je vzor, který měl projekt COYPU aktivní;
   - **Směry**: **Tam** a **Zpět**, vybrané oba.
3. Řádek pod volbami uvádí, kolik jízd vznikne, například *Vznikne 6 jízd: 2 vozidla × 2 stupně × 2 směry, bez 2
   jízd vozidel ve stupních, které nemají povoleny.* Při každé změně volby se hned přepočte.
4. Klikněte na **Vypočítat**. Dialog ukazuje průběh: *Jízdy se počítají: načítají se vstupy…*, potom *Jízdy se
   počítají: probíhá výpočet…*, a vedle něj **Zrušit**. Po dobu výpočtu se příkaz na pásu karet jmenuje
   **Zastavit výpočet**.
5. Po skončení výpočtu se dialog zavře a stavový řádek uvede, kolik jízd vzniklo, například *Vypočteny 4 jízdy
   za 8,1 s.*.

![Dialog Vypočítat jízdy nad tratí Kralupy po předvolbě Scénáře archivu: dvě vozidla z archivu, ze stupňů I100 až K vybraný I150, vzor Os a směr Tam, a řádek s počtem jízd: 2 vozidla × 1 stupeň × 1 směr](../img/05-compute-dialog.png)

Výpočet zastavíte kliknutím na **Zrušit** v dialogu nebo na **Zastavit výpočet** na pásu karet. Výpočetní
jádra se ihned zastaví, jízdy zůstanou, jak byly, a dialog to oznámí.

Obsahuje-li projekt COYPU matici scénářů (jízdy, které dávkový výpočet COYPU vypočítal pro každé vozidlo,
stupeň, vzor a směr), vyplní **Scénáře archivu** volbu podle ní: vozidla, stupně, vzor a směry matice.
Vypočtou se pak právě jízdy uvedené v matici.

Co výpočetní jádra počítají:

- dovolené rychlosti trasy pro vybrané stupně návrhu převýšení;
- pro každé vybrané vozidlo jízdu v každém vybraném stupni a v každém vybraném směru se zastaveními podle vzoru.
  Pro vozidlo schválené pro menší nedostatek převýšení, než stupeň připouští, se jízda v tomto stupni nevypočte
  a stavový řádek uvede počet takových dvojic. Vozidlo s vlastním rychlostním profilem v COYPU jede v každém
  stupni podle něj a jeho jízda to uvádí v upozornění.

Vozidla a nastavení jsou ta z otevřeného projektu COYPU, takže jízda vypočtená z otevřeného projektu COYPU
odpovídá tomu, co vypočte COYPU. Vypočte se i vozidlo z vlastního katalogu aplikace Builder, jeho jízdy však
nesou upozornění *Jízdy vozidel z katalogu Builderu nelze porovnávat s COYPU.*: COYPU taková vozidla nikdy
nepočítal. Vozidla katalogu Builder zatím nemají jízdní data, proto se zatím vynechají a stavový řádek uvede,
kolik jich bylo.

První výpočet trvá o několik sekund déle než samotná výpočetní jádra, protože se spouštějí v samostatném
procesu. Opakovaný výpočet bez jakékoli změny je okamžitý: Builder si poslední výsledky v rámci relace
pamatuje. Vypočtené jízdy se do souboru projektu neukládají; po otevření projektu je vypočtěte znovu.

Soubor projektu si ponechává to, co výpočetní jádra čtou: importovaný text LandXML trasy, vozidla COYPU a
nastavení a zastavení archivu. Výpočet po otevření projektu proto dá bit po bitu tytéž jízdy a rychlosti jako
před uložením. Přejmenování importované trasy na tom nic nemění. Jakmile se změní její geometrie, výpočetní
jádra čtou LandXML, které o ní zapíše Builder; vrátíte-li se příkazem Zpět k importované trase, čtou znovu
importovaný text. Text se neponechá, obsahuje-li soubor více tras, je-li trasa optimalizovanou geometrií archivu
COYPU, přesahuje-li soubor velikost, jakou smí ponechaný text mít, nebo uložila-li projekt starší verze aplikace
Builder. Pak výpočetní jádra čtou LandXML aplikace Builder a stavový řádek připojí *Výpočet čte vlastní
geometrii Builderu, ne importovaný soubor, proto se jízdy nemusí s COYPU shodovat na bit přesně.*

### Vypočtené a zastaralé jízdy ve výběru jízdy

Výběr jízdy na levém konci lišty jízdy uvádí vypočtené jízdy za importovanými, každou se značkou za
názvem:

- **vypočteno**: jízdu vypočetla výpočetní jádra z projektu v jeho současné podobě;
- **vypočteno, zastaralé**: projekt se od výpočtu jízdy změnil (úpravou, vrácením nebo opakováním kroku). Jízda
  se dál přehrává, ale už nemusí odpovídat trati. Aktualizujete ji novým kliknutím na **Vypočítat jízdy**;
- samotné **zastaralé** označuje importovanou jízdu, jejíž návrh se od připojení změnil nebo zmizel.

Jízdu určuje trasa, vozidlo, směr, stupeň a vzor. Výpočet nahradí jen dřívější vypočtené jízdy, které se shodují
ve všech pěti údajích; importované jízdy zůstanou, stejně jako jízdy ostatních stupňů a vzorů. Jízdy patří ke
kroku historie, v němž byly vypočteny: vrácení kroku vrátí jízdy vypočtené před poslední změnou, opět se značkou
**vypočteno**, a opakování kroku vrátí ty novější.

### Jízdy seskupené podle vozidla

Má-li vozidlo více jízd, uvádí je výběr pod nadpisem s názvem vozidla a u každé jízdy je stupeň, vzor a směr,
například *I130 · Os · tam*, a za nimi značka. Zavřený výběr ukazuje vozidlo a jízdu, například *DMU BR 650 (CD
840) · I130 · Os · tam*. Jízda, kterou nelze přehrát, je šedá a důvod uvádí její nápověda. Jízdu přehrajete
jejím výběrem; nadpis nepřehraje nic.

![Otevřený výběr jízdy nad tratí Kralupy: jízdy každého vozidla pod jeho názvem, každá se stupněm, vzorem a směrem, vypočtené se značkou vypočteno](../img/05-run-picker-groups.png)

Při více než 12 jízdách zúží **Filtr** vedle výběru seznam na jedno vozidlo, jeden stupeň nebo jeden směr;
přehrávaná jízda je uvedena vždy. Obsahuje-li matice scénářů projektu COYPU vozidlo, stupeň, vzor a směr jízdy,
uvádí nápověda jízdy čas z COYPU vedle času z Builderu, například *Z výchozí do cílové stanice: COYPU 18:42,1,
Builder 18:42,1*.

### Pás Rychlosti v profilu

Je-li návrh otevřen v profilu v režimu úprav (viz [Editor podélného profilu a půdorysný
pohled](15-profile-and-plan-view.md)), pás **Rychlosti** pod ostatními pásy kreslí dovolené rychlosti, které pro
návrh vypočetla výpočetní jádra, v km/h:

- jednu čáru pro každý stupeň návrhu převýšení (I100, I130, I150 a K) vlastní barvou, s názvem nad pásem.
  Stupeň, jehož výpočet se neustálil, nese označení *(předběžně)*;
- traťovou rychlost návrhu jako čárkovanou čáru s popiskem, například *Traťová rychlost 120 km/h*;
- číslo vlevo nahoře je horní mez rychlostní osy pásu, která začíná na 0.

Seznam stupňů nad profilem (**Všechny stupně**, **Stupeň I150**, …) ukáže jeden stupeň nebo všechny. Najetím
ukazatelem na pás přečtete staničení a rychlost nejbližší čáry. Pás sleduje i sdílený kurzor staničení a ukazuje
v jeho místě rychlost každého stupně.

Nemá-li návrh vypočtené rychlosti, pás uvede *Pro tento návrh nejsou vypočteny rychlosti.* a vpravo nabídne
**Vypočítat rychlosti**, které návrh vypočte stejně jako **Vypočítat jízdy**. Po úpravě, vrácení nebo opakování
kroku čáry zesvětlí a pás uvede *Zastaralé: vypočítejte znovu* a vedle toho **Vypočítat rychlosti**; vrátíte-li
se příkazem Zpět do vypočteného stavu, budou opět platné. Pás skryjete z nabídky **Pásy** jako kterýkoli jiný
pás.

## Karta Časová osa

![Karta Časová osa: ovládací tlačítka, seznam rychlosti přehrávání s hodnotou 1×, tlačítko opakování, údaje 3:05,3 / 19:19,1, km 3,082, 104,7 km/h a pod nimi lišta jízdy s průběhem rychlosti a značkami zastavení; nápověda uvádí zastavení Neratovice, km 0.376, pobyt 30 s](../img/05-timeline.png)

Horní řádek zleva doprava (tlačítka mají ikony; jejich názvy jsou v nápovědách):

| Tlačítko (nápověda) | Klávesa | Činnost |
|---|---|---|
| **Na začátek (Home)** | `Home` | Přejít na začátek jízdy. |
| **Předchozí zastavení (Ctrl+šipka vlevo)** | `Ctrl+šipka vlevo` | Přejít na příjezd do předchozího zastavení. |
| **Přehrát (mezerník)** / **Pozastavit (mezerník)** | mezerník | Přehrát nebo pozastavit. |
| **Další zastavení (Ctrl+šipka vpravo)** | `Ctrl+šipka vpravo` | Přejít na příjezd do dalšího zastavení. |
| **Na konec (End)** | `End` | Přejít na konec jízdy. |
| seznam rychlostí, **Rychlost přehrávání (mění ji klávesy [ a ])** | `[` pomaleji, `]` rychleji | Zvolit rychlost přehrávání. |
| **Opakovat jízdu** | — | Po skončení jízdy ji spustit znovu od začátku. |

Za nimi následují údaje: čas jízdy a její celková doba (*minuty:sekundy,desetiny*, od jedné hodiny
*hodiny:minuty:sekundy*), staničení čelního vozidla (*km 3,082*) a jeho rychlost (*104,7 km/h*). Je-li okno dost
široké, je za nimi ještě název jízdy.

Rychlosti přehrávání jsou **0,25×**, **0,5×**, **1×**, **2×**, **4×**, **8×** a **16×**. Při **1×** trvá jízda
stejně dlouho jako skutečná cesta.

Další klávesy:

| Klávesa | Činnost |
|---|---|
| `šipka vlevo` / `šipka vpravo` | O sekundu zpět / vpřed (podržením klávesy se krok opakuje). |
| `Shift+šipka vlevo` / `Shift+šipka vpravo` | O deset sekund zpět / vpřed. |

Na české klávesnici se `[` a `]` píší klávesami `AltGr+F` a `AltGr+G`; Builder je přijímá.

Klávesy nefungují, když píšete do textového pole, když je otevřen dialog nebo nabídka nebo když se projekt
otevírá či ukládá. Je-li aktivní nějaké pole, klikněte nejprve do 3D pohledu.

### Lišta jízdy

Dolní řádek ukazuje celou jízdu v čase:

- slabá křivka je průběh rychlosti vlaku v čase;
- každé zastavení je oranžová značka v okamžiku příjezdu a stínovaný úsek až do odjezdu. Když na něj najedete
  ukazatelem myši, zobrazí se název zastavení, jeho staničení a doba pobytu, například
  *Neratovice – km 0,376, pobyt 30 s*;
- modrá čára je aktuální čas.

Když najedete ukazatelem na jiné místo lišty, zobrazí se čas a staničení v tomto místě, například
*10:00,0 · km 9,690*.

Pohyb v čase:

1. Klikněte na místo na liště; přehrávání skočí na tento čas.
2. Nebo táhněte podél lišty. Během tažení se přehrávaná jízda pozastaví; po uvolnění tlačítka myši se
   přehrává dál.

### Na konci jízdy

Na konci jízdy se čas zastaví. **Přehrát** pak spustí jízdu znovu od začátku. Je-li zapnuto tlačítko opakování,
jízda se spustí znovu sama.

## Několik vlaků najednou

**Plán** přehrává několik jízd ve společném čase, například tramvaje obou směrů, které se potkají v
zastávce. Je součástí projektu: každá jeho změna je jeden krok historie a ukládá se s projektem. Plán nic
nepočítá. Každý jeho **spoj** je jedna z jízd projektu, vypočtená nebo importovaná, která začne v
zadaném čase a může se opakovat.

![Dvě tramvaje stojí v opačných směrech u nástupišť zastávky a výběr na kartě Časová osa ukazuje název plánu](../img/05-several-trains.png)

1. Vypočtěte nebo importujte jízdy, pro každý směr jednu. Na dvoukolejné trati vypočtěte jízdu opačného
   směru na druhé koleji ([Výpočet jízd](#výpočet-jízd)).
2. Ve spodním panelu otevřete kartu **Vlaky** a klikněte na **Vytvořit plán…**.
3. Zvolte **Jízda tam** a **Jízda zpět** (nebo **Žádné**), **Čas mezi odjezdy [s]** a **Vlaky v každém směru** a
   klikněte na **Vytvořit**. Plán se otevře nastavený na svůj začátek.
4. Tlačítkem **Upravit…** plán změníte: každý řádek je spoj s jízdou, prvním odjezdem, počtem vlaků,
   časem mezi nimi a barvou. **Přidat spoj** přidá řádek.

Plán s mnoha spoji snáze vytvoříte z [jízdního řádu](39-timetables.md), který zapíšete do tabulek.

Čas plánu běží od 0 do příjezdu posledního vlaku a ovládací tlačítka fungují stejně jako u jedné jízdy. Kreslí
se každý vlak, který je právě na cestě, nejvýše 24 najednou; vlak, který ještě neodjel nebo už dojel, je skrytý.
Kamery, údaje, karta **Podélný profil** (Profile) a jízda ve VR sledují jeden z nich. Jiný vlak začnete sledovat
kliknutím na něj ve 3D pohledu, na jeho čáru v diagramu nebo výběrem jeho názvu v seznamu vedle diagramu. Jednu
jízdu přehrajete znovu tak, že ji zvolíte ve výběru jízdy, který plány uvádí pod nadpisem **Několik vlaků**.

Přejezdy a návěstidla reagují na každý vlak: přejezd se uzavře pro první a otevře se za posledním,
návěstidlo ukazuje návěst Stůj, dokud je mezi ním a dalším návěstidlem nějaký vlak.

Po úpravě trati vypočtěte jízdy znovu: plán převezme novou jízdu na stejné koleji, se stejným vozidlem, směrem,
stupněm a vzorem zastavování. Spoj, jehož jízda už neexistuje, se vynechá a stavový řádek to oznámí.

### Nákresný jízdní řád

Karta **Vlaky** kreslí plán jako nákresný jízdní řád (grafikon): čas běží zleva doprava, vzdálenost zdola
nahoru a každý vlak je čára v barvě svého spoje. Strmá čára znamená rychlý vlak, vodorovná stojící. Šedé pásy
jsou zastávky. Po stisknutí **Otočit osy** je vzdálenost vodorovně a čas běží shora dolů.

Modrá čára je aktuální čas: tažením nebo kliknutím mimo čáry vlaků se v čase posunete. Jeden diagram ukazuje jednu
kolej a koleje z ní odvozené; jezdí-li plán po více tratích, zvolte trať nad seznamem vlaků.

Červené kroužky označují místa, která stojí za pozornost, a seznam vedle diagramu je vyjmenuje; kliknutím
přejdete na jejich čas:

- dva vlaky, které se **potkají na jedné koleji** tam, kde vedle neleží druhá kolej
  trati. Kolejová rozvětvení se neberou v úvahu, takže krátká výhybna musí být kolejí trati;
- vlak, který jede po téže koleji za jiným **blíže, než je mez** plánu (120 s, pokud ji v plánu nezměníte v
  poli **Vyznačit následné vlaky pod [s]**). Čas se měří od čela k čelu na jednom místě.

## Sledování vlaku kamerami

Všechny čtyři kamery vlak sledují ([kapitola 4](04-viewport-and-navigation.md#čtyři-kamery)):

- **Orbit** drží čelní vozidlo s mírným zpožděním uprostřed pohledu, zatímco kamerou otáčíte a přibližujete;
- **U trati** sleduje vlak ze strany od koleje a jakmile projede, přesune se vpřed podél trati;
- **Kabina** vás posadí na místo řidiče, s hodnotami jízdy na pultu;
- **Čelo** ukazuje trať z místa těsně před vlakem, bez čehokoli ve výhledu.

[Mapa a údaje o trati](04-viewport-and-navigation.md#mapa-a-údaje-o-trati) v rohu pohledu ukazují, kde vlak je a jaká je tam kolej.

## Sledování jízdy na kartě Podélný profil

Karta **Podélný profil** vedle karty **Časová osa** ukazuje terén a výšku temene kolejnice v okolí vlaku s
kurzorem u čelního vozidla, který se pohybuje spolu s přehráváním. Kliknutím do podélného řezu přesunete jízdu
do okamžiku, kdy vlak poprvé dosáhne staničení, na které jste klikli. Viz [kapitola
6](06-terrain-and-imagery.md#karta-podélný-profil).

---

Předchozí: [Okno, kamery a režimy zobrazení](04-viewport-and-navigation.md) · Další:
[Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md)
