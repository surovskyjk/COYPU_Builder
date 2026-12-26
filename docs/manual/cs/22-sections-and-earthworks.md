# 22. Příčné řezy a zemní práce

[Obsah](index.md) · [English](../en/22-sections-and-earthworks.md)

**Vzorový příčný řez** popisuje příčné uspořádání koleje: kolejnice, kolejové lože, pláň, stezku a svahy, které
klesají nebo stoupají k terénu. Řezy se návrhu přiřazují po **úsecích**: každý úsek je rozsah staničení s jedním
řezem. Z úseků a z terénu sestaví Builder **koridor**: příčný řez v každém metru, plochy mezi řezy ve 3D pohledu
a kubatury výkopů a násypů.

Builder obsahuje vymyšlené ukázkové řezy pro železnici, tramvaj a trolejbus. Jejich rozměry jsou zaokrouhlené a
nepocházejí z žádné normy ani předpisu; než se na kubatury spolehnete, nastavte je podle svých pravidel.

Příkazy jsou ve skupině **Řezy** na kartě **Návrh** (Construct) pásu karet:

| Příkaz | Co dělá |
|---|---|
| **Sestavit koridor** | Sestaví koridor vybraného návrhu. Dalším stisknutím během výpočtu ho zastavíte |
| **Příčný řez** (Cross-section) | Zobrazí nebo skryje panel příčného řezu |

## Úseky řezů

Vyberte návrh (v panelu **Vrstvy** (Layers) nebo v pohledu) a podívejte se do **Inspektoru** (Inspector): pod
řádky návrhu je seznam **Úseky řezů**. Každý úsek uvádí staničení, řez, koleje přiřazené rolím řezu a délku
**Přechod**.

- **Přidat úsek** přidá úsek za poslední, až na konec návrhu; návrh bez úseků dostane jeden přes celou délku.
- **Rozdělit u kurzoru** rozdělí úsek na dva ve staničení sdíleného kurzoru. Kurzor tam nejprve umístěte:
  najeďte ukazatelem na podélný profil, nebo posuňte příčný řez na dané staničení.
- **Spojit s dalším** spojí úsek s následujícím; řez prvního úseku platí pro oba.
- **Smazat** úsek odstraní.
- Seznam řezů určuje řez úseku. Dvoukolejný řez má roli **Druhá kolej**: zvolte v ní jednu ze souběžných kolejí
  návrhu (viz [Souběžné koleje](16-parallel-tracks.md)) a kolejové lože a pláň druhé koleje se budou řídit její
  stranou, osovou vzdáleností, výškou a převýšením. Kabelový žlab zůstává ve vnější stezce vlastní koleje návrhu.
  Kde druhá kolej uvnitř úseku začíná nebo končí, leží na zbytku řez jedné koleje. Builder napíše, odkud kam druhá
  kolej chybí, nebo že leží jinde, než řez udává, s oběma vzdálenostmi: pod úseky, po sestavení koridoru, v příčném
  řezu i u výměr. Kubatury se vždy řídí skutečnou vzdáleností. Řez uložený v projektu z dřívějška se řídí jen udanou
  vzdáleností a věta pak říká, že kubatury jsou chybné: vezměte řez znovu z balíčku.
- **Přechod** je délka od začátku úseku, na které předchozí řez plynule přejde do tohoto, takže širší pláň
  nezačíná skokem.

Každá změna je jeden záznam historie: `Ctrl+Z` ji vrátí.

## Parametry řezu

Úsek vyberete kliknutím na jeho staničení. **▸ Vlastní hodnoty řezu, pro každý úsek, který ho používá** pod seznamem
rozbalí **parametry** jeho řezu v pojmenovaných skupinách a s hledáním: každý s výrazem tak, jak je zapsán v souboru
(číslo s jednotkou, nebo vzorec z jiných parametrů). Pod vzorcem stojí hodnota, kterou z něj Builder vypočítal,
i s jednotkou. Změna zde platí v každém úseku, který řez používá.

Změňte výraz a stiskněte `Enter`: Builder přepíše jen tento řádek souboru řezu a všechny ostatní řádky ponechá,
i s komentáři. Když novou hodnotu nelze použít, například je to délka bez jednotky, má nesprávnou jednotku nebo
dva parametry závisejí jeden na druhém, pole uvede důvod s řádkem a sloupcem v souboru a původní hodnota
zůstane.

**Upravit jako text…** otevře celý soubor řezu s čísly řádků: jeho součásti, spojnice a pravidla svahů a
napojení na terén. **Uložit** soubor nejprve zkontroluje. Když ho nelze přečíst, seznam pod editorem ukáže
každou chybu jako `řádek:sloupec` s důvodem; kliknutím na ni přesunete kurzor na dané místo. Dokud není uložení
přijato, nic se nezmění. Formulář i text upravují tentýž soubor a každé uložení je jeden záznam historie.

Ukázkové řezy jsou jen pro čtení. **Zkopírovat k úpravě** zkopíruje řez do projektu pod novým názvem a úseky
tohoto návrhu přesměruje na kopii, kterou pak můžete měnit.

### Vlastní hodnoty úseku

Úsek může změnit parametr svého řezu i bez kopie souboru. **▸ Parametry** pod staničením úseku rozbalí parametry
řezu ve skupinách: *Kolej*, *Kolejové lože*, *Dvě koleje*, *Pláň*, *Svahy a příkopy* a *Ostatní*. Každý má běžný název
a pod ním jméno ze souboru; podržením ukazatele nad názvem uvidíte jeho zdroj. **Najít parametr** hledá v obou
jménech i ve skupinách, takže `koruna` ukáže všechny šířky koruny kolejového lože.
**▸ Vypočtené hodnoty** na konci skupiny jsou ty, které řez počítá z ostatních parametrů, například pata lože;
nastavujte místo nich ty ostatní.

Hodnotu dostane parametr jedním ze tří způsobů. Který to je, říká malá nabídka pod hodnotou, a tam ho také změníte:

| Způsob | Význam |
|---|---|
| **Z řezu** | Vlastní hodnota řezu, zobrazená šedě: kolik je u kurzoru, nebo na začátku úseku, když je kurzor jinde |
| **Stejná v celém úseku** | Jedna hodnota pro celý úsek. Zvolí se sama, když do pole napíšete hodnotu, například `1:2` pro `cut_slope`; vymazáním pole se vrátíte k hodnotě řezu |
| **Mění se podél trati** | Tabulka staničení a hodnot: mezi dvěma body se mění rovnoměrně, před prvním a za posledním je stálá |

Tabulka se otevře pod parametrem i s grafem. Oblouky jsou v něm podbarvené, přechodnice světleji, a černá čára je
sdílený kurzor s hodnotou v tom místě. Bod přesunete tažením podél trati nebo nahoru a dolů, dvojklikem přidáte další
a `Ctrl`+kolečko mění měřítko. Do řádků pod grafem se píše staničení a hodnota s jednotkou; **×** bod smaže a **Přidat
u kurzoru** přidá bod tam, kde stojí kurzor. Pražec, upevnění a tvar kolejnice se postupně měnit nemohou a osovou
vzdálenost určuje druhá kolej, proto tabulku nemají. Každá změna je jeden záznam historie. Hodnota, kterou nelze
použít, zůstane v poli červeně a pod ní stojí důvod.

![Inspektor s korunou kolejového lože o 5 cm širší od km 15,005 do km 15,035: graf se čtyřmi body, kurzor a pod ním tabulka](../img/22-parameter-along-the-track.png)

**Příklad: koruna o 5 cm širší na délce 30 m.**

1. Umístěte kurzor tam, kde má rozšíření začít, například do km 15,000.
2. Pod **▸ Parametry** napište do hledání `koruna`. V malé nabídce u parametru *Koruna za hlavou pražce* zvolte
   **Změnit odtud až tam…**
3. Do pole **Nová hodnota** napište `+5 cm`, do **Na délce** 5 m a do **Zpět po** 30 m. Graf i věta pod ním ukazují, co
   se zapíše: 0,4 m až po km 15,000, 0,45 m od km 15,005 do km 15,035 a zase 0,4 m od km 15,040.
4. Stiskněte **Změnit**.

`+5 cm` a `-5 cm` jsou rozdíly proti předchozí hodnotě a `+5 %` u délky je pět procent z ní. Zápornou hodnotu zapište
s rovnítkem, `= -5 cm`. Bez volby **Zpět po** platí nová hodnota tak dlouho, dokud do dalšího bodu tabulky nezbývá
právě uvedená délka, a na ní přejde na hodnotu toho bodu; věta pod grafem to říká.

### Jedno kolejové lože, nebo dvě

U dvoukolejného řezu začíná skupina *Dvě koleje* volbou lože: **Jedno lože**, **Dvě lože**, **Podle osové
vzdálenosti**, což je vlastní pravidlo řezu, které lože oddělí tam, kde jsou koleje dost daleko od sebe, nebo **Mění
se podél trati** podle tabulky. **Rozdělit zde** udělá od kurzoru z jednoho lože dvě, a to na délce uvedené vedle;
kde jsou lože dvě, jmenuje se tlačítko **Spojit zde**. Nový stav platí až po první další bod, který ho už má.

**Příklad: dvě lože od km 15,250.** Umístěte kurzor do km 15,200, otevřete *Dvě koleje*, ponechte 50 m a stiskněte
**Rozdělit zde**. Lože se rozdělí na 50 m před km 15,250 a odtud dál má každá kolej své. Mezi tím panel **Příčný
řez** říká, nakolik už jsou lože oddělená.

### Kolejové lože v obloucích

Bezstyková kolej tlačí v oblouku za tepla ven, proto je tam lože na vnější straně širší a v ostřejším oblouku
i vyšší. Zapíná to **Bezstyková kolej** ve skupině *Kolejové lože*. Řádek pod ní říká, jaký tvar má lože u kurzoru
a proč, a upozorní, když oblouk potřebuje pražcové kotvy.

**Příklad: lože v oblouku o poloměru 377 m.** Vestavěný dvoukolejný řez lože pod 500 m rozšíří o 5 cm a pod 450 m ho
na kraji i nadvýší o 10 cm.

1. Umístěte kurzor do oblouku a u **Bezstykové koleje** stiskněte **Ano**. Řádek říká *U kurzoru: rozšířené
   a nadvýšené lože, protože poloměr oblouku je 377 m, méně než 450 m*.
2. Posuňte kurzor k přímé. Kde se tvar na délce 5 m mění, říká řádek například *přechod na rozšířené lože, širší o 2,6
   z 5 cm*. S ocelovými pražci Y zůstává lože základní.
3. Platí u vás jiné meze? Změňte níže *Rozšíření lože v obloucích*, *Nadvýšení lože v obloucích*, *Základní tvar od
   poloměru* a *Rozšířené lože od poloměru*, pro úsek nebo podél trati.

![Příčný řez dvoukolejné trati v oblouku: lože na vnější straně rozšířené a nadvýšené, tvar je pojmenovaný pod kresbou](../img/22-ballast-bed-in-a-curve.png)

### Pražce, upevnění a kolejnice

![Betonové, dvoublokové, dřevěné a ocelové pražce Y s upevněním kolejnic](../img/22-track-detail.png)

Řez také určuje, z čeho je kolej složena. Tři jeho parametry přijímají název místo čísla:

| Parametr | Názvy |
|---|---|
| `sleeper_type` | `concrete_mono` (jednodílný betonový), `concrete_twin` (dvoublokový s táhlem), `timber` (dřevěný), `steel_trough` (ocelový žlabový), `steel_y` (ocelový ve tvaru Y), `slab_block` (blok na desce), `none` (žádný) |
| `fastening_type` | `elastic_clip` (pružná spona), `tension_clamp` (svěrka ve tvaru W), `rigid_plate` (podkladnice se svěrkami), `none` (žádné) |
| `rail_profile` | `rail_heavy` (těžký), `rail_medium` (střední), `rail_light` (lehký), `rail_grooved` (žlábková kolejnice do ulice) |

Zadejte název v parametrech nebo jako vlastní hodnotu úseku, například `timber`, a 3D pohled podle něj kolej
nakreslí. Totéž platí pro rozměry: `sleeper_length`, `sleeper_width`, `sleeper_height`, `sleeper_spacing`,
`rail_height`, `rail_head_width` a `rail_foot_width`. Neznámý název Builder odmítne a vypíše ty, které přijímá.

Šířku kolejového lože určuje řez: lože přesahuje konce pražců o `ballast_shoulder`, nebo sahá `ballast_crown` od
osy koleje. V oblouku s převýšením se lože naklání s kolejí a jeho svahy sahají až na pláň, která se nenaklání:
vnější svah je delší než vnitřní. Pláň se s ním rozšiřuje: stezka vedle koleje má i na vnější straně stejnou šířku
jako v přímé a hrana pláně, příkop i kabelový žlab se posouvají ven s patou lože, u jednokolejného řezu železnice o
0,8 m při převýšení 150 mm. Sklony svahů i příčný sklon se nemění a kubatury tomu odpovídají. Vnitřní strana, kde se
pata posouvá dovnitř, zůstává. Kolej v ulici se žlábkovými kolejnicemi a bez pražců kolejové lože nemá. Druhá
kolej dvoukolejného řezu přebírá jeho pražce, upevnění a kolejnice, pokud tam nemá vlastní řez. Lože obou kolejí
dvoukolejného řezu se potkávají v polovině mezi kolejemi, takže se žádný štěrk nepočítá dvakrát; kde jsou koleje tak
daleko, že se lože už nedotýkají, má každé vlastní svah.

Upevnění je vidět asi do 60 m od kamery. Temeno kolejnice zůstává v úrovni koleje a rozchod se nemění, ať
zvolíte cokoli. Návrh bez řezu i importovaná kolej mají betonové pražce. Export IFC zapisuje u pražců a kolejnic
typ i rozměry a položku ceníku lze podle typu omezit (`track_type`).

## Svahy, lavičky a příkopy

Ukázkové řezy zadávají své svahy, příkop a lavičky jako parametry (`cut_slope`, `fill_slope`, `ditch_width`,
`ditch_depth`, `ditch_slope_in`, `ditch_slope_out`, `berm_every`, `berm_width`, `topsoil_depth`), takže je
změníte ve formuláři popsaném výše i vlastními hodnotami úseku; jejich příčné řezy jsou stejné jako dříve.
Ve vlastním souboru řezu (**Upravit jako text…**):

- Pravidlo `daylight` může mít blok `left:` a `right:`, každý s vlastním `cut` a `fill`. Strana bez bloku
  použije společné pravidlo. Zářez se sklonem `1:1.5` vlevo a `1:2` vpravo se tak vejde do jednoho souboru.
- `cut` může mít **lavičky**: `bench_every_m` (výška svahu mezi dvěma lavičkami), `bench_width` a nepovinný
  `bench_slope` (sklon lavičky, výchozí je vodorovná). Svah pak stoupá po stupních.
- `fill` může mít **patní příkop**, `toe_ditch:` s `width`, `depth`, `slope_in` a `slope_out`: vykopaný za patou
  násypu, s vnějším svahem až k terénu. Jeho výkop se započte do výkopu řezu.

V panelu **Příčný řez** jsou lavičky zářezu i násypu nakresleny jako vodorovné stupně svahu a příkop jako
samostatné spojnice.

## Sestavení koridoru

Vyberte návrh a klikněte na **Sestavit koridor**. Stavový řádek ukazuje, kolik příčných řezů je hotovo; dalším
stisknutím příkazu (během výpočtu se jmenuje **Zastavit výpočet**) výpočet zastavíte. Zastavený výpočet nic
nezmění: dosavadní koridor zůstane beze změny.

Po dokončení:

- 3D pohled ukáže plochy koridoru: upravený terén a svahy. Skupina **Koridor** v panelu **Vrstvy** má pro každou
  plochu jednu vrstvu; zapnutím vrstvy **Pláň** uvidíte pláň pod kolejovým ložem;
- uvnitř mostu nebo tunelu nejsou zemní práce, takže plochy u objektu končí (viz [Stavební
  objekty](19-structures.md));
- mezi pásy pod podélným profilem přibude řádek **Kubatury** (viz níže).

### Zastaralý koridor

Po úpravě návrhu, jeho řezů, souběžné koleje přiřazené řezu, objektu na trase nebo terénu je koridor
**zastaralý**: už neodpovídá návrhu. Plochy zešednou a zprůhlední a skupina **Koridor** v panelu **Vrstvy**
ukáže výstražnou značku. Kliknutím na **Sestavit koridor** ho sestavíte znovu. Builder přepočítá jen příčné
řezy, které úprava změnila, a 3D pohled načte jen kusy ploch kolem nich, takže nové sestavení po malé úpravě je
rychlé.

Chcete-li koridor sestavovat znovu hned po každé úpravě, zaškrtněte **Sestavovat hned** v panelu **Příčný řez**.
Ve výchozím stavu je vypnuto.

### Terén, který není dostupný

Projekt se může otevřít bez některého ze svých terénů: jeho služba není dostupná, nebo nyní vrací jiné výšky než
ty, se kterými projekt vznikl. Builder pak žádné kubatury nepočítá, protože zbylý terén není ten, na kterém jste
navrhovali. Koridor zůstane zastaralý, řádek **Kubatury** uvede *Žádné kubatury* a který terén chybí, a panel
**Výměry** (Quantities) uvede, které návrhy nejsou změřeny. Ani stavební objekty, umístěné objekty a
kabely neberou výšky ze zbylého terénu a oznámí to. Nové sestavení to nezmění. Udělejte jedno z
následujícího a pak koridor sestavte znovu:

- importujte terén znovu (kapitola 6); převezmou se výšky, které služba vrací nyní, takže se kubatury mohou změnit;
- skryjte terén v okně **Zdroje dat**, chcete-li počítat na ostatním terénu projektu.

## Panel Příčný řez

**Příčný řez** otevře panel pod Inspektorem (ve stylu **Sandbox** jako kartu vedle Inspektoru). Ukazuje příčný
řez vybraného návrhu ve staničení sdíleného kurzoru: veďte ukazatel po podélném profilu nebo po koleji ve 3D či
půdorysném pohledu a panel ho sleduje.

- Terén je hnědý, každá plocha má svou barvu a body jsou tečky. Podržením ukazatele nad bodem uvidíte jeho kód,
  nad plochou, například nad kolejovým ložem, její název a velikost v m²; u lože společného dvěma kolejím jeho
  polovinu i celek.
- Rovina každé koleje je modrá čárkovaná čára přes temena jejích kolejnic: v oblouku s převýšením jsou skloněné
  obě roviny.
- Osová vzdálenost k druhé koleji je kóta nad řezem.
- Červené kosočtverce jsou body, kde se svahy napojují na terén.
- Zápatí udává plochy výkopu a násypu, úsek, sklon roviny koleje a v přechodu i to, jaká jeho část už proběhla.
  Kde se některá hodnota podél trati mění, řekne která a kolik je zde, a také nakolik jsou
  dvě kolejová lože oddělená a zda se tam dělí, nebo spojují; v oblouku jmenuje tvar lože.
  Uvnitř objektu uvádí, že tam nejsou zemní práce.

Kolečko myši posouvá staničení o krok koridoru (1 m); `Shift`+kolečko o 100 m. Měřítko zůstává stejné z jednoho
staničení na druhé, takže je můžete porovnávat. `Ctrl`+kolečko přiblíží nebo oddálí řez v místě ukazatele, tažení
prostředním tlačítkem myši obraz posune a tlačítko **Přizpůsobit** řez znovu přizpůsobí velikosti panelu.

Bez koridoru to panel oznámí a nabídne **Sestavit koridor**.

## Řádek Kubatury

Pásy pod podélným profilem (viz [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md))
končí řádkem **Kubatury**: na každých 100 m koridoru sloupec výkopu (oranžový, nad čarou) a sloupec násypu
(modrý, pod ní), kreslené v měřítku největšího sloupce v zobrazeném úseku, takže řádek vždy vyplní; řádek
uvádí, čemu odpovídá plný sloupec (*Sloupce do … m³*). Čára je **hmotnice**: výkop minus násyp od začátku
koridoru, v jednom měřítku pro celý koridor, popsaná svou hodnotou u pravého okraje zobrazeného úseku. Pod
nimi první řádek udává celkový výkop, násyp a jejich bilanci koridoru a druhý revizi, při které byl sestaven,
s označením *(zastaralá)*, je-li koridor zastaralý. Text, který se do úzkého okna nevejde, se vynechá celý.

Každý metr krychlový se počítá jednou: výkop sahá od terénu po skrývce ornice ke spodnímu líci podkladní vrstvy,
násyp od terénu po tutéž úroveň a vrstvy nad ní se měří samostatně.

Úsek bez zemních prací, například most, sloupce nemá.

## Průjezdný průřez z výkresu

Průjezdný průřez je obrys napříč kolejí, kreslený ve stejné soustavě jako řez: odsazení od osy koleje (vlevo
kladné) a výšky nad temenem kolejnice, v metrech. Kontrola průjezdného průřezu (viz
[Kontroly](17-checks.md#objekty-průjezdný-průřez-a-kolize)) porovnává objekty s obrysem, který určuje její
balíček pravidel. **Importovat průřez…** vytvoří takový průřez z nakresleného obrysu:

1. Aktivujte balíček pravidel pro druh dopravy návrhu (viz [Kontroly](17-checks.md)).
2. Na kartě **Kontrola** (Review) otevřete ve skupině **Kontroly** seznam balíčků pravidel a zvolte
   **Importovat průřez…**. Položka tam je, jen když je aktivní balíček pravidel.
3. **Soubor obrysu** je výkres: DXF s obrysem jako uzavřenou křivkou LWPOLYLINE nebo POLYLINE, nebo CSV s
   dvojicemi `odsazení,výška`, jeden bod na řádek. **Zvolit…** ho vybere.
4. **Hladina DXF** je název hladiny s obrysem. Nechte ji prázdnou, když výkres obsahuje jedinou uzavřenou křivku.
5. **Název průřezu** je jeho název v balíčku: malá písmena, číslice a podtržítka, na začátku písmeno, například
   `wide_box`.
6. Zaškrtněte **Nastavit jako výchozí průřez balíčku**, aby jej kontrola používala místo `gauge.default` balíčku.
   Bez zaškrtnutí zůstane průřez v balíčku pod svým názvem, k použití v pásmu nebo při pozdější úpravě balíčku.
7. Stiskněte **Importovat**. Balíček pravidel se změní jedním krokem, který **Zpět** vrátí, a kontroly proběhnou
   znovu.

Vestavěný ukázkový balíček se nemění: Builder z něj v projektu vytvoří kopii s názvem *… (project copy)*, přidá
do ní nový průřez a kopie nahradí ukázku jako aktivní balíček.

Import se odmítne a dialog uvede důvod, když je křivka otevřená, obrys má méně než tři různé body nebo se sám
protíná, výkres není v metrech (zpráva uvede hodnotu `$INSUNITS` výkresu; výkres bez jednotek se čte v metrech),
výkres obsahuje několik uzavřených křivek a hladina není zadána, nebo balíček už průřez toho názvu má.

---

Předchozí: [Výhybky a křížení](21-junctions.md) · [Obsah](index.md) · Další: [Měření](23-measure.md)
