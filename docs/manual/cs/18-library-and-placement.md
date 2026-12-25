# 18. Knihovna a umísťování objektů

[Obsah](index.md) · [English](../en/18-library-and-placement.md)

**Knihovna** obsahuje objekty, které můžete vložit do projektu: vybavení jako stožáry a návěstní sloupky,
mobiliář jako lavičky a sloupky, části konstrukcí a vegetaci. Objekty umísťujete po jednom, v řadě podél
koleje nebo rozptýleně v ploše. Objekt umístěný na koleji si pamatuje staničení a odsun, a proto se při
úpravě koleje posune s ní.

Vše najdete na kartě pásu karet **Model** (příručka zatím popisuje anglické rozhraní, proto uvádíme anglické popisky):

| Skupina | Tlačítko | Co dělá |
|---|---|---|
| Library | **Library** | Zobrazí nebo skryje panel knihovny |
| | **Place** | Umístí vybranou položku, jeden objekt po druhém |
| | **Array** | Umístí vybranou položku podél koleje v daných roztečích |
| | **Scatter** | Rozptýlí vybranou položku v ploše |
| | **Import…** | Přenese do knihovny vlastní 3D model (viz [Import modelu](#import-modelu)) |
| | **Import pack…** | Načte balíček prvků, pravidel a řezů (viz [Katalogové balíčky a pravidla rozmístění](33-catalogue-packs.md)) |
| | **Label** | Přidá jméno do 3D pohledu (viz [kapitola 4](04-viewport-and-navigation.md#jména-ve-3d-pohledu)) |
| Snap | **Track** | Přichytí ukazatel k nejbližší koleji do 20 m |
| | **Height** | Výška, do které se objekt umístí; aktuální volbu uvádí popisek tlačítka |
| | **Attach** | Přichytí k bodu připojení umístěného objektu do 0,5 m, například ke konzole stožáru |

## Panel knihovny

V rozvržení Engineering je panel pod panelem Layers, v rozvržení Sandbox se otevře pod tlačítkem
**Library**. Uvádí každou položku s malým obrázkem, titulkem a licencí. Titulky jsou v jazyce rozhraní, česky
nebo anglicky. Dlouhý titulek zabere dva řádky a končí výpustkou. Když na položku ukážete, přečtete si ho celý,
i s vlastním názvem položky, například `platform_lamp_double`, a s balíčkem, ze kterého pochází. Název používají
pravidla a sestavy, titulek slouží jen ke čtení. Vaše vlastní položka může mít `title` s oběma texty; bez něj
knihovna ukáže její název s mezerami.

- Pole **Search the library** ponechá položky, jejichž titulek, název, druh, popis, licence, skupina nebo hledaná
  slova obsahují všechna zadaná slova. Titulky čte v obou jazycích, s háčky i bez nich: *návěstidlo* nebo
  *navestidlo*.
- Dva seznamy filtrují podle **druhu** (vybavení, mobiliář, části konstrukcí, vegetace) a podle **druhu
  dopravy** (železnice, tramvaj, trolejbus, obslužná komunikace).
- Třetí seznam vedle **Favourites** filtruje podle **skupiny**: kolej (Track), nástupiště (Platform), návěstidla
  (Signals), návěsti (Signs), ulice (Street), vegetace (Vegetation).
- **Hvězdička** označí položku jako oblíbenou. Oblíbené jsou na začátku seznamu a volba **Favourites**
  skryje ostatní. Oblíbené se ukládají do nastavení, takže při dalším spuštění aplikace zůstanou.
- Kliknutím položku vyberete pro nástroje, dvojklikem ji vyberete a rovnou spustíte **Place**.
- **New assembly…** a **Edit assembly…** otevřou editor sestav (viz
  [Sestavení sestavy](#sestavení-sestavy)).

Obrázky se vykreslí při prvním zobrazení položky a uloží se, takže se seznam příště otevře rychle.

## Návěsti a návěstidla

![Knihovna s návěstidly, na každém obrázku je vidět návěstní štít](../img/18-signals.png)

**Signs** obsahuje rychlostníky, tabule s kilometry, sklonovníky, tabule k pískání, zastavení a názvy stanic,
**Signals** hlavní, předvěstní a seřaďovací návěstidla. Nepatří žádné konkrétní zemi; českou sadu přináší český
balíček (viz [Český balíček pro železnici](35-czech-pack.md)). Obrázky ukazují jejich čelní stranu.

- **Texty na tabuli** jsou parametry v Inspectoru: vyberte tabuli, napište nový text, například `80` nebo název
  stanice, a stiskněte Enter. Příliš dlouhý název se na tabuli zúží; když tabuli rozšíříte, písmena si šířku
  zachovají. Tabule s názvem stanice stojí podél nástupiště, při umístění ji proto otočte o 90°.
- **Co návěstidlo ukazuje**, určuje parametr **Aspect**: vyberte ho ze seznamu, například *stop* (stůj),
  *clear* (volno) nebo *caution* (výstraha).
- **Při přehrávání jízdy** ukazuje hlavní návěstidlo, které vlak minul, stůj a návěstidlo před ním volno. Platí to
  pro návěstidla na koleji vlaku, která jsou obrácená proti němu. Je to jen obraz: vybrané návěstidlo ukazuje svou
  vlastní návěst a na začátku jízdy ji ukazují všechna. Vypnete to řádkem **Signals follow the train** pod Objects v panelu Layers.

### Vestavěné vybavení

| Skupina | Položky |
|---|---|
| Kolej | pevné a brzdicí zarážedlo, zarážka kol, námezník, přestavník, ruční stavěcí páka, kolejnicový mazník, skříň ohřevu výhybek a zabezpečovacího zařízení, úsekový dělič, napínací závaží |
| Nástupiště | dva přístřešky, zastřešení, lavičky s opěradlem a bez něj, koš, svítidla s jedním a dvěma rameny, hodiny, informační tabule, automat na jízdenky, vitrína s jízdním řádem, vodicí linie, zábradlí, schody, rampa |
| Ulice | pouliční svítidla, sloupek, plot a branka, protihluková stěna a únikové dveře v ní, svodidlo, ochranná zábrana mostu nad trolejovým vedením, nádoba na posyp |
| Vegetace | smrk, lípa, bříza a jednoduchý strom |

Rozměry jsou zaokrouhlené ukázky, nikoli normy. Každá položka má několik parametrů, například délku nebo výšku,
s nejmenší a největší hodnotou; hodnota mimo ně se odmítne a hlášení uvede obě meze. Přístřešek, lavička nebo
skříň má přední stranu vpravo od své délky, takže vlevo od koleje bez natočení stojí čelem ke koleji. Celé nástupiště
vybavíte najednou podle části [Vybavení nástupiště](20-systems.md#vybavení-nástupiště).

## Import modelu

**Import…** přenese do knihovny vlastní 3D model jako novou položku: soubor glTF (`.gltf` nebo
`.glb`), soubor OBJ s barvami ze souboru MTL nebo prvky souboru IFC.
Model má barvy svého souboru.

1. Klikněte na **Import…** a tlačítkem **Choose…** vyberte soubor, nebo zadejte jeho úplnou cestu.
2. **Up axis** a **Unit** určují, jak se soubor vykreslí. Ponechte volbu *The format's own*, pokud model
   nevychází položený na boku nebo ve špatném měřítku: soubory glTF a OBJ se čtou s osou y nahoru
   v metrech, soubory IFC s osou z nahoru v metrech.
3. **Name** je název položky v knihovně, malými písmeny, číslicemi a podtržítky; když ho nevyplníte, použije
   se název souboru. **Kind** zařadí položku do druhu. **Placed** určuje, zda objekt zůstane tam, kam ho
   umístíte (*Anywhere*), nebo si na koleji pamatuje staničení a odsun (*Along a track*). **Height** je
   výška, do které se umístí.
4. Vyplňte **Licence**, například `CC-BY-4.0`, a **Attribution**, tedy autora modelu. Obojí je povinné:
   přenáší se s každým objektem z modelu do uloženého projektu a knihovna u položky licenci zobrazuje.
5. Klikněte na **Import**. Ukazatel průběhu zobrazí čtení souboru a pak jeho ukládání do projektu.
   **Cancel** import zastaví a nic se neuloží.

Po dokončení se dialog zavře, otevře se knihovna a nová položka je v ní vybraná i s obrázkem, připravená
pro **Place**, **Array** nebo **Scatter**. Import i nová položka jsou kroky historie, takže je **Undo**
vrátí.

Když backend import odmítne, dialog uvede důvod a zůstane otevřený, abyste mohli údaje opravit. Prázdná
licence nebo autor se vyznačí u svého pole. Poškozený soubor, model, který potřebuje kompresní rozšíření
glTF jako Draco, nebo model s daty mimo vlastní složku mají každý vlastní hlášení. Odmítnutý model se
neuloží.

Model může mít až 5 000 000 trojúhelníků, 512 MiB dat a 64 úrovní vnořených částí. Textury se
nevykreslují: každý materiál si ponechá svou barvu.

## Sestavení sestavy

**Sestava** je skupina položek knihovny, které se umísťují společně, například stožár na základu s konzolou
a jejími izolátory. Sestavu vytvoříte v **editoru sestav**: tlačítko **New assembly…** pod seznamem
knihovny ho otevře s prázdnou sestavou a **Edit assembly…** (nebo pravé tlačítko myši na řádku sestavy)
otevře vybranou sestavu.

Editor má tři sloupce:

- **Parts** vypisuje části, každou pod částí, ke které je připojená. Pod nimi jsou položky a sestavy
  knihovny; **Search the library** ponechá ty, jejichž název obsahuje všechna zadaná slova.
- **Preview** ukazuje sestavu ve vlastním 3D pohledu. Tažením levým tlačítkem myši pohled otáčíte,
  pravým nebo prostředním ho posouváte a kolečkem přibližujete. Každý **připojovací bod** je vykreslen
  jako tři krátké čáry: červená x, zelená y a modrá z. Kliknutím část vyberete; zvýrazní se oranžově.
  **Text** ukazuje text sestavy (viz níže).
- Pravý sloupec ukazuje vybranou část, nebo samotnou sestavu, když není vybraná žádná část.

Část přidáte tažením položky nebo sestavy ze seznamu do náhledu. První část žádný bod nepotřebuje: stane
se kořenem sestavy. Každá další část se připojí k připojovacímu bodu části, která už v sestavě je. Během
tažení jsou body označené a ten nejbližší ukazateli se zvýrazní, když je ukazatel do 0,5 m od něj; řádek nad
pohledem pojmenuje dvojici bodů, například *Attach by base to mast.bracket*. Tam část pusťte. Část se
připojí vlastním bodem *base*, a když ho nemá, bodem *root*. Puštěná mimo všechny body se část nepřidá.

U vybrané části pravý sloupec ukazuje:

- **Name**: zadejte nový název malými písmeny, číslicemi a podtržítky a stiskněte Enter. Nová část nese
  název své položky, dokud ji nepřejmenujete.
- **Attached**: bod, ke kterému je připojená, a její vlastní bod.
- **Rotation**: otáčí část kolem osy z (modré) jejího připojovacího bodu. Dvě tlačítka se šipkami ji otočí
  o 15°, s podrženou klávesou Shift o 5°; úhel můžete také zapsat a stisknout Enter.
- **Parameters passed down**: parametry položky dané části. Prázdný parametr si ponechá výchozí hodnotu
  položky, zobrazenou šedě. Zadejte hodnotu s jednotkou, například `8 m`, nebo výraz z parametrů sestavy,
  například `mast_height` nebo `mast_height + 0.5 m`, a stiskněte Enter. Nabídka se šipkou vedle parametru
  doplní jeden z parametrů sestavy. Text, například název na tabuli, se píše v rovných uvozovkách: `"Praha"`.
- **Remove part** část odebere. Část, ke které jsou připojené jiné části, nelze odebrat, dokud se
  neodeberou ony.

Když není vybraná žádná část, pravý sloupec ukazuje vlastní **Parameters** sestavy: změňte hodnotu
a stiskněte Enter, nebo zadejte název a hodnotu a klikněte na **Add**. Prázdná hodnota parametr odebere.

Karta **Text** ukazuje sestavu tak, jak se uloží. Každá změna v částech, v náhledu nebo v pravém sloupci se
v ní hned projeví a řádky, kterých se změna netýká, zůstanou přesně jak byly, včetně komentářů. Do textu
můžete i psát: mění se v něm název, popis, licence a autor. **Apply** (nebo Ctrl+Enter) text zkontroluje
a udělá z něj text sestavy; **Revert** zobrazí text sestavy znovu.

Když je změna odmítnutá, například neplatný výraz, neexistující bod nebo část nad limit 256 částí, editor
pod pohledem uvede důvod a sestavu ponechá beze změny; pole ukáže původní hodnotu a karta Text vyznačí řádek
dané části. Text odmítnutý po **Apply** se vyznačí na chybném řádku a sloupci.

**Undo** a **Redo** (Ctrl+Z a Ctrl+Y) procházejí změny provedené v editoru. **Save to project** (Ctrl+S)
přidá sestavu do knihovny projektu, zapsanou v jejím standardním tvaru; je to jeden krok historie
projektu, takže ji **Undo** projektu vrátí. Knihovna ji pak ukáže vybranou a připravenou pro **Place**,
**Array** nebo **Scatter**. **Save as file…** zapíše stejný text do souboru `.yaml`. Zavření editoru
s neuloženými změnami se nejprve zeptá.

Uložením vestavěné **catenary_mast_assembly** beze změny vznikne stejná sestava, takže ji knihovna má jen
jednou; uložená se změnou se stane novou sestavou projektu.

## Umístění jednoho objektu

1. Vyberte položku v knihovně a klikněte na **Place**.
2. Pohybujte ukazatelem nad pohledem. Průsvitná kopie objektu, **náhled**, ukazuje, kde by stál. Karta u
   ukazatele uvádí, k čemu se přichytil, staničení (km), odsun a výšku na koleji, nebo E, N a H mimo kolej, a
   natočení.
3. Klávesou **R** objekt otočíte o 15°, klávesami **Shift+R** o 5°. Klávesou **H** změníte výškovou
   referenci.
4. Kliknutím objekt umístíte. **Ctrl+klik** jej umístí a nástroj zůstane aktivní pro další objekt. **Esc**
   nástroj ukončí.

Náhled zoranžoví, když zvolená výšková reference v daném místě není k dispozici, například terén tam, kde
není načten.

**Výšková reference.** Klávesa **H** postupně volí: výchozí výšku položky, temeno kolejnice, pláň tělesa
železničního spodku, terén a výšku ukazatele. Aktuální volbu uvádí popisek tlačítka Height.

## Řada podél koleje

1. Vyberte položku, například trakční stožár, a klikněte na **Array**.
2. Klikněte na začátek na koleji a potom na konec.
3. Přesuňte ukazatel na stranu, kam objekty patří: strana a odsun se řídí ukazatelem. Náhled ukazuje všechny
   objekty řady.
4. Do karty zadejte **rozteč**: číslo v metrech, například `60`, nebo tabulku podle nejmenšího poloměru
   oblouku, například `0: 45; 2000: 60` (45 m tam, kde je poloměr menší než 2000 m, jinde 60 m). Klávesou
   Enter v poli ji použijete.
5. Klávesou **Enter** řadu umístíte. **Esc** nástroj ukončí.

Karta uvádí staničení, stranu a odsun a počet objektů v řadě.

## Rozptýlení v ploše

1. Vyberte položku, například strom, a klikněte na **Scatter**.
2. Klikněte na vrcholy plochy. Klávesa **Backspace** odebere poslední vrchol.
3. Klávesou **Enter** plochu uzavřete (potřebuje alespoň tři vrcholy).
4. V kartě nastavte **hustotu** (objektů na hektar), **nejmenší vzdálenost** mezi nimi a **semínko**.
   Stejné semínko dá vždy stejné rozmístění.
5. Dalším stiskem **Enter** objekty umístíte.

## Výběr a posun objektu

Kliknutím na umístěný objekt jej vyberete. Inspector ukazuje jeho umístění, parametry, a pokud jej vytvořila
řada nebo rozptýlení, také jejich nastavení. Zadejte hodnotu a stiskněte Enter; změna rozteče řady nebo
hustoty rozptýlení umístí celou skupinu znovu. Parametr, který je textem, například název na tabuli, má
textové pole: napište nový text a stiskněte Enter, a písmena se změní.

Vybraný objekt má **úchyty**:

| Úchyt | Barva | Posouvá |
|---|---|---|
| Staničení | červená | Podél koleje; odsun a výška zůstanou |
| Odsun | zelená | Napříč kolejí; staničení a výška zůstanou |
| Výška | modrá | Nahoru a dolů |
| Rovina | žlutá | Objekt mimo kolej po terénu |
| Natočení | fialová | Otočí objekt mimo kolej |

Objekty na koleji mají úchyty staničení, odsunu a výšky, objekty mimo kolej úchyty roviny, výšky a natočení.
Během tažení náhled ukazuje, kam se objekt přesune; po uvolnění tlačítka se tam umístí. **Esc** během tažení
jej vrátí zpět.

## Když se kolej změní

Objekt na koleji si drží staničení, odsun a výšku vůči ní. Když přetáhnete PI nebo kolej změníte jinak,
posunou se tyto objekty s kolejí v témže kroku a jedno **Zpět** vrátí kolej i objekty. Objekty mimo kolej,
například plot, zůstanou na místě.

Pokud staničení objektu už na jeho koleji neleží, objekt zůstane, kde byl, a Inspector to uvede; přesuňte jej
na kolej. Pokud je jeho kolej smazána, objekt se nevykresluje, dokud jej nepřesunete na jinou kolej.

## Vrstvy

Panel Layers má skupinu **Objects** s jedním řádkem pro každý druh, který má objekty, například **Structure
parts** nebo **Vegetation**. Ikona oka je skryje nebo zobrazí.

## Klávesnice

| Klávesa | Kde | Co dělá |
|---|---|---|
| R, Shift+R | Place | Otočí objekt o 15° nebo 5° |
| H | Place | Změní výškovou referenci |
| Enter | Array, Scatter | Umístí řadu; uzavře plochu a potom umístí rozptýlení |
| Backspace | Scatter | Odebere poslední vrchol |
| Esc | Všechny nástroje | Ukončí nástroj nebo zruší tažení úchytu |
| Ctrl+Z, Ctrl+Y | Editor sestav | Vrátí nebo zopakuje změnu sestavy |
| Ctrl+S | Editor sestav | Uloží sestavu do projektu |
| Ctrl+Enter | Editor sestav, Text | Použije zapsaný text |
| Delete | Editor sestav, Parts | Odebere vybranou část |

---

Předchozí: [Kontroly](17-checks.md) · [Obsah](index.md) · Další: [Objekty](19-structures.md)
