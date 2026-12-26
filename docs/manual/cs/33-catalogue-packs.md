# 33. Katalogové balíčky a pravidla rozmístění

[Obsah](index.md) · [English](../en/33-catalogue-packs.md)

Katalogovým balíčkem přidáte do projektu najednou celou sadu definic: příčné řezy, položky, sestavy, pravidla
rozmístění a balíčky pravidel. V této kapitole jeden balíček importujete a pak uvidíte, co balíčky umožňují:
nástupiště různých výšek v jednom projektu, bránu trakčního vedení nad dvěma kolejemi, stožáry trakčního vedení
mimo nástupiště, hlavní a seřaďovací návěstidla s vlastní vzdáleností před výhybkou, kilometrovníky a
hektometrovníky a dvoukolejný řez, který se řídí skutečnou druhou kolejí.

Příklady používají zkušební balíček z repozitáře, `backend/tests/fixtures/synthetic/packs/basic`. Jeho hodnoty
jsou zaokrouhlená čísla vymyšlená pro testy, nepocházejí z žádné normy ani katalogu.

S aplikací se dodávají i české balíčky se skutečnými hodnotami: viz [České balíčky a odkud pocházejí jejich
hodnoty](35-czech-pack.md).

## Co balíček obsahuje

Balíček je složka nebo její archiv ZIP s libovolnými ze šesti podsložek. Každá obsahuje definiční soubory
jednoho druhu:

| Složka | Druh | Schéma |
|---|---|---|
| `sections/` | příčné řezy (viz [Příčné řezy a zemní práce](22-sections-and-earthworks.md)) | `coypu/section/1` |
| `items/` | položky katalogu (viz [Knihovna a umísťování objektů](18-library-and-placement.md)) | `coypu/item/1` |
| `assemblies/` | sestavy | `coypu/assembly/1` |
| `layouts/` | pravidla rozmístění (viz [Systémy podle pravidla](20-systems.md)) | `coypu/layout/1` |
| `rules/` | balíčky pravidel (viz [Kontroly](17-checks.md)) | `coypu/rules/1` |
| `materials/` | materiály a jejich obrázky (viz [Materiály a textury](36-materials-and-textures.md)) | `coypu/material/1` |

Soubory mají příponu `.yaml` nebo `.yml`. Složky v archivu ZIP mohou být v kořeni nebo v jedné nadřazené složce.
Soubory mimo těchto šest složek, například `README.txt`, jsou uvedeny jako vynechané a nečtou se. Vlastní
soubory balíčku v jeho kořeni, `README.md` a každý `*.recipe.yaml`, se nečtou a neuvádějí.

## Import balíčku

![Dialog Importovat balíček nad kartou Model: název složky balíčku, počty podle druhu (1 řez, 6 položek, 3 sestavy, 7 pravidel rozmístění a 1 balíček pravidel), druh dopravy balíčku pravidel, žádné konflikty a zaškrtnuté Nastavit jeho balíčky pravidel jako aktivní](../img/33-pack-summary.png)

1. Stiskněte **Importovat balíček…** ve skupině **Soubor** karty **Domů** (při šířce okna 1280 pixelů je
   v nabídce **Další ▾** té skupiny), ve skupině **Knihovna** karty **Model**, nebo dole v panelu knihovny.
2. Stiskněte **Zvolit…** a vyberte složku balíčku nebo jeho ZIP. Pole **Balíček** ukáže název složky; celou
   cestu ukáže jeho nápověda. Můžete také kliknout do pole, napsat celou cestu a stisknout `Enter`.
3. Dialog balíček přečte a ukáže jeho souhrn:
   - kolik definic každého druhu obsahuje;
   - druhy dopravy, pro které jsou jeho balíčky pravidel;
   - kolik definic projekt už má beze změny;
   - vynechané soubory;
   - konflikty.
4. **Konflikt** je definice stejného druhu a názvu jako definice v projektu, ale s jiným textem. Každý konflikt
   má vlastní řádek s druhem a názvem a tři volby:
   - **Ponechat projektovou**: definice z balíčku se vynechá.
   - **Nahradit definicí z balíčku**: objekty a systémy projektu, které používaly starou definici, použijí novou
     a jejich GUID se nezmění.
   - **Přejmenovat definici z balíčku**: definice z balíčku se uloží pod volným názvem, například
     `pack_km_post_2`, a sestavy a pravidla balíčku, které ji používají, převezmou nový název.
5. Zaškrtněte **Nastavit jeho balíčky pravidel jako aktivní**, aby se každý balíček pravidel v něm stal aktivním
   pro svůj druh dopravy. Pravidla rozmístění pro tyto druhy dopravy pak znovu rozmístí své objekty.
6. Stiskněte **Importovat**.

Celý import je jeden krok: **Zpět** ho vrátí celý. Balíček se do projektu zkopíruje, takže projekt
se otevře i na jiném počítači bez balíčku.

Než se cokoli změní, zkontroluje se každý soubor. Když některý nejde načíst, neimportuje se nic a dialog uvede
soubor a důvod, například:

> Soubor balíčku layouts/pack_posts.yaml nelze načíst, proto se nic neimportovalo: offset: …

Odmítne se i balíček se dvěma různými definicemi téhož názvu nebo se dvěma balíčky pravidel pro jeden druh
dopravy, když je zaškrtnuto **Nastavit jeho balíčky pravidel jako aktivní**.

## Nástupiště různých výšek

Pravidlo nástupiště může mít vlastní výšku a odsazení hrany. Bez nich použije `platform.height_above_rail_m` a
`platform.edge_offset_m` z aktivního balíčku pravidel, takže všechna nástupiště pro jeden druh dopravy mají
stejnou výšku. S nimi může být v jednom projektu nízké i vysoké nástupiště:

```yaml
schema: coypu/layout/1
name: pack_platform_high
kind: platform
mode: heavy_rail
parameters:
  width: 4 m
  height_above_rail: 0.76 m
  edge_offset: 1.7 m
places:
  section: pack_platform_canopy      # sestava: deska a přístřešek
limits: []
```

Pravidlo `pack_platform_low` z balíčku je stejné s výškou 0,55 m, odsazením hrany 1,65 m a jen s deskou. Každé
umístěte nabídkou **Nástupiště ▾**, položkou **Nástupiště**, ve skupině **Systémy** (viz [Systémy
podle pravidla](20-systems.md)): dialog nabídne pravidla z balíčku vedle vestavěného. V roli `section` může být
i sestava. Dostane parametry `length` a `width` a také výšku a odsazení hrany, pokud je má definované.

## Brána trakčního vedení nad dvěma kolejemi

Pravidlo trakčního vedení, které umísťuje i `portal` a má zadané dva úseky kolejí, postaví v místě každé podpěry
bránu: dva stožáry a břevno se závěsy pro každou kolej. V dialogu **Trakční vedení** vyberte jeden úsek na každé
koleji. Podpěry se rozmístí podél první koleje podle pravidla rozpětí. Každá brána dostane:

- `track_offset`, odsazení druhé koleje od první;
- `left_y` a `right_y`, polohu svých stožárů: `mast_offset` za krajní kolejí na každé straně;
- `contact_height` a `system_height` z pravidla a klikatost každé koleje.

Definice brány převezme jen parametry, které má definované. Každá kolej dostane vlastní trolejový vodič.

Trakční vedení, i s branami, má ještě dva vstupy. V dialogu **Trakční vedení** je nastavíte v částech **Odsazení
stožárů podle úseků** a **Nestavět stožáry na nástupiště a stavební objekty** (viz [Systémy podle
pravidla](20-systems.md)), a příkazy `generator.create` a `generator.set` je přebírají jako vstupy (viz
[Nástroje backendu pro příkazový řádek](08-command-line-tools.md) a nástroje MCP):

- `offsets`: odsazení stožárů pro úsek staničení, `{design, s_from, s_to, offset}`. Pro stožáry mimo všechny
  úseky platí `mast_offset` z pravidla.
- `avoid: true`: stožár, který by stál blíže než `clearance` (1 m, není-li nastaveno) od nástupiště nebo
  stavebního objektu na své koleji, se posune zpět těsně před ně, když to rozpětí dovolí, jinak dopředu za ně.
  Odpověď uvede každý posun, odkud a kam.

## Hlavní a seřaďovací návěstidla

V pravidle návěstidel lze uvést jejich druh, `signal_type: main` (hlavní) nebo `signal_type: shunting`
(seřaďovací). Pak místo `signals.approach_distance_m` použije z aktivního balíčku mez pro tento druh,
`signals.main.approach_distance_m` nebo `signals.shunting.approach_distance_m`. Balíček pravidel ve zkušebním
balíčku má 200 m pro hlavní a 50 m pro seřaďovací návěstidla, takže obě pravidla umístí návěstidla před stejnou
výhybku v různých vzdálenostech.

## Kilometrovníky a hektometrovníky

![Kilometrovník u koleje: bílá tabule s černým horním okrajem na šedém sloupku a na tabuli staničení 1](../img/33-post-kilometre.png)

Pravidlo `posts` umístí kilometrovník každých 1000 m a hektometrovník na každých dalších 100 m úseku koleje, v
odsazení `offset` od koleje na straně pravidla. Parametry `kilometre_every` a `hectometre_every` mění rozestup a
pravidlo bez role `hectometre` umístí jen kilometrovníky. Tabule každého sloupku ukazuje na obou stranách jeho
staničení v kilometrech: `1` na 1000 m, `1.1` na 1100 m. Položka, která má parametr `station`, dostane staničení
v metrech. Staničení se přenáší i do exportů: export IFC ho zapíše jako vlastnost sloupku `COYPU_Design.Text`,
export glTF jako `text` v extras uzlu sloupku.

![Hektometrovník: žlutá tabule s červeným horním okrajem a na ní staničení 1.1](../img/33-post-hectometre.png)

Jakmile je v projektu balíček s pravidlem pro sloupky, umístěte je tlačítkem **Sloupky** ve skupině **Systémy**
(viz [Systémy podle pravidla](20-systems.md#sloupky)). Dialog vytvoří stejný systém jako příkaz
`generator.create` s názvem pravidla:

```json
{"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": "pack_posts",
 "inputs": {"tracks": [{"design": "<id návrhu>", "s_from": 0, "s_to": 1200}], "side": 1}}}
```

Chcete-li jen kilometrovníky, přidejte do vstupů `"roles": ["kilometre"]`; jinou položku pro danou roli určíte
zápisem `"places": {"kilometre": "<položka>"}`.

## Průjezdný průřez z výkresu

Průjezdné průřezy (`gauges`) balíčku pravidel jsou seznamy bodů, průřez ale často existuje jen jako výkres.
**Importovat průřez…** převede nakreslený obrys na pojmenovaný průřez balíčku pravidel uloženého v projektu (viz
[Příčné řezy a zemní práce](22-sections-and-earthworks.md#průjezdný-průřez-z-výkresu)).

## Barvy značek

Položky mohou používat čtyři materiály značek: `sign_white`, `sign_yellow`, `sign_red` a `sign_black`. Sloupky z
balíčku je používají: tabule kilometrovníku je bílá s černým okrajem, tabule hektometrovníku žlutá s červeným. V
prezentačním vzhledu (viz [Prezentace a výstupy](28-presentation-and-output.md)) jejich barvy zůstanou, jako u
každého materiálu, který v něm nemá vlastní podobu.

## Dvoukolejný řez

Příčný řez může uvést svou druhou kolej:

```yaml
other_track:
  target: other_track    # role, kterou sleduje některá součást
  side: right            # kde leží druhá kolej: left, right nebo either
  spacing: track_spacing # délkový parametr, který je osovou vzdáleností
```

- **Strana.** Je-li druhá kolej na opačné straně, řez se zrcadlí: levá a pravá strana každé součásti se prohodí.
  Jeden soubor tak slouží pro obě strany. S hodnotou `either` je řez psán pro levou stranu a stranu přiřazené koleje
  si bere sám.
- **Osová vzdálenost.** V každém staničení se do `track_spacing` dosadí skutečné odsazení přiřazené koleje.
  Každý parametr, který na ní závisí, například kolejové lože mezi kolejemi, se řídí skutečnou kolejí.
- **Kde chybí.** Kde druhá kolej uvnitř úseku začíná nebo končí, leží na zbytku řez jedné koleje.
- **Kontrola.** Osová vzdálenost uvedená v řezu, tedy hodnota parametru nebo přepsaná hodnota úseku, slouží ke
  kontrole: kde se skutečné odsazení liší o více než 5 mm, dá kontrola **Osová vzdálenost dvojkolejné trati**
  (`earthworks.double_track`) varování s úsekem staničení.

Návrh, který je jen přiřazen jako druhá kolej jiného návrhu, nemá vlastní úseky řezů. Kontroly zemních prací a
odvodnění ho neuvádějí zvlášť: jeho zemní práce patří k návrhu, který úseky má. Pokud koridor toho návrhu není
sestaven, kontroly návrh uvedou názvem jako nezkontrolovaný, například *Největší sklon svahu zářezu: koridor
návrhu Track 1 ještě není sestaven*.

---

Předchozí: [Tramvajová trať od prázdného projektu](32-a-tram-line.md) · [Obsah](index.md) · Další: [Cíle
řezu a výběr v koridoru](34-targets-and-picking.md)
