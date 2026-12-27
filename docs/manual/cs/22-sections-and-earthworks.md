# 22. Příčné řezy a zemní práce

[Obsah](index.md) · [English](../en/22-sections-and-earthworks.md)

**Vzorový příčný řez** popisuje příčný řez kolejí: kolejnice, kolejové lože, pláň, stezku a to, jak svahy
klesají nebo stoupají k terénu. Návrh dostává řezy po **úsecích**: každý úsek je rozsah staničení s jedním
řezem. Z úseků a z terénu sestaví Builder **koridor**: příčný řez na každém metru, plochy mezi nimi ve 3D
pohledu a kubatury výkopů a násypů.

Builder dodává syntetické ukázkové řezy pro železnici, tramvaj a trolejbus. Jejich rozměry jsou zaokrouhlené
ukázkové hodnoty, nepřevzaté z žádné normy ani předpisu; než se budete na kubatury spoléhat, nastavte je podle
svých pravidel.

Příkazy jsou ve skupině **Sections** na kartě **Construct** pásu karet:

| Příkaz | Co dělá |
|---|---|
| **Build corridor** | Sestaví koridor vybraného návrhu. Dalším stisknutím během výpočtu jej zastavíte |
| **Cross-section** | Zobrazí nebo skryje panel příčného řezu |

## Úseky řezů

Vyberte návrh (na panelu Layers nebo v pohledu) a podívejte se do **Inspektoru**: pod řádky návrhu je seznam
**Section regions** s každým úsekem, jeho staničením, řezem, kolejí, kterou sleduje každá jeho role, a délkou
přechodu **Transition**.

- **Add region** přidá úsek za poslední, až na konec návrhu; u návrhu bez úseků jeden přes celý návrh.
- **Split at cursor** rozdělí úsek na dva ve staničení sdíleného kurzoru. Kurzor tam nejprve umístěte: najeďte
  na profil, nebo posuňte příčný řez na dané staničení.
- **Merge with next** spojí úsek s následujícím; řez prvního úseku platí pro oba.
- **Delete** úsek odstraní.
- Seznam řezů volí řez úseku. Dvoukolejný řez má roli **Other track**: zvolte v ní jednu ze souběžných kolejí
  návrhu (viz [Souběžné koleje](16-parallel-tracks.md)) a kolejové lože a pláň druhé koleje ji budou sledovat,
  v její osové vzdálenosti, výšce a s jejím převýšením.
- **Transition** prolne řez předchozího úseku do tohoto na zadaném počtu metrů od začátku úseku, takže širší
  pláň nezačíná skokem.

Každá změna je jeden záznam historie: **Ctrl+Z** ji vrátí.

## Parametry řezu

Klepnutím na staničení úseku zobrazíte pod seznamem **parametry** jeho řezu: každý s výrazem tak, jak je zapsán
v souboru (číslo s jednotkou, nebo vzorec z jiných parametrů), a s hodnotou, kterou z něj Builder spočítal,
i s jednotkou.

Změňte výraz a stiskněte **Enter**: Builder přepíše jen tento řádek souboru řezu a všechny ostatní řádky
ponechá, i s komentáři. Když novou hodnotu nelze použít, například délku bez jednotky, nesouhlasící jednotku
nebo dva parametry závislé jeden na druhém, pole ukáže proč, s řádkem a sloupcem v souboru, a stará hodnota
zůstane.

**Edit as text…** otevře celý soubor řezu s čísly řádků: jeho součásti, spojnice, napojení na terén a pravidla
svahů. **Save** soubor nejprve zkontroluje. Když jej nelze přečíst, seznam pod editorem ukáže každou chybu jako
`řádek:sloupec` s důvodem; klepnutím na ni přesunete kurzor na dané místo. Dokud není uložení přijato, nic se
nezmění. Formulář i text upravují tentýž soubor a každé uložení je jeden záznam historie.

Ukázkové řezy jsou jen pro čtení. **Duplicate to edit** zkopíruje řez do projektu pod novým názvem a úseky
tohoto návrhu přesměruje na kopii, kterou pak můžete měnit.

### Vlastní hodnoty úseku

Úsek může změnit parametr svého řezu i bez kopie souboru. Pod staničením úseku otevře **Parameter overrides**
(přepsané parametry) pole pro každý parametr řezu. Každé pole začíná prázdné, s nápisem *inherit* (zdědit):
úsek použije vlastní výraz řezu. Napište výraz, jak by jej obsahoval soubor, například `1:2` pro `cut_slope`,
a stiskněte **Enter**: úsek jej použije, a jen tento úsek. Vymazáním pole se úsek vrátí k zděděné hodnotě.
Každá změna je jeden záznam historie, jako každá jiná úprava úseků.

### Pražce, upevnění a kolejnice

![Betonové, dvoublokové, dřevěné a ocelové pražce Y s upevněním kolejnic](../img/22-track-detail.png)

Řez také určuje, z čeho je kolej složena. Tři jeho parametry přijímají název místo čísla:

| Parametr | Názvy |
|---|---|
| `sleeper_type` | `concrete_mono` (jednodílný betonový), `concrete_twin` (dvoublokový s táhlem), `timber` (dřevěný), `steel_trough` (ocelový žlabový), `steel_y` (ocelový ve tvaru Y), `slab_block` (blok na desce), `none` (žádný) |
| `fastening_type` | `elastic_clip` (pružná spona), `tension_clamp` (svěrka ve tvaru W), `rigid_plate` (podkladnice se svěrkami), `none` (žádné) |
| `rail_profile` | `rail_heavy` (těžký), `rail_medium` (střední), `rail_light` (lehký), `rail_grooved` (žlábková kolejnice do ulice) |

Zadejte název v parametrech nebo jako vlastní hodnotu úseku, například `timber`, a 3D pohled kolej podle něj nakreslí.
Řídí se i rozměry: `sleeper_length`, `sleeper_width`, `sleeper_height`, `sleeper_spacing`, `rail_height`, `rail_head_width` a
`rail_foot_width`. Neznámý název Builder odmítne a vypíše ty, které přijímá.

Štěrkové lože je tak široké, jak říká řez: o `ballast_shoulder` za konce pražců, nebo `ballast_crown` od osy koleje.
V oblouku s převýšením se lože naklání s kolejí a jeho svahy sahají až na pláň, která se nenaklání: vnější svah
je delší než vnitřní. Pláň se s ním rozšiřuje. Stezka vedle koleje si i na vnější straně drží šířku, kterou má v
přímé, a hrana pláně, příkop i kabelový žlab se posouvají ven s patou lože, u jednokolejného řezu železnice o 0,8 m
při převýšení 150 mm; sklony svahů i příčný sklon zůstávají. Kubatury tomu odpovídají. Vnitřní strana, kde se pata
posouvá dovnitř, zůstává. Kolej v ulici se žlábkovými kolejnicemi a bez pražců lože nemá. Druhá kolej dvoukolejného řezu přebírá jeho pražce,
upevnění a kolejnice, pokud tam nemá vlastní řez. Lože obou kolejí dvoukolejného řezu se potkávají v polovině mezi
kolejemi, takže se žádný štěrk nepočítá dvakrát.

Upevnění je vidět asi do 60 m od kamery. Temeno kolejnice zůstává v úrovni koleje a rozchod se nemění, ať zvolíte
cokoli. Návrh bez řezu i importovaná kolej mají betonové pražce. Export IFC dává pražcům a kolejnicím typ i rozměry a
položka ceníku může podle typu vybírat (`track_type`).

## Svahy, lavičky a příkopy

Ukázkové řezy zadávají své svahy, příkop a lavičky jako parametry (`cut_slope`, `fill_slope`, `ditch_width`,
`ditch_depth`, `ditch_slope_in`, `ditch_slope_out`, `berm_every`, `berm_width`, `topsoil_depth`), takže je
mění formulář výše i přepsané parametry úseku; jejich příčné řezy jsou stejné jako dříve. Ve vlastním souboru
řezu (**Edit as text…**):

- Pravidlo `daylight` může mít blok `left:` a `right:`, každý s vlastním `cut` a `fill`. Strana bez bloku
  použije společné pravidlo. Zářez `1:1.5` vlevo a `1:2` vpravo je tak jeden soubor.
- `cut` může mít **lavičky**: `bench_every_m` (výška svahu mezi dvěma lavičkami), `bench_width` a nepovinný
  `bench_slope` (sklon lavičky, výchozí je vodorovná). Svah pak stoupá po stupních.
- `fill` může mít **patní příkop**, `toe_ditch:` s `width`, `depth`, `slope_in` a `slope_out`: vykopaný za
  patou násypu, jeho vnější líc stoupá až k terénu. Jeho výkop se započte do výkopu řezu.

V panelu příčného řezu se lavička i lavička násypu kreslí jako vodorovné stupně svahu a příkop jako vlastní
spojnice.

## Sestavení koridoru

Vyberte návrh a klepněte na **Build corridor**. Stavový řádek ukazuje, kolik příčných řezů je hotovo; dalším
stisknutím příkazu (během výpočtu se jmenuje **Stop building**) výpočet zastavíte. Zastavený výpočet nic
nezmění: dosavadní koridor zůstane, jak byl.

Po dokončení:

- 3D pohled ukáže plochy koridoru: upravený terén a svahy. Skupina **Corridor** na panelu Layers má pro každou
  plochu jednu vrstvu; zapnutím vrstvy **Formation** uvidíte pláň pod kolejovým ložem;
- uvnitř mostu nebo tunelu nejsou zemní práce, takže plochy na objektu končí (viz [Objekty](19-structures.md));
- pásy profilu dostanou řádek **Volumes** (viz níže).

### Zastaralý koridor

Po úpravě návrhu, jeho řezů, souběžné koleje, kterou sleduje, objektu na něm nebo terénu je koridor
**zastaralý**: už neodpovídá návrhu. Plochy zešednou a zprůhlední a skupina **Corridor** na panelu Layers
ukáže výstražnou značku. Klepnutím na **Build corridor** jej sestavíte znovu. Builder přepočítá jen příčné řezy,
které úprava změnila, a 3D pohled načte jen kusy ploch kolem nich, takže nové sestavení po malé úpravě je
rychlé.

Chcete-li koridor sestavovat znovu hned po každé úpravě, zaškrtněte **Auto rebuild** v panelu příčného řezu.
Ve výchozím stavu je vypnuto.

### Terén, který není dostupný

Projekt se může otevřít bez některého ze svých terénů: jeho služba není dosažitelná, nebo teď dává jiné výšky
než ty, se kterými projekt vznikl. Builder pak žádné kubatury nepočítá, protože zbylý terén není ten, na kterém
jste navrhovali. Koridor zůstane zastaralý, řádek **Volumes** uvede *No volumes* (žádné kubatury)
a který terén není dostupný, a panel **Quantities** řekne, které návrhy nejsou změřeny. Ani stavební objekty,
umístěné objekty a kabely neberou výšky ze zbylého terénu a řeknou to. Nové
sestavení to nezmění. Udělejte jedno z následujícího a pak koridor sestavte znovu:

- importujte terén znovu (kapitola 6); převezmou se výšky, které služba dává teď, takže se kubatury mohou změnit;
- skryjte terén v okně **Data sources**, chcete-li počítat na ostatním terénu projektu.

## Panel příčného řezu

**Cross-section** otevře panel pod Inspektorem (ve stylu Sandbox jako kartu vedle Inspektoru). Ukazuje
příčný řez vybraného návrhu ve staničení sdíleného kurzoru: veďte ukazatel po profilu nebo po koleji ve 3D či
půdorysném pohledu a panel jej sleduje.

- Terén je hnědý, každá plocha má svou barvu a body jsou tečky. Podržením ukazatele nad bodem uvidíte jeho kód.
- Rovina každé koleje je modrá čárkovaná čára přes hlavy jejích kolejnic: v oblouku s převýšením jsou skloněné
  obě roviny.
- Osová vzdálenost k druhé koleji je kóta nad řezem.
- Červené kosočtverce jsou body, kde se svahy napojují na terén.
- Zápatí udává plochy výkopu a násypu, úsek, sklon roviny koleje a uvnitř přechodu, jak daleko přechod
  pokročil. Uvnitř objektu uvádí, že tam nejsou zemní práce.

Kolečko myši posouvá staničení o krok koridoru (1 m); **Shift**+kolečko o 100 m. Měřítko zůstává stejné
z jednoho staničení na druhé, takže je můžete porovnávat; **Fit** řez do panelu znovu přizpůsobí.

Bez koridoru to panel oznámí a nabídne **Build corridor**.

## Řádek Volumes

Pásy pod profilem (viz [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)) končí řádkem
**Volumes**: na každých 100 m koridoru sloupec výkopu (oranžový, nad čarou) a sloupec násypu (modrý, pod ní),
kreslené v měřítku největšího sloupce v zobrazeném úseku, takže řádek vyplní všude, kam se díváte; řádek
uvádí, čemu odpovídá plný sloupec („Bars to … m³“). Čára je **křivka hmot**: výkop minus násyp od začátku
koridoru, v jednom měřítku pro celý koridor, popsaná svou hodnotou u pravého okraje zobrazeného úseku. Pod nimi
první řádek udává celkový výkop, násyp a jejich bilanci koridoru a druhý revizi, při které byl sestaven,
s označením „(stale)“, je-li koridor zastaralý. Text, který se do úzkého okna nevejde, se vynechá, nikdy se
neusekne.

Každý metr krychlový se počítá jednou: výkop sahá od terénu bez ornice po spodní líc podkladní vrstvy, násyp od
terénu po tutéž úroveň a vrstvy nad ní se měří samostatně.

Úsek bez zemních prací, například most, sloupce nemá.

## Průjezdný průřez z výkresu

Průjezdný průřez je obrys napříč kolejí, kreslený ve stejné soustavě jako řez: odsuny od osy koleje (vlevo
kladné) a výšky nad temenem kolejnice, v metrech. Kontrola průjezdného průřezu (viz
[Kontroly](17-checks.md#objekty-průjezdný-průřez-a-kolize)) porovnává objekty s obrysem, který jmenuje její
balíček pravidel. **Import gauge…** převede nakreslený obrys na takový průřez:

1. Aktivujte balíček pravidel pro režim návrhu (viz [Kontroly](17-checks.md)).
2. Na kartě **Review** otevřete ve skupině **Checks** seznam balíčků pravidel a zvolte **Import gauge…**.
   Položka tam je, jen když je aktivní balíček pravidel.
3. **Outline file** je výkres: DXF s obrysem jako uzavřenou křivkou LWPOLYLINE nebo POLYLINE, nebo CSV s
   dvojicemi `odsun,výška`, jeden bod na řádek. **Choose…** ho vybere.
4. **DXF layer** jmenuje hladinu obrysu. Nechte ji prázdnou, když výkres obsahuje jedinou uzavřenou křivku.
5. **Gauge name** je jméno průřezu v balíčku: malá písmena, číslice a podtržítka, na začátku písmeno, například
   `wide_box`.
6. Zaškrtněte **Make it the pack's default gauge**, aby jej kontrola používala místo `gauge.default` balíčku.
   Bez zaškrtnutí zůstane průřez v balíčku pod svým jménem, pro pásmo nebo pozdější úpravu balíčku.
7. Stiskněte **Import**. Balíček pravidel se změní jedním krokem, který **Undo** vrátí, a kontroly proběhnou
   znovu.

Vestavěný ukázkový balíček se nemění: Builder z něj udělá kopii projektu s názvem „… (project copy)“ s novým
průřezem a kopie nahradí ukázku jako aktivní balíček.

Import se odmítne, s důvodem v dialogu, když je křivka otevřená, obrys má méně než tři různé body, kříží sám
sebe, výkres není v metrech (zpráva uvede hodnotu `$INSUNITS` výkresu; výkres bez jednotek se čte v metrech),
výkres obsahuje několik uzavřených křivek a hladina není zadána, nebo balíček už průřez toho jména má.

---

Předchozí: [Výhybky a křížení](21-junctions.md) · [Obsah](index.md) · Další: [Měření](23-measure.md)
