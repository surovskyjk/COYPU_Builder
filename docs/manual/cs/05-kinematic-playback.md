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
