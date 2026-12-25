# 33. Katalogové balíčky a pravidla rozmístění

[Obsah](index.md) · [English](../en/33-catalogue-packs.md)

Katalogový balíček přinese do projektu najednou celou sadu definic: příčné řezy, položky, sestavy, pravidla
rozmístění a balíčky pravidel. Tato kapitola jeden balíček importuje a pak ukazuje, co balíčky umožňují:
nástupiště různých výšek v jednom projektu, portál nad dvěma kolejemi, stožáry trakčního vedení mimo
nástupiště, hlavní a seřaďovací návěstidla s vlastní vzdáleností před výhybkou, kilometrovníky a hektometrovníky
a dvoukolejný řez, který sleduje skutečnou druhou kolej.

Příklady používají syntetický balíček z repozitáře, `backend/tests/fixtures/synthetic/packs/basic`. Jeho hodnoty
jsou zaokrouhlená čísla vymyšlená pro testy, nepocházejí z žádné normy ani katalogu.

K aplikaci jsou přiloženy i balíčky se skutečnými hodnotami, české balíčky: viz
[České balíčky a odkud pocházejí jejich hodnoty](35-czech-pack.md).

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

Soubory mají příponu `.yaml` nebo `.yml`. Archiv ZIP může mít složky v kořeni nebo pod jednou horní
složkou. Soubory mimo těchto šest složek, například `README.txt`, jsou uvedeny jako vynechané a nečtou se.
Vlastní soubory balíčku v jeho kořeni, `README.md` a každý `*.recipe.yaml`, se nečtou a neuvádějí.

## Import balíčku

![Dialog Import pack nad kartou Model: název složky balíčku, počty podle druhu (1 řez, 6 položek, 3 sestavy, 7 pravidel rozmístění a 1 balíček pravidel), režim balíčku pravidel, žádné konflikty a zaškrtnuté Make its rule packs active](../img/33-pack-summary.png)

Příručka zatím popisuje anglické rozhraní, proto uvádíme anglické popisky.

1. Stiskněte **Import pack…** ve skupině **File** karty **Home** (při šířce 1280 pixelů je v nabídce **More ▾**
   té skupiny), ve skupině **Library** karty **Model**, nebo dole v panelu knihovny.
2. Stiskněte **Choose…** a vyberte složku balíčku nebo jeho ZIP. Pole **Pack** ukáže název složky; celou cestu
   uvidíte, když nad pole najedete ukazatelem. Klepnutím do pole uvidíte nebo napíšete celou cestu a stisknete
   Enter.
3. Dialog balíček přečte a ukáže jeho souhrn:
   - kolik definic každého druhu obsahuje;
   - režimy, kterým slouží jeho balíčky pravidel;
   - kolik definic projekt už má beze změny;
   - vynechané soubory;
   - konflikty.
4. **Konflikt** je definice stejného druhu a jména jako definice v projektu, ale s jiným textem. Každý konflikt
   má vlastní řádek s druhem a jménem a tři volby:
   - **Keep the project's** (ponechat projektovou): definice z balíčku se vynechá.
   - **Replace with the pack's** (nahradit definicí z balíčku): objekty a generátory projektu, které používaly
     starou definici, použijí novou a ponechají si své GUID.
   - **Rename the pack's** (přejmenovat definici z balíčku): definice z balíčku přijde pod volným jménem,
     například `pack_km_post_2`, a sestavy a pravidla balíčku, které ji používají, převezmou nové jméno.
5. Zaškrtněte **Make its rule packs active**, aby se každý balíček pravidel z balíčku stal aktivním pro svůj
   režim. Pravidla rozmístění těchto režimů se spustí znovu.
6. Stiskněte **Import**.

Celý import je jeden příkaz: **Undo** (Ctrl+Z) ho vrátí celý. Balíček se do projektu zkopíruje, takže projekt
se otevře i na jiném počítači bez balíčku.

Než se cokoli změní, zkontroluje se každý soubor. Když se jeden soubor nenačte, neimportuje se nic a dialog
uvede ten soubor a důvod, například:

> The pack's file layouts/pack_posts.yaml does not load, so nothing was imported: offset: …

Stejně se odmítne balíček se dvěma různými definicemi jednoho jména nebo se dvěma balíčky pravidel pro jeden
režim, když je zaškrtnuto **Make its rule packs active**.

## Nástupiště různých výšek

Pravidlo nástupiště může nést vlastní výšku a odsun hrany. Bez nich čte z aktivního balíčku pravidel
`platform.height_above_rail_m` a `platform.edge_offset_m`, takže dříve měla všechna nástupiště jednoho režimu
stejnou výšku. S nimi stojí nízké a vysoké nástupiště v jednom projektu:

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

Pravidlo `pack_platform_low` z balíčku je stejné s výškou 0,55 m, odsunem hrany 1,65 m a samotnou deskou.
Každé umístěte nabídkou **Platform ▾**, položkou **Platform**, ve skupině **Systems** (viz [Systémy podle pravidla](20-systems.md)):
dialog nabídne pravidla z balíčku vedle vestavěného. Role `section` může umístit sestavu. Ta dostane `length`
a `width` a také výšku a odsun hrany, pokud je deklaruje.

## Portál nad dvěma kolejemi

Pravidlo trakčního vedení, které umísťuje i `portal` a běží na dvou úsecích kolejí, postaví u každé podpěry
portál: dva stožáry a příčník s věšáky ke každé koleji. V dialogu **Catenary** vyberte jeden úsek na každé
koleji. Podpěry postupují po první koleji podle pravidla rozpětí. Každý portál dostane:

- `track_offset`, odsun druhé koleje od první;
- `left_y` a `right_y`, kde stojí jeho stožáry, `mast_offset` za krajní kolejí na každé straně;
- `contact_height` a `system_height` z pravidla a cik-cak každé koleje.

Definice portálu převezme jen parametry, které deklaruje. Každá kolej dostane vlastní trolejový vodič.

Pro trakční vedení a portály platí ještě dva vstupy. Dialog **Catenary** je nastaví v částech **Mast offsets by
station range** a **Keep masts off platforms and structures** (viz [Systémy podle pravidla](20-systems.md)),
a příkazy `generator.create` a `generator.set` je berou jako vstupy (viz
[Nástroje příkazové řádky](08-command-line-tools.md) a nástroje MCP):

- `offsets`: odsun stožárů pro úsek staničení, `{design, s_from, s_to, offset}`. Stožáry mimo všechny úseky
  ponechají `mast_offset` z pravidla.
- `avoid: true`: stožár, který by stál blíže než `clearance` (1 m, není-li nastaveno) od nástupiště nebo objektu
  na své koleji, se posune zpět těsně před ně, když to rozpětí dovolí, jinak dopředu za ně. Odpověď uvede každý
  posun, odkud a kam.

## Hlavní a seřaďovací návěstidla

Pravidlo návěstidel může uvést svůj druh, `signal_type: main` nebo `signal_type: shunting`. Pak místo
`signals.approach_distance_m` čte z aktivního balíčku mez svého druhu, `signals.main.approach_distance_m` nebo
`signals.shunting.approach_distance_m`. Balíček pravidel ze syntetického balíčku má 200 m pro hlavní
a 50 m pro seřaďovací návěstidla, takže obě pravidla postaví návěstidla před stejnou výhybkou v různých
vzdálenostech.

## Kilometrovníky a hektometrovníky

![Kilometrovník u koleje: bílá tabule s černým horním okrajem na šedém sloupku a na tabuli staničení 1](../img/33-post-kilometre.png)

Pravidlo `posts` umístí kilometrovník každých 1000 m a hektometrovník na každých dalších 100 m úseku koleje,
v odsunu `offset` od koleje na straně pravidla. Parametry `kilometre_every` a `hectometre_every` mění rozestup
a pravidlo bez role `hectometre` umístí jen kilometrovníky. Tabule každého sloupku ukazuje na obou stranách
jeho staničení v kilometrech: `1` na 1000 m, `1.1` na 1100 m. Položka, která deklaruje `station`, dostane
staničení v metrech. Staničení jde se sloupkem i do exportů: export IFC ho zapíše jako vlastnost sloupku
`COYPU_Design.Text`, export glTF jako `text` v extras uzlu sloupku.

![Hektometrovník: žlutá tabule s červeným horním okrajem a na ní staničení 1.1](../img/33-post-hectometre.png)

Jakmile je v projektu balíček s pravidlem pro sloupky, umístěte je tlačítkem **Posts** ve skupině **Systems**
(viz [Systémy podle pravidla](20-systems.md#sloupky)). Dialog vytvoří stejný generátor jako příkaz
`generator.create` se jménem pravidla:

```json
{"kind": "rule", "ref": "", "spec": {"kind": "rule", "rule": "pack_posts",
 "inputs": {"tracks": [{"design": "<id návrhu>", "s_from": 0, "s_to": 1200}], "side": 1}}}
```

Jen kilometrovníky přidají do vstupů `"roles": ["kilometre"]`, jiná položka pro roli
`"places": {"kilometre": "<položka>"}`.

## Průjezdný průřez z výkresu

Průjezdné průřezy (`gauges`) balíčku pravidel jsou seznamy bodů, průřez ale často existuje jen jako výkres.
**Import gauge…** převede nakreslený obrys na pojmenovaný průřez balíčku pravidel, který projekt drží (viz
[Příčné řezy a zemní práce](22-sections-and-earthworks.md#průjezdný-průřez-z-výkresu)).

## Barvy značek

Položky mohou použít čtyři materiály značek: `sign_white`, `sign_yellow`, `sign_red` a `sign_black`. Sloupky
z balíčku je používají: tabule kilometrovníku je bílá s černým okrajem, tabule hektometrovníku žlutá
s červeným. Prezentační vzhled (viz [Prezentace a výstupy](28-presentation-and-output.md)) jejich barvy
zachová, jako u každého materiálu, pro který nemá rodinu.

## Dvoukolejný řez

Příčný řez může uvést svou druhou kolej:

```yaml
other_track:
  target: other_track    # role, kterou sleduje některá součást
  side: right            # kde leží druhá kolej: left nebo right
  spacing: track_spacing # délkový parametr, který je osovou vzdáleností
```

- **Strana.** Vpravo se řez zrcadlí: levá a pravá strana každé součásti se prohodí. Jeden soubor slouží pro obě
  strany.
- **Osová vzdálenost.** V každém staničení vezme řez `track_spacing` ze skutečného odsunu vázané koleje. Každý
  parametr, který na ní závisí, například lože mezi kolejemi, sleduje skutečnou kolej.
- **Kontrola.** Deklarovaná osová vzdálenost, hodnota parametru nebo přepsání v úseku, se stane kontrolou: kde
  se skutečný odsun liší o více než 5 mm, dá kontrola **Double-track spacing** (`earthworks.double_track`)
  varování s úsekem staničení.

Návrh, který je jen vázán jako druhá kolej jiného návrhu, nemá vlastní úseky řezů. Kontroly zemních prací
a odvodnění ho neuvádějí zvlášť: jeho zemní práce vytáhne návrh, který úseky vlastní. Pokud ten návrh nemá
sestavený koridor, kontroly ho uvedou jako nezkontrolovaný, jeho jménem, například "Maximum cut slope: no
corridor of Track 1 is built yet".

---

Předchozí: [Tramvajová trať od prázdného projektu](32-a-tram-line.md) · [Obsah](index.md) · Další: [Cíle
řezu a výběr v koridoru](34-targets-and-picking.md)
