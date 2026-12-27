# 5. Přehrávání jízdy vlaku

[Obsah](index.md) · [English](../en/05-kinematic-playback.md)

**Jízda** je vypočtená cesta vlaku: pro každý okamžik to, kde se vlak na trati nachází a jak rychle jede, a k tomu
zastavení s dobami pobytu. COYPU Builder přehrává jízdu přesně tak, jak byla vypočtena: vlak je ve správný čas ve
správném staničení, jeho vozidla sledují oblouky a převýšení i sklon je naklánějí.

Jízdy pocházejí ze dvou míst:

- projekt programu COYPU (`.coypu`) přinese jízdy, které vypočetl COYPU, když jej otevřete tlačítkem **Open run…**
  (otevřít jízdu; [kapitola 3](03-projects-and-alignments.md#otevření-jízdy-z-programu-coypu-coypu));
- **Compute runs** (vypočítat jízdy) je vypočte přímo v Builderu stejnými výpočetními jádry ([níže](#výpočet-jízd)).

Dokud projekt žádnou jízdu nemá, karta **Timeline** (časová osa) uvádí *Compute runs on the
Animate tab, or open a COYPU run, to play a train here* (vypočtěte jízdy na kartě Animate, nebo otevřete jízdu COYPU).

## Která jízda se přehrává

Projekt programu COYPU může obsahovat několik jízd; **Inspector** (inspektor) ukazuje jejich počet pod
položkou **Contents** (obsah; například *1 alignment · 2 runs · 0 sources*). Okno začíná první jízdou. Jinou
zvolíte ve výběru jízdy vlevo v řádku posuvníku na kartě **Timeline** ([níže](#jízdy-seskupené-podle-vozidla)).

Každé vozidlo projektu COYPU se stane vlakem projektu, pojmenovaným tak, jak ho pojmenoval COYPU, ať pro
něj COYPU jízdu uložil, nebo ne. Vlak se vykreslí podle vestavěného katalogu vozidel aplikace Builder, shoduje-li
se název s některým jeho vozidlem: *DMU BR 650 (CD 840)*, *Generic BEMU*, *Generic low-floor tram* a další
obecné soupravy (elektrická jednotka, lokomotiva s vozy, nákladní vlak, tramvaje, trolejbus, autobus a služební
automobil). Jiné vozidlo se vykreslí jako obecná souprava jeho délky. Výpočetní jádra počítají vozidlo vždy
s jízdními daty, která pro ně COYPU uložil, takže vykreslení jeho jízdy nemění (viz také
[Řešení problémů](10-troubleshooting.md#po-open-run-zůstane-časová-osa-prázdná)).

### Jak vozidla vypadají

Každé vozidlo je model, který Builder vytvoří z jeho rozměrů a barvy: tvarovaná skříň s dveřmi a stanovištěm
řidiče, podvozky, kola, která se otáčejí podle ujeté dráhy, spřáhla nebo přechodové měchy, které se v oblouku
ohýbají, a u elektrického vozidla sběrač zvednutý těsně pod obvyklou výšku trolejového drátu (5,5 m). Okny je vidět
dovnitř na sedadla, madla a pult řidiče. Panel nad čelním sklem a vedle dveří ukazuje poslední zastavení jízdy,
nebo název vozidla, když jízda žádné zastavení nemá.

Bílá světla vpředu a červená vzadu ukazují, kterým směrem vlak jede. Když je slunce nízko nebo pod obzorem,
rozsvítí se světla uvnitř a čelní světla osvětlí trať. Čas slunce nastavíte v okně Settings
(nastavení, [kapitola 28](28-presentation-and-output.md#slunce)).

Modely představují obecné druhy vozidel, ne kopie skutečných, a čísla na nich jsou vymyšlená. Délka, šířka a výška
pocházejí z katalogu, takže skříň nikdy nezabere více místa, než jí katalog dává. Do 30 m od kamery se vlak kreslí
se všemi podrobnostmi, do 150 m jednodušeji a dál jen jako prostý tvar. Vzhled pro VR začíná druhým stupněm.

**Livery** (nátěr) ve skupině **Runs** (jízdy) na kartě **Animate** (animace) natře zobrazený vlak jedním ze šesti
vzorů: **Band** (pás), **Sweep** (šikmá čela), **Halves** (dvě půlky), **Ribbon** (stuha), **Lined** (linky) nebo
**Slats** (lamely). Vzor si ponechá barvu vozidla a **Usual for the vehicle** (obvyklý pro vozidlo) vrátí ten, který
zvolil Builder. Volba se uloží s vozidlem do projektu a příkaz **Undo** (zpět) ji vezme zpátky.

![Čtyři vozidla, pohled šikmo zepředu: elektrická jednotka, lokomotiva s vozy, nízkopodlažní tramvaj a večer rozsvícený motorový vůz](../img/05-vehicles.png)

Otevře se i projekt COYPU uložený bez jízd: přijde jeho trasa, zastavení, nastavení i vozidla a stavový
řádek uvede *the archive saved no run for …, so they come without runs; compute them with Compute runs*
(archiv pro tato vozidla neuložil žádnou jízdu; vypočtěte je příkazem Compute runs). Projekt, který uložil
jen část jízdy, se odmítne, protože takové jízdě nelze věřit.

## Výpočet jízd

Builder umí jízdy také sám vypočítat, a to stejnými výpočetními jádry, jaká používá COYPU. Příkaz
**Compute runs** (vypočítat jízdy) najdete ve skupině **Runs** (jízdy) na kartě pásu karet **Animate**
(animace); ve stylu Sandbox se jmenuje **Compute**.

1. Vyberte trasu na panelu **Layers** (vrstvy). V projektu s jedinou trasou není výběr potřeba.
2. Klikněte na **Compute runs**. Otevře se dialog **Compute runs** s názvem trasy a s tím, co se má počítat:
   - **Vehicles** (vozidla): všechny vlaky projektu, u každého odkud pocházejí jeho jízdní data (*from the
     archive*, z archivu, nebo *Builder catalogue*, katalog aplikace Builder). **All** (vše) a **None** (nic)
     vyberou všechny vlaky nebo žádný. Popisek vlaku jmenuje stupně, na kterých smí jet. **Add vehicle…** (přidat
     vozidlo) vloží do projektu vozidlo vestavěného katalogu, nejprve ta pro druh dopravy trasy, takže lze projet
     i trať, kterou jste nakreslili. Hodnoty katalogu jsou zaokrouhlené a vymyšlené;
   - **Tiers** (stupně): stupně návrhu převýšení **I100**, **I130**, **I150** a **K**, vybraný je návrhový
     stupeň podle nastavení projektu COYPU (bez nastavení I150). **TTP**, zveřejněná traťová rychlost, se
     nabízí, nese-li ji projekt COYPU; na TTP výpočetní jádra nenavrhují převýšení a smí na něm jet každé
     vozidlo;
   - **Stopping pattern** (vzor zastavování): **Os** zastavuje ve všech zastaveních, **Sp** a **Ex** v těch,
     která jejich vzor uvádí. Vybraný je vzor, který měl projekt COYPU aktivní;
   - **Directions** (směry): **Forward** (tam) a **Reverse** (zpět), vybrané oba.
3. Řádek pod volbami říká, kolik jízd volba dá, například *This makes 6 runs: 2 vehicles × 2 tiers × 2
   directions, less 2 runs of vehicles on tiers they are not permitted on* (6 jízd: 2 vozidla × 2 stupně
   × 2 směry, bez 2 jízd vozidel na stupních, na kterých jet nesmí). Řídí se každou změnou okamžitě.
4. Klikněte na **Compute** (vypočítat). Dialog ukazuje průběh: *Computing runs: reading the inputs…* (čtení
   vstupů), potom *Computing runs: the engines are running…* (výpočetní jádra běží), a vedle něj **Cancel**
   (zrušit). Po dobu výpočtu se příkaz na pásu karet jmenuje **Stop computing** (zastavit výpočet).
5. Po skončení výpočtu se dialog zavře a stavový řádek uvede, kolik jízd vzniklo, například *4 runs computed
   in 8.1 s*.

![Dialog Compute runs nad tratí Kralupy po předvolbě The archive's scenarios: dvě vozidla z archivu, ze stupňů I100 až K vybraný I150, vzor Os a směr Forward, a řádek This makes 2 runs: 2 vehicles × 1 tier × 1 direction](../img/05-compute-dialog.png)

Výpočet zastavíte kliknutím na **Cancel** v dialogu nebo na **Stop computing** na pásu karet. Výpočetní
jádra se ihned zastaví, jízdy zůstanou, jak byly, a dialog to oznámí.

Obsahuje-li projekt COYPU matici scénářů (jízdy, které dávkový výpočet COYPU spočítal pro každé vozidlo,
stupeň, vzor a směr), vyplní **The archive's scenarios** (scénáře archivu) volbu podle ní: vozidla, stupně,
vzor a směry matice. Výpočet pak dá jízdy, které matice jmenuje.

Co výpočetní jádra počítají:

- dovolené rychlosti trasy pro vybrané stupně návrhu převýšení;
- pro každé vybrané vozidlo jízdu na každém vybraném stupni v každém vybraném směru se zastaveními podle
  vzoru. Vozidlo schválené pro menší převýšení, než stupeň připouští, na něm jízdu nedostane a stavový řádek
  takové dvojice spočítá. Vozidlo s vlastním rychlostním profilem v COYPU jede tento profil na každém stupni
  a jeho jízda to uvádí v upozornění.

Vozidla a nastavení jsou ta z otevřeného projektu COYPU, takže jízda vypočtená z otevřeného projektu COYPU
odpovídá tomu, co vypočte COYPU. Vypočte se i vozidlo z vlastního katalogu aplikace Builder, jeho jízdy
však nesou upozornění *not COYPU-comparable* (nesrovnatelné s COYPU): COYPU toto vozidlo nikdy nepočítal.
Vozidla katalogu Builder zatím nemají jízdní data, proto se zatím vynechají a stavový řádek uvede, kolik
jich bylo.

První výpočet trvá o několik sekund déle než samotná výpočetní jádra, protože se spouštějí v samostatném
procesu. Opakovaný výpočet bez jakékoli změny je okamžitý: Builder si poslední výsledky v rámci relace
pamatuje. Vypočtené jízdy se do souboru projektu neukládají; po otevření projektu je vypočtěte znovu.

Soubor projektu si ponechává to, co výpočetní jádra čtou: importovaný text LandXML trasy, vozidla COYPU
a nastavení a zastavení archivu. Výpočet po otevření projektu proto dá bit po bitu tytéž jízdy a rychlosti
jako před uložením. Přejmenování importované trasy na tom nic nemění. Jakmile se změní její geometrie,
výpočetní jádra čtou LandXML, které o ní zapíše Builder; vrácení kroku zpět k importované trase znovu čte importovaný text. Text se
neponechá, obsahuje-li soubor více tras, je-li trasa optimalizovanou geometrií archivu COYPU, přesahuje-li
soubor velikost, jakou smí ponechaný text mít, nebo uložila-li projekt starší verze aplikace Builder. Pak
výpočetní jádra čtou LandXML aplikace Builder a stavový řádek připojí *The engines read Builder's own
geometry, not the imported file, so the runs may not match COYPU's bit for bit.* (jádra četla geometrii
aplikace Builder, ne importovaný soubor, takže jízdy nemusí bit po bitu odpovídat COYPU).

### Vypočtené a zastaralé jízdy ve výběru jízdy

Výběr jízdy na levém konci posuvného řádku uvádí vypočtené jízdy za importovanými, každou se značkou za
názvem:

- **computed** (vypočteno): jízdu vypočetla výpočetní jádra z projektu v jeho současné podobě;
- **computed, stale** (vypočteno, zastaralé): projekt se od výpočtu jízdy změnil (úpravou, vrácením nebo
  opakováním kroku). Jízda se dál přehrává, ale už nemusí odpovídat trati. Aktualizujete ji dalším
  kliknutím na **Compute runs**;
- samotné **stale** (zastaralé) označuje importovanou jízdu, jejíž návrh se od připojení změnil nebo zmizel.

Popisek značky říká totéž celou větou.

Jízdu určuje její trasa, vozidlo, směr, stupeň a vzor. Výpočet nahradí jen dřívější vypočtené jízdy se
stejnou pěticí; importované jízdy zůstanou, stejně jako jízdy ostatních stupňů a vzorů. Jízdy patří ke kroku
historie, v němž byly vypočteny: vrácení kroku vrátí jízdy vypočtené před poslední změnou, opět se značkou
**computed**, a opakování kroku vrátí ty novější.

### Jízdy seskupené podle vozidla

Má-li vozidlo více jízd, uvádí je výběr pod nadpisem s názvem vozidla a každá jízda čte svůj stupeň, vzor
a směr, například *I130 · Os · forward*, a potom svou značku. Zavřený výběr čte vozidlo a jízdu, například
*DMU BR 650 (CD 840) · I130 · Os · forward*. Jízda, kterou nelze přehrát, je šedá a důvod uvádí její
popisek. Jízdu přehrajete jejím výběrem; nadpis nepřehraje nic.

![Otevřený výběr jízdy nad tratí Kralupy: jízdy každého vozidla pod jeho názvem, každá se stupněm, vzorem a směrem, vypočtené se značkou computed](../img/05-run-picker-groups.png)

Při více než 12 jízdách zúží **Filter** (filtr) vedle výběru seznam na jedno vozidlo, jeden stupeň nebo jeden
směr; přehrávaná jízda je uvedena vždy. Obsahuje-li matice scénářů projektu COYPU vozidlo, stupeň, vzor
a směr jízdy, dává popisek jízdy čas COYPU vedle času aplikace Builder, například *Origin to destination:
COYPU 18:42.1, Builder 18:42.1* (z výchozího do cílového zastavení).

### Pás Speeds v profilu

Je-li návrh otevřen v profilu v režimu úprav (viz
[Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)), pás **Speeds** (rychlosti) pod
ostatními pásy kreslí dovolené rychlosti, které pro návrh vypočetla výpočetní jádra, v km/h:

- jednu čáru pro každý stupeň návrhu převýšení (I100, I130, I150 a K) vlastní barvou, s názvem nad pásem.
  Stupeň, jehož výpočet nekonvergoval, nese označení *provisional* (předběžný);
- traťovou rychlost návrhu jako čárkovanou čáru s popiskem, například *Line speed 120 km/h*;
- číslo vlevo nahoře je horní mez rychlostní osy pásu, která začíná na 0.

Seznam stupňů nad profilem (**All tiers** – všechny stupně, **Tier I150** – stupeň I150, …) ukáže jeden stupeň
nebo všechny. Najetím ukazatelem na pás přečtete staničení a rychlost nejbližší čáry. Pás sleduje i sdílený
kurzor staničení a čte rychlost každého stupně v jeho místě.

Nemá-li návrh vypočtené rychlosti, pás to oznámí větou *No speeds computed for this design.* (pro tento návrh
nejsou vypočteny rychlosti) a vpravo od toho nabídne **Compute speeds** (vypočítat rychlosti), které návrh
vypočte stejně jako **Compute runs**. Po úpravě, vrácení nebo opakování kroku čáry zesvětlí a pás uvede
*Stale: compute again* (zastaralé, vypočtěte znovu) a vedle toho **Compute speeds**; vrácení kroku zpět do
vypočteného stavu je opět zaktualizuje. Pás skryjete z nabídky **Bands** jako kterýkoli jiný pás.

## Karta Timeline

![Karta Timeline: ovládací tlačítka, seznam rychlosti přehrávání s hodnotou 1×, tlačítko opakování, údaje 3:05.3 / 19:19.1, km 3.082, 104.7 km/h a pod nimi posuvný řádek s průběhem rychlosti a značkami zastavení; popisek uvádí zastavení Neratovice, km 0.376, pobyt 30 s](../img/05-timeline.png)

Horní řádek zleva doprava (tlačítka ukazují ikony; jejich názvy jsou v popiscích):

| Tlačítko (popisek) | Klávesa | Činnost |
|---|---|---|
| **To start (Home)** (na začátek) | **Home** | Přejít na začátek jízdy. |
| **Previous stop (Ctrl+Left)** (předchozí zastavení) | **Ctrl+Left** (Ctrl+šipka vlevo) | Přejít na příjezd do předchozího zastavení. |
| **Play (Space)** / **Pause (Space)** (přehrát / pozastavit) | **Space** (mezerník) | Přehrát nebo pozastavit. |
| **Next stop (Ctrl+Right)** (další zastavení) | **Ctrl+Right** (Ctrl+šipka vpravo) | Přejít na příjezd do dalšího zastavení. |
| **To end (End)** (na konec) | **End** | Přejít na konec jízdy. |
| seznam rychlostí, **Playback rate ([ and ] step through them)** (rychlost přehrávání; klávesy [ a ] je procházejí) | **[** pomaleji, **]** rychleji | Zvolit rychlost přehrávání. |
| **Loop the run** (opakovat jízdu) | — | Po skončení jízdy ji spustit znovu od začátku. |

Za nimi následují údaje: čas jízdy a její celková doba (*minuty:sekundy.desetiny*, od jedné hodiny
*hodiny:minuty:sekundy*), staničení čelního vozidla (*km 3.082*) a jeho rychlost (*104.7 km/h*). Je-li okno
dost široké, následuje ještě název jízdy.

Rychlosti přehrávání jsou **0.25×**, **0.5×**, **1×**, **2×**, **4×**, **8×** a **16×**. Při **1×** trvá jízda
stejně dlouho jako skutečná cesta.

Další klávesy:

| Klávesa | Činnost |
|---|---|
| **Left** / **Right** (šipka vlevo / vpravo) | O sekundu zpět / vpřed (podržením klávesy se krok opakuje). |
| **Shift+Left** / **Shift+Right** | O deset sekund zpět / vpřed. |

Na české klávesnici se **[** a **]** píší klávesami **AltGr+F** a **AltGr+G**; Builder je přijímá.

Klávesy nefungují, když má fokus textové pole, když je otevřen dialog nebo nabídka nebo když se projekt
otevírá či ukládá. Má-li fokus nějaké pole, klikněte nejprve do 3D pohledu.

### Posuvný řádek

Dolní řádek je časovou osou celé jízdy:

- slabá křivka je průběh rychlosti vlaku v čase;
- každé zastavení je oranžová značka v okamžiku příjezdu a stínovaný úsek až do odjezdu. Když na něj najedete
  ukazatelem myši, zobrazí se název zastavení, jeho staničení a doba pobytu, například
  *Neratovice — km 0.376, dwell 30 s* (pobyt 30 s);
- modrá čára je aktuální čas (přehrávací hlava).

Když najedete ukazatelem kamkoli jinam na řádek, zobrazí se čas a staničení v tomto místě, například
*10:00.0 · km 9.690*.

Pohyb v čase:

1. Klikněte na místo v řádku; přehrávání skočí na tento čas.
2. Nebo táhněte podél řádku. Během tažení se přehrávaná jízda pozastaví; po uvolnění tlačítka myši se
   přehrává dál.

### Na konci jízdy

Na konci se hodiny zastaví. **Play** pak spustí jízdu znovu od začátku. Je-li zapnuto tlačítko opakování,
jízda se spustí znovu sama.

## Několik vlaků najednou

**Plán** přehrává několik jízd podle jedněch hodin, například tramvaje obou směrů, které se potkají v
zastávce. Je součástí projektu: každá jeho změna je jeden krok historie a ukládá se s projektem. Plán nic
nepočítá. Každý jeho **spoj** (service) je jedna z jízd projektu, vypočtená nebo importovaná, která začne v
zadaném čase a může se opakovat.

![Dvě tramvaje stojí v opačných směrech u nástupišť zastávky a výběr na kartě Timeline ukazuje název plánu](../img/05-several-trains.png)

1. Vypočtěte nebo importujte jízdy, pro každý směr jednu. Na dvoukolejné trati vypočtěte jízdu opačného
   směru na druhé koleji ([Výpočet jízd](#výpočet-jízd)).
2. Ve spodním panelu otevřete kartu **Trains** (vlaky) a klikněte na **Make a plan…** (vytvořit plán).
3. Zvolte **Forward run** (jízda vpřed) a **Reverse run** (jízda zpět, nebo **None**, žádná), **Time between
   departures** (čas mezi odjezdy) a **Trains each way** (počet vlaků v každém směru) a klikněte na
   **Make**. Plán se otevře na svém začátku.
4. Tlačítkem **Edit…** (upravit) plán změníte: každý řádek je spoj s jízdou, prvním odjezdem, počtem vlaků,
   časem mezi nimi a barvou. **Add a service** (přidat spoj) přidá řádek.

Hodiny plánu běží od 0 do příjezdu posledního vlaku a ovládací tlačítka fungují stejně jako u jedné
jízdy. Kreslí se každý vlak, který je právě na cestě, nejvýše 24 najednou; vlak, který ještě neodjel
nebo už dojel, je skrytý. Kamery, údaje, karta Profile a jízda ve VR sledují jeden z nich. Jiný vlak
začnete sledovat kliknutím na něj ve 3D pohledu, na jeho čáru v diagramu nebo výběrem jména v seznamu
vedle. Jednu jízdu přehrajete znovu tak, že ji zvolíte ve výběru jízdy, který plány uvádí pod nadpisem
**Several trains** (několik vlaků).

Přejezdy a návěstidla reagují na každý vlak: přejezd se uzavře pro první a otevře se za posledním,
návěstidlo ukazuje stůj, dokud je mezi ním a dalším návěstidlem nějaký vlak.

Po úpravě trati vypočtěte jízdy znovu: plán převezme novou jízdu na stejné koleji, se stejným vozidlem,
směrem, stupněm a zastavováním. Spoj, jehož jízda už neexistuje, se vynechá a stavový řádek to oznámí.

### Nákresný jízdní řád

Karta **Trains** kreslí plán jako nákresný jízdní řád (grafikon): čas běží zleva doprava, vzdálenost zdola
nahoru a každý vlak je čára v barvě svého spoje. Strmá čára je rychlý vlak, vodorovná stojící. Šedé pásy
jsou zastávky. **Turn the axes** (otočit osy) dá vzdálenost vodorovně a čas shora dolů.

Modrá čára jsou hodiny: tažením nebo kliknutím vedle čar se posunete v čase. Jeden diagram ukazuje jednu
kolej a koleje z ní odvozené; jezdí-li plán po více tratích, zvolte trať nad seznamem vlaků.

Červené kroužky označují místa, která stojí za pozornost, a seznam vedle diagramu je vyjmenuje; kliknutím
přejdete na jejich čas:

- dva vlaky, které se **potkají na jedné koleji** (meet on one track) tam, kde vedle neleží druhá kolej
  trati. Kolejová rozvětvení se neberou v úvahu, takže krátká výhybna musí být kolejí trati;
- vlak, který jede po téže koleji za jiným **blíže, než je mez** plánu (120 s, pokud ji v plánu nezměníte v
  poli **Mark followers under**). Čas se měří od čela k čelu na jednom místě.

## Sledování vlaku kamerami

Všechny tři kamery vlak sledují ([kapitola 4](04-viewport-and-navigation.md#tři-kamery)):

- **Orbit** drží čelní vozidlo s mírným zpožděním uprostřed pohledu, zatímco kamerou otáčíte a přibližujete;
- **Wayside** sleduje vlak ze strany od koleje a poté, co vlak projede, se posune vpřed podél trati;
- **Cab** ukazuje trať před vlakem z čelního vozidla.

## Sledování jízdy na kartě Profile

Karta **Profile** (podélný řez) vedle karty **Timeline** ukazuje terén a výšku temene kolejnice v okolí vlaku
s kurzorem u čelního vozidla, který se pohybuje spolu s přehráváním. Kliknutím do podélného řezu přesunete
jízdu do okamžiku, kdy vlak poprvé dosáhne staničení, na které jste klikli. Viz
[kapitola 6](06-terrain-and-imagery.md#karta-profile).

---

Předchozí: [Okno, kamery a režimy zobrazení](04-viewport-and-navigation.md) · Další:
[Terén, letecké snímky a podélný řez terénem](06-terrain-and-imagery.md)
