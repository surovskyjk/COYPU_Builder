# 5. Přehrávání jízdy vlaku

[Obsah](index.md) · [English](../en/05-kinematic-playback.md)

**Jízda** je cesta vlaku, kterou simuloval program COYPU: pro každý okamžik to, kde se vlak na trati nachází
a jak rychle jede, a k tomu zastavení s dobami pobytu. COYPU Builder sám nic nesimuluje. Přehrává jízdu
přesně tak, jak ji vypočetl COYPU: vlak je ve správný čas ve správném staničení, jeho vozidla sledují
oblouky a převýšení i sklon je naklánějí.

Jízdy pocházejí z projektu programu COYPU (`.coypu`), který otevřete tlačítkem **Open run…** (otevřít jízdu;
[kapitola 3](03-projects-and-alignments.md#otevření-jízdy-z-programu-coypu-coypu)). Samotná trasa LandXML
žádnou jízdu nemá; karta **Timeline** (časová osa) pak uvádí *Open a COYPU run to play it here* (otevřete
jízdu COYPU a přehrajte ji zde).

## Která jízda se přehrává

Projekt programu COYPU může obsahovat několik jízd; **Inspector** (inspektor) ukazuje jejich počet pod
položkou **Contents** (obsah; například *1 alignment · 2 runs · 0 sources*). Okno přehrává **první jízdu**
projektu, a to na první trase. Ostatní jízdy zůstávají v projektu a ukládají se s ním.

Vlak se sestaví z vestavěného katalogu vozidel aplikace Builder podle názvu vozidla, který COYPU u jízdy
uložil. Katalog obsahuje tři vozidla: *DMU BR 650 (CD 840)*, *Generic BEMU* a *Generic low-floor tram*.
Vozidla se vykreslují jako jednoduché skříně podle svých rozměrů, ne jako podrobné modely. Pokud vozidlo
první jízdy v katalogu není, vlak se nesestaví a časová osa zůstane prázdná (viz
[Řešení problémů](10-troubleshooting.md#po-open-run-zůstane-časová-osa-prázdná)).

## Výpočet jízd

Builder umí jízdy také sám vypočítat, a to stejnými výpočetními jádry, jaká používá COYPU. Příkaz
**Compute runs** (vypočítat jízdy) najdete ve skupině **Runs** (jízdy) na kartě pásu karet **Animate**
(animace); ve stylu Sandbox se jmenuje **Compute**.

1. Vyberte trasu na panelu **Layers** (vrstvy). V projektu s jedinou trasou není výběr potřeba.
2. Klikněte na **Compute runs**. Stavový řádek ukazuje průběh: *Computing runs: reading the inputs…* (čtení
   vstupů), potom *Computing runs: the engines are running…* (výpočetní jádra běží). Po dobu výpočtu se
   příkaz jmenuje **Stop computing** (zastavit výpočet).
3. Po skončení výpočtu stavový řádek uvede, kolik jízd vzniklo, například *4 runs computed in 8.1 s*.

Výpočet zastavíte kliknutím na **Stop computing**. Výpočetní jádra se ihned zastaví a jízdy zůstanou, jak
byly.

Co výpočetní jádra počítají:

- dovolené rychlosti trasy pro stupně návrhu převýšení, s návrhovým stupněm podle nastavení projektu
  COYPU (bez nastavení I150);
- pro každé vozidlo projektu jízdu v obou směrech na tomto stupni. Vozidlo schválené pro menší převýšení,
  než stupeň připouští, na něm jízdu nedostane.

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

Výpočet nahradí dřívější vypočtené jízdy týchž vozidel a směrů; importované jízdy zůstanou. Jízdy patří ke
kroku historie, v němž byly vypočteny: vrácení kroku vrátí jízdy vypočtené před poslední změnou, opět se
značkou **computed**, a opakování kroku vrátí ty novější.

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
