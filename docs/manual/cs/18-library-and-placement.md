# 18. Knihovna a umísťování objektů

[Obsah](index.md) · [English](../en/18-library-and-placement.md)

**Knihovna** obsahuje objekty, které můžete vložit do projektu: vybavení jako stožáry a návěstní sloupky,
mobiliář jako lavičky a sloupky, díly konstrukcí a vegetaci. Objekty umísťujete po jednom, v řadě podél
koleje nebo rozptýleně v ploše. Objekt umístěný na koleji si pamatuje staničení a odsazení, a proto se při
úpravě koleje posune s ní.

Vše najdete na kartě pásu karet **Model**:

| Skupina | Tlačítko | Co dělá |
|---|---|---|
| **Knihovna** (Library) | **Knihovna** | Zobrazí nebo skryje panel knihovny |
| | **Umístit** | Umístí vybranou položku, jeden objekt po druhém |
| | **Řada** | Umístí vybranou položku podél koleje s danou roztečí |
| | **Rozptýlit** | Rozptýlí vybranou položku v ploše |
| | **Importovat…** | Přenese do knihovny vlastní 3D model (viz [Import modelu](#import-modelu)) |
| | **Importovat balíček…** | Načte balíček položek, pravidel a řezů (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)) |
| | **Štítek** | Přidá jméno do 3D pohledu (viz [kapitola 4](04-viewport-and-navigation.md#jména-ve-3d-pohledu)) |
| **Přichycení** | **Kolej** | Přichytí ukazatel k nejbližší koleji do 20 m |
| | **Výška** | Výška, do které se objekt umístí; aktuální volbu uvádí nápis na tlačítku |
| | **Připojení** | Přichytí k bodu připojení umístěného objektu do 0,5 m, například ke konzole stožáru |

## Panel knihovny

Ve stylu rozhraní **Technický** je panel pod panelem **Vrstvy** (Layers), ve stylu **Sandbox** se otevře pod tlačítkem
**Knihovna**. Uvádí každou položku s malým obrázkem, titulkem a licencí. Titulky jsou v jazyce rozhraní, česky
nebo anglicky. Dlouhý titulek zabere dva řádky a končí výpustkou. Když na položku ukážete, přečtete si ho celý,
i s vlastním názvem položky, například `platform_lamp_double`, a s balíčkem, ze kterého pochází. Název používají
pravidla a sestavy, titulek slouží jen ke čtení. Vaše vlastní položka může mít `title` s oběma texty; bez něj
knihovna ukáže její název s mezerami.

- Pole **Hledat v knihovně** ponechá položky, jejichž titulek, název, druh, popis, licence, skupina nebo hledaná
  slova obsahují všechna zadaná slova. Hledá v titulcích obou jazyků, s háčky i bez nich: *návěstidlo* nebo
  *navestidlo*.
- Dva seznamy filtrují podle **druhu** (**Vybavení**, **Mobiliář**, **Části stavebních objektů**, **Vegetace**) a podle
  **druhu dopravy** (železnice, tramvaj, trolejbus, obslužná komunikace).
- Třetí seznam vedle **Oblíbené** filtruje podle **skupiny**: **Kolej**, **Nástupiště**, **Návěstidla**,
  **Návěsti**, **Ulice**, **Vegetace**.
- **Hvězdička** označí položku jako oblíbenou. Oblíbené jsou na začátku seznamu a volba **Oblíbené**
  skryje ostatní. Oblíbené se ukládají do nastavení, takže při dalším spuštění aplikace zůstanou.
- Kliknutím položku vyberete pro nástroje, dvojklikem ji vyberete a rovnou spustíte **Umístit**.
- **Nová sestava…** a **Upravit sestavu…** otevřou editor sestav (viz [Sestavení sestavy](#sestavení-sestavy)).

Obrázky se vykreslí při prvním zobrazení položky a uloží se, takže se seznam příště otevře rychle.

## Návěsti a návěstidla

![Knihovna s návěstidly, na každém obrázku je vidět návěstní štít](../img/18-signals.png)

**Návěsti** obsahuje rychlostníky, tabule s kilometry, sklonovníky, tabule k pískání, zastavení a názvy stanic,
**Návěstidla** hlavní, předvěstní a seřaďovací návěstidla. Nepatří žádné konkrétní zemi; českou sadu obsahuje
český balíček (viz [Český balíček pro železnici](35-czech-pack.md)). Obrázky ukazují jejich přední stranu.

- **Texty na tabuli** jsou parametry v Inspektoru: vyberte tabuli, napište nový text, například `80` nebo název
  stanice, a stiskněte `Enter`. Příliš dlouhý název se na tabuli zúží; když tabuli rozšíříte, písmena zůstanou
  stejně široká. Tabule s názvem stanice stojí podél nástupiště, při umístění ji proto otočte o 90°.
- **Co návěstidlo ukazuje**, určuje parametr **Aspect** (návěst): vyberte ji ze seznamu, například *stop*
  (Stůj), *clear* (Volno) nebo *caution* (Výstraha).
- **Při přehrávání jízdy** ukazuje hlavní návěstidlo, které vlak minul, návěst Stůj a návěstidlo před ním Volno.
  Platí to pro návěstidla na koleji vlaku, která jsou obrácená proti němu. Je to jen zobrazení: vybrané
  návěstidlo ukazuje svou vlastní návěst a na začátku jízdy ji ukazují všechna. Vypnete to řádkem **Návěstidla
  se řídí vlakem** ve skupině **Objekty** v panelu **Vrstvy**.

### Vestavěné vybavení

| Skupina | Položky |
|---|---|
| Kolej | pevné a brzdicí zarážedlo, zarážka kol, námezník, přestavník, ruční stavěcí páka, kolejnicový mazník, skříň ohřevu výhybek a zabezpečovacího zařízení, úsekový dělič, napínací závaží |
| Nástupiště | dva přístřešky, zastřešení, lavičky s opěradlem a bez něj, koš, svítidla s jedním a dvěma rameny, hodiny, informační tabule, automat na jízdenky, vitrína s jízdním řádem, vodicí linie, zábradlí, schody, rampa |
| Ulice | pouliční svítidla, sloupek, plot a branka, protihluková stěna a únikové dveře do ní, svodidlo, ochranná zábrana mostu nad trolejovým vedením, nádoba na posyp |
| Vegetace | smrk, lípa, bříza a jednoduchý strom |

Rozměry jsou zaokrouhlené ukázky, nikoli normy. Každá položka má několik parametrů, například délku nebo výšku,
s nejmenší a největší hodnotou; hodnotu mimo meze aplikace odmítne a obě meze uvede. Přístřešek, lavička nebo
skříň mají přední stranu vpravo od své podélné osy, takže vlevo od koleje stojí bez natočení čelem ke koleji.
Celé nástupiště vybavíte najednou podle části [Vybavení nástupiště](20-systems.md#vybavení-nástupiště).

## Import modelu

**Importovat…** přenese do knihovny vlastní 3D model jako novou položku: soubor glTF (`.gltf` nebo `.glb`),
soubor OBJ s barvami ze souboru MTL nebo prvky souboru IFC. Model má barvy svého souboru.

1. Klikněte na **Importovat…** a tlačítkem **Zvolit…** vyberte soubor, nebo zadejte jeho úplnou cestu.
2. **Osa vzhůru** a **Jednotka** určují, jak se soubor vykreslí. Ponechte volbu *Podle formátu*, pokud se model
   neukáže položený na boku nebo ve špatném měřítku: soubory glTF a OBJ se čtou s osou y nahoru v metrech,
   soubory IFC s osou z nahoru v metrech.
3. **Název** je název položky v knihovně, malými písmeny, číslicemi a podtržítky; když ho nevyplníte, použije
   se název souboru. **Druh** určuje, kam se položka zařadí. **Umístění** určuje, zda objekt zůstane tam, kam ho
   umístíte (*Kdekoli*), nebo si na koleji pamatuje staničení a odsazení (*Podél koleje*). **Výška** je
   výška, do které se umístí.
4. Vyplňte **Licence**, například `CC-BY-4.0`, a **Uvedení autorství**, tedy autora modelu. Obojí je povinné:
   přenáší se s každým objektem z modelu do uloženého projektu a knihovna u položky licenci zobrazuje.
5. Klikněte na **Importovat**. Ukazatel průběhu zobrazí čtení souboru a pak jeho ukládání do projektu.
   **Zrušit** import zastaví a nic se neuloží.

Po dokončení se dialog zavře, otevře se knihovna a nová položka je v ní vybraná i s obrázkem, připravená
pro **Umístit**, **Řada** nebo **Rozptýlit**. Import i nová položka jsou kroky historie, takže je **Zpět**
vrátí.

Když backend import odmítne, dialog uvede důvod a zůstane otevřený, abyste mohli údaje opravit. Prázdná licence
nebo autor se vyznačí u svého pole. Vlastní hlášení má poškozený soubor, model, který potřebuje kompresní
rozšíření glTF, jako je Draco, i model s daty mimo vlastní složku. Odmítnutý model se neuloží.

Model může mít až 5 000 000 trojúhelníků, 512 MiB dat a 64 úrovní vnořených částí. Textury se
nevykreslují: každý materiál si ponechá svou barvu.

## Sestavení sestavy

**Sestava** je skupina položek knihovny, které se umísťují společně, například stožár na základu s konzolou
a jejími izolátory. Sestavu vytvoříte v **editoru sestav**: tlačítko **Nová sestava…** pod seznamem
knihovny ho otevře s prázdnou sestavou a **Upravit sestavu…** (nebo pravé tlačítko myši na řádku sestavy)
otevře vybranou sestavu.

Editor má tři sloupce:

- **Díly** vypisuje díly sestavy, každý pod dílem, ke kterému je připojený. Pod nimi jsou položky a sestavy
  knihovny; **Hledat v knihovně** ponechá ty, jejichž název obsahuje všechna zadaná slova.
- **Náhled** ukazuje sestavu ve vlastním 3D pohledu. Tažením levým tlačítkem myši pohled otáčíte, pravým nebo
  prostředním ho posouváte a kolečkem přibližujete. Každý **bod připojení** je vykreslen jako tři krátké čáry:
  červená x, zelená y a modrá z. Kliknutím díl vyberete; zvýrazní se oranžově. **Text** ukazuje text sestavy
  (viz níže).
- Pravý sloupec ukazuje vybraný díl, nebo samotnou sestavu, když není vybraný žádný díl.

Díl přidáte tažením položky nebo sestavy ze seznamu do náhledu. První díl žádný bod nepotřebuje: stane se
základem sestavy. Každý další díl se připojí k bodu připojení některého dílu, který už v sestavě je. Během
tažení jsou body označené a ten nejbližší se zvýrazní, když je ukazatel do 0,5 m od něj; řádek nad pohledem
uvede dvojici bodů, například *Připojit bodem base k bodu mast.bracket*. Tam díl pusťte. Díl se připojí vlastním
bodem `base`, a když ho nemá, bodem `root`. Pustíte-li ho mimo všechny body, nepřidá se.

U vybraného dílu pravý sloupec ukazuje:

- **Název**: zadejte nový název malými písmeny, číslicemi a podtržítky a stiskněte `Enter`. Nový díl má název
  své položky, dokud ho nepřejmenujete.
- **Připojeno**: bod, ke kterému je díl připojený, a jeho vlastní bod.
- **Otočení**: otáčí díl kolem osy z (modré) jeho bodu připojení. Dvě tlačítka se šipkami ho otočí o 15°, s
  klávesou `Shift` o 5°; úhel můžete také zapsat a stisknout `Enter`.
- **Předané parametry**: parametry položky daného dílu. Prázdný parametr si ponechá výchozí hodnotu položky,
  zobrazenou šedě. Zadejte hodnotu s jednotkou, například `8 m`, nebo výraz z parametrů sestavy, například
  `mast_height` nebo `mast_height + 0.5 m`, a stiskněte `Enter`. Z nabídky se šipkou vedle parametru doplníte
  některý z parametrů sestavy. Text, například název na tabuli, se píše v rovných uvozovkách: `"Praha"`.
- **Odebrat díl** díl odebere. Díl, ke kterému jsou připojené jiné díly, lze odebrat až po nich.

Když není vybraný žádný díl, pravý sloupec ukazuje vlastní **Parametry** sestavy: změňte hodnotu
a stiskněte `Enter`, nebo zadejte název a hodnotu a klikněte na **Přidat**. Prázdná hodnota parametr odebere.

Karta **Text** ukazuje sestavu tak, jak se uloží. Každá změna v dílech, v náhledu nebo v pravém sloupci se v něm
hned projeví a řádky, kterých se změna netýká, zůstanou přesně takové, jaké byly, včetně komentářů. Do textu
můžete i psát: tak se mění název, popis, licence a autor. **Použít** (nebo `Ctrl+Enter`) text zkontroluje a
použije ho pro sestavu; **Vrátit** ukáže znovu platný text sestavy.

Když změna není možná, například kvůli neplatnému výrazu, neexistujícímu bodu nebo překročení limitu 256 dílů,
editor pod pohledem uvede důvod a sestavu ponechá beze změny; pole ukáže původní hodnotu a karta **Text**
vyznačí řádek daného dílu. V textu odmítnutém po stisknutí **Použít** se vyznačí chybný řádek a sloupec.

**Zpět** a **Znovu** procházejí změny provedené v editoru. **Uložit do projektu** přidá sestavu do knihovny
projektu v normalizovaném tvaru; je to jeden krok historie projektu, který lze vrátit. Knihovna ji pak ukáže
vybranou a připravenou pro **Umístit**, **Řada** nebo **Rozptýlit**. **Uložit jako soubor…** zapíše stejný text
do souboru `.yaml`. Zavíráte-li editor s neuloženými změnami, nejprve se zeptá.

Uložíte-li vestavěnou sestavu `catenary_mast_assembly` beze změny, zůstane v knihovně jen jednou; se změnou se
uloží jako nová sestava projektu.

## Umístění jednoho objektu

1. Vyberte položku v knihovně a klikněte na **Umístit**.
2. Pohybujte ukazatelem nad pohledem. Průsvitná kopie objektu, **náhled**, ukazuje, kde bude stát. Karta u
   ukazatele uvádí, k čemu se objekt přichytil, staničení (km), odsazení a výšku na koleji, nebo E, N a H mimo
   kolej, a natočení.
3. Klávesou `R` objekt otočíte o 15°, klávesami `Shift+R` o 5°. Klávesou `H` změníte výškovou
   referenci.
4. Kliknutím objekt umístíte. `Ctrl`+klik jej umístí a nástroj zůstane aktivní pro další objekt. `Esc`
   nástroj ukončí.

Náhled zoranžoví, když zvolená vztažná výška v daném místě není k dispozici, například terén v místě, kde není načten.

**Vztažná výška.** Klávesa `H` postupně volí: vlastní výšku položky, temeno kolejnice, pláň, terén a výšku
ukazatele. Aktuální volbu uvádí nápis na tlačítku **Výška**.

## Řada podél koleje

1. Vyberte položku, například stožár trakčního vedení, a klikněte na **Řada**.
2. Klikněte na začátek na koleji a potom na konec.
3. Přesuňte ukazatel na stranu, kam objekty patří: strana a odsazení se řídí ukazatelem. Náhled ukazuje všechny
   objekty řady.
4. Do karty zadejte **rozteč**: číslo v metrech, například `60`, nebo tabulku podle poloměru oblouku, například
   `0: 45; 2000: 60` (45 m tam, kde je poloměr menší než 2000 m, jinde 60 m). Klávesou `Enter` v poli hodnotu
   použijete.
5. Klávesou `Enter` řadu umístíte. `Esc` nástroj ukončí.

Karta uvádí staničení, stranu a odsazení a počet objektů v řadě.

## Rozptýlení v ploše

1. Vyberte položku, například strom, a klikněte na **Rozptýlit**.
2. Klikněte na vrcholy plochy. Klávesa `Backspace` odebere poslední vrchol.
3. Klávesou `Enter` plochu uzavřete (potřebuje alespoň tři vrcholy).
4. V kartě nastavte **hustotu** (objektů na hektar), **nejmenší vzdálenost** mezi nimi a **semínko náhody**.
   Stejné semínko dá vždy stejné rozmístění.
5. Dalším stisknutím `Enter` objekty umístíte.

## Výběr a posun objektu

Umístěný objekt vyberete kliknutím. Inspektor ukazuje jeho umístění a parametry, a pokud vznikl v řadě nebo
rozptýlením, také jejich nastavení. Zadejte hodnotu a stiskněte `Enter`; po změně rozteče řady nebo hustoty
rozptýlení se celá skupina umístí znovu. Textový parametr, například název na tabuli, má textové pole: napište
nový text a stiskněte `Enter`.

Vybraný objekt má **úchyty**:

| Úchyt | Barva | Posouvá |
|---|---|---|
| Staničení | červená | Podél koleje; odsazení a výška zůstanou |
| Odsazení | zelená | Napříč kolejí; staničení a výška zůstanou |
| Výška | modrá | Nahoru a dolů |
| Rovina | žlutá | Objekt mimo kolej po terénu |
| Natočení | fialová | Otočí objekt mimo kolej |

Objekty na koleji mají úchyty staničení, odsazení a výšky, objekty mimo kolej úchyty roviny, výšky a natočení.
Během tažení náhled ukazuje, kam se objekt přesune; po uvolnění tlačítka se tam umístí. Klávesou `Esc` tažení zrušíte.

## Když se kolej změní

Objekt na koleji si drží staničení, odsazení a výšku vůči ní. Když přetáhnete PI nebo kolej změníte jinak,
posunou se tyto objekty s kolejí v témže kroku a jedno **Zpět** vrátí kolej i objekty. Objekty mimo kolej,
například plot, zůstanou na místě.

Pokud staničení objektu už na jeho koleji neleží, objekt zůstane, kde byl, a Inspektor to uvede; přesuňte jej
na kolej. Pokud je jeho kolej smazána, objekt se nevykresluje, dokud jej nepřesunete na jinou kolej.

## Vrstvy

Panel **Vrstvy** má skupinu **Objekty** s jedním řádkem pro každý druh, který má objekty, například **Části
konstrukcí** nebo **Vegetace**. Ikona oka je skryje nebo zobrazí.

## Klávesnice

| Klávesa | Kde | Co dělá |
|---|---|---|
| `R`, `Shift+R` | **Umístit** | Otočí objekt o 15° nebo 5° |
| `H` | **Umístit** | Změní vztažnou výšku |
| `Enter` | **Řada**, **Rozptýlit** | Umístí řadu; uzavře plochu a potom objekty rozptýlí |
| `Backspace` | **Rozptýlit** | Odebere poslední vrchol |
| `Esc` | Všechny nástroje | Ukončí nástroj nebo zruší tažení úchytu |
| `Ctrl+Z`, `Ctrl+Y` | Editor sestav | Vrátí nebo zopakuje změnu sestavy |
| `Ctrl+S` | Editor sestav | Uloží sestavu do projektu |
| `Ctrl+Enter` | Editor sestav, karta **Text** | Použije zapsaný text |
| `Delete` | Editor sestav, **Díly** | Odebere vybraný díl |

---

Předchozí: [Kontroly](17-checks.md) · [Obsah](index.md) · Další: [Stavební objekty](19-structures.md)
