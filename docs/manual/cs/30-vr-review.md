# 30. Prohlídka ve virtuální realitě

[Obsah](index.md) · [English](../en/30-vr-review.md)

COYPU Builder umí zobrazit svůj 3D pohled v brýlích pro virtuální realitu (VR), takže můžete stát u koleje ve
skutečném měřítku. Toto sestavení nabízí pohled do 3D scény v brýlích, ovladače, nastavení pohodlí, záznam doby
vykreslování snímků, panel na zápěstí, ukazovátko, jízdu v kabině, chůzi podél trati, model scény na stole,
měření a poznámky. Poznámka je jediné, co VR do projektu přidá: stane se z ní připomínka, stejně jako po příkazu
**Přidat připomínku** na ploše počítače. Jinak prohlídka ve VR v projektu nic nemění a 2D panely zůstávají na
ploše počítače.

## Co potřebujete

- Brýle pro VR k počítači s **běhovým prostředím OpenXR**, tedy softwarem, který k brýlím patří nebo je součástí
  jejich aplikace pro počítač. Builder pracuje s každým běhovým prostředím, které dodržuje standard OpenXR, ať
  jsou brýle připojené kabelem, nebo přes Wi-Fi. V nastavení tohoto prostředí je zvolte jako aktivní běhové
  prostředí OpenXR v systému.
- Grafickou kartu, která zvládne vykreslit pohled dvakrát, pro každé oko zvlášť, asi 2 000 × 2 000 pixelů,
  s obnovovací frekvencí brýlí.

## Spuštění v režimu VR

VR je způsob spuštění aplikace, ne nastavení: OpenXR se spouští spolu s aplikací, nebo vůbec.

1. Spusťte běhové prostředí OpenXR svých brýlí a položte brýle tam, kde vás vidí.
2. Spusťte Builder v režimu VR. Ve složce s repozitářem (`<checkout>`) spusťte `tools\run_dev.ps1 -VR`. Skript
   spustí backend i klienta jako obvykle a do příkazového řádku klienta přidá parametr Godotu `--xr-mode on`.
   Spouštíte-li klienta sami, uveďte `--xr-mode on` před oddělovač `--`, za kterým začínají vlastní parametry
   Builderu.
3. Otevřete projekt jako obvykle, na ploše počítače.
4. Nasaďte si brýle a stiskněte **Vstoupit do VR** na konci skupiny **Zobrazení** na kartě **Domů**.

Dokud VR nelze spustit, je tlačítko **Vstoupit do VR** šedé a jeho nápověda uvádí důvod:

| Nápověda začíná | Co udělat |
|---|---|
| *VR potřebuje, aby aplikace běžela v režimu VR* | Zavřete Builder a spusťte jej znovu s `-VR` (nebo s `--xr-mode on`). |
| *Neběží žádné prostředí OpenXR* | Spusťte běhové prostředí OpenXR brýlí, zvolte je jako aktivní a spusťte Builder znovu v režimu VR. |
| *Náhlavní souprava není připravena* | Nasaďte si brýle a probuďte je. Tlačítko se zapne, jakmile jsou brýle připravené. |

Bez režimu VR Builder brýle vůbec nehledá a žádné běhové prostředí OpenXR nespouští.

## Ve VR

Po vstupu do VR stojíte tam, kde byla kamera na ploše, a díváte se stejným směrem: oči máte v místě kamery
a podlaha je 1,6 m pod ní. 3D pohled na ploše počítače ukazuje, co vidí vaše levé oko, takže ten, kdo sedí
u počítače, může sledovat totéž. Vzhled se přepne na vzhled pro VR, který zachovává čáry a hrany technického
vzhledu a kreslí je s obnovovací frekvencí brýlí. Vzhled, který jste si zvolili, zůstává pro plochu počítače.

Zpět se vrátíte tlačítkem **Opustit VR** na stejném místě pásu karet. Kamera na ploše, její pohled
i váš vzhled jsou stejné jako před vstupem. Když si brýle sundáte nebo ukončíte běhové prostředí OpenXR,
Builder VR opustí sám.

## Obnovovací frekvence

Builder je stavěný na 90 snímků za sekundu. Při vstupu do VR požádá běhové prostředí OpenXR o 90 Hz, pokud
prostředí 90 Hz uvádí mezi frekvencemi, které brýle zvládnou, a frekvenci, kterou dostal, vypíše do konzole,
například `XrSession: refresh rate 90.0 Hz; asked for 90.0 Hz: yes; listed [72.0, 90.0]`.

Některá prostředí žádné frekvence neuvádějí nebo aplikaci volbu nedovolí. Konzole pak hlásí, že frekvence je
nastavením prostředí: nastavte brýle na 90 Hz v nastavení běhového prostředí, ještě než Builder spustíte. Brýle,
které 90 Hz nezvládnou, si ponechají svou frekvenci.

## Ovladače

Builder čte oba ovladače: jejich polohu ve vašich rukou, spouště, úchopová tlačítka, tlačítka a páčky.

- **Levá ruka**: panel na zápěstí (viz dále). Uvidíte ho, když levou dlaň otočíte k obličeji; tlačítkem menu na
  levém ovladači ho připnete, aby zůstal vidět, a dalším stisknutím ho uvolníte.
- **Pravá ruka**: paprsek z ovladače ukazuje na věci. Když jím míříte na panel na zápěstí, mačkáte jeho tlačítka
  spouští stejně jako myší. Když jím míříte do scény, ukazuje, na co narazí: na terén, kolej, stavební objekt,
  nástupiště, umístěný objekt, například stožár, budovu nebo kolejové spojení. Paprsek dosáhne do 200 m.
- **Pravá páčka**: do strany otáčí pohledem (viz *Pohodlí*). Vychýlením dopředu při chůzi určíte, kam se přenesete.
- **Úchopová tlačítka**: u stolu jimi uchopíte model (viz *Model na stole*).

## Panel na zápěstí

Panel nad levým zápěstím nabízí ovládání prohlídky:

- **Přehrát** a **Pozastavit**, **−** a **+**: přehrávání jízdy a jeho rychlost, stejně jako
  ovládání přehrávání na ploše počítače. Rychlost je uvedena mezi oběma tlačítky.
- **Číselná klávesnice** a **Přejít**: napište staničení v kilometrech, například 13,45, a stiskněte **Přejít**.
  V kabině se tam přesune vlak, při chůzi se ocitnete vedle koleje v tomto místě.
- **Kabina**, **Chůze** a **Stůl**: volba, kde stojíte, nebo model na stole (viz dále). Tlačítko **Kabina** je
  šedé, dokud na ploše počítače není načtena jízda se soupravou.
- **Měření**: zapíná a vypíná měření (viz dále).
- **Poznámka**: zapíná a vypíná poznámky (viz dále).
- **1:200** až **1:5 000**: měřítko modelu na stole, vedle nich měřítko, které právě platí. Fungují jen u stolu.
- **Vymazat** a výsledek měření: změřená vzdálenost, její vodorovná část a výškový rozdíl.
- **Vycentrovat**: v kabině vrátí vaše oči do místa očí strojvedoucího, pohledem dopředu.
- **Opustit VR**: totéž jako **Opustit VR** na pásu karet.
- Dole je doba vykreslování snímků za poslední sekundu, pro grafickou kartu a pro procesor.

## Jízda v kabině

**Kabina** vás posadí na místo strojvedoucího v čelním voze; oči máte na stejném místě jako kamera kabiny na
ploše počítače. Jedete s vozem: oblouky, převýšení i sklon vidíte tak, jak jsou, a vinětace (viz *Pohodlí*)
ztmavuje okraje, když vlak zrychluje nebo brzdí. Hlavou v kabině pohybujete volně. Pokud jste se naklonili nebo
otočili, **Vycentrovat** vrátí vaše oči do místa očí, pohledem ve směru jízdy. Páčka vás otáčí na sedadle. Skříň
vlastního vozu kolem vás vykreslena není, stejně jako v pohledu z kabiny na ploše.

## Chůze podél trati

**Chůze** vás postaví na zem pod místem, kde jste; z kabiny 3,5 m vpravo od koleje vedle vlaku. Chcete-li se
přesunout, vychylte pravou páčku dopředu a držte ji: z pravé ruky vyjde oblouk a ukáže, kam se přenesete: modře
tam, kde lze stát, a červeně tam, kde ne. Pusťte páčku a přenesete se tam. Přenést se lze na terén, těleso
trati, stavební objekt, například mostovku, nebo na nástupiště, pokud plocha není strmější než 30°; na stěně
nebo strmém svahu oblouk končí a je červený. Dopadnete vlastníma nohama na místo, kam jste mířili, a díváte se
stejným směrem jako předtím; pohled na desetinu sekundy ztmavne. Staničení na panelu vás přenese ke koleji v
tomto místě, 3,5 m vpravo od ní, pohledem podél trati.

## Model na stole

**Stůl** postaví scénu na stůl před vás jako model v měřítku 1:500. Stůl stojí 0,6 m před vámi a jeho deska je
ve výšce pasu, 0,9 m nad podlahou. Uprostřed stolu je místo, kde jste stáli, nebo, pokud jste přišli z pohledu
na ploše počítače, střed tohoto pohledu. Sami si zachováte svou velikost: můžete stůl obejít a naklonit se nad něj.

- **Posun modelu**: držte jedno úchopové tlačítko a pohněte rukou. Model ruku následuje, jako byste jej posouvali
  po stole.
- **Měřítko a otočení**: držte obě úchopová tlačítka. Roztažením rukou model zvětšíte, přiblížením zmenšíte,
  otočením rukou kolem sebe jej otočíte. Mění se a otáčí kolem bodu mezi vašima rukama. Měřítko lze měnit od
  1:100 do 1:20 000 a tlačítka **1:200** až **1:5 000** na panelu je nastaví přímo.
- Model zůstává vodorovný: otáčí se jen kolem svislé osy.
- Ukazuje se jen část scény na stole a kolem něj; co leží dál, je skryto, vždy po celých dlaždicích. Slunce se
  otáčí s modelem, takže stíny padají jako ve scéně.
- Staničení na panelu přesune kolej v tomto místě doprostřed stolu.

**Kabina** nebo **Chůze** vás od stolu vrátí do skutečného měřítka; **Chůze** vás postaví na zem v místě, které bylo
uprostřed stolu.

## Měření

Stiskněte na panelu **Měření**, pak pravou rukou ukažte na místo a stiskněte spoušť: to je bod A. Ukažte na
druhé místo a stiskněte spoušť znovu: to je bod B. Každý bod ukazuje malá značka a mezi nimi vede čára. Panel
ukazuje s přesností na milimetr vzdálenost z A do B, její vodorovnou část a výšku bodu B nad bodem A (zápornou,
když je B níž). Třetím stisknutím začne nové měření od nového bodu A a **Vymazat** měření smaže. Měřit lze v
kabině, při chůzi i u stolu; body zůstávají na svém místě ve scéně, i když se pohybujete. Dalším stisknutím
**Měření** měření vypnete; výsledek zůstane, dokud nestisknete **Vymazat** nebo neopustíte VR.

## Poznámky

Poznámkou označíte něco, na co se má někdo podívat, přímo tam, kde to vidíte. Stane se z ní připomínka v
projektu, stejně jako po příkazu **Přidat připomínku** na ploše počítače (viz [Připomínky k
revizi](27-review-topics.md)), takže je v seznamu připomínek a do souboru BCF se zapíše jako každá jiná.

1. Stiskněte na panelu **Poznámka**. Poznámky a měření se střídají: zapnutí jednoho vypne druhé.
2. Ukažte pravou rukou na danou věc, například na stožár, a stiskněte spoušť. Tam, kde paprsek věc zasáhl, se
   objeví červený špendlík a panel ukáže stránku poznámky. Builder si v tu chvíli zapamatuje, na co jste ukázali,
   místo špendlíku, kde byla vaše hlava a kam se dívala, a obraz, který vidělo vaše levé oko.
3. Na stránce zvolte **Problém**, **Komentář** nebo **Dotaz** a jeden z krátkých textů: **Ověřit volný
   prostor**, **Ověřit polohu**, **Ověřit výšku**, **Tady něco chybí**, **Kolize s jiným prvkem**, **Tohle
   nevypadá dobře** nebo **Na později**. Cokoli delšího dopište později na ploše počítače.
4. Stiskněte **Uložit**. Nejdřív se odešle obraz, potom vznikne připomínka. Jejím názvem je druh, text a to, na
   co jste ukázali, se staničením, stojí-li to na koleji, například „Problém: Ověřit volný prostor, Trakční
   vedení v km 4,250“. Jejím pohledem je pohled vaší hlavy v okamžiku stisknutí spouště, i když jste se mezitím
   pohnuli, a jejím obrázkem je obraz levého oka, nejvýš 1 920 pixelů široký. Jako autor se uvede jméno uložené
   na ploše počítače jako **vaše jméno**.

**Zrušit** odstraní špendlík a nic nevytvoří. Když se obraz nebo připomínku vytvořit nepodaří, špendlík zmizí,
stránka uvede důvod a nic nezůstane napůl hotové; **Zavřít** stránku skryje. Bod na terénu nebo na okolí vytvoří
připomínku bez připojeného objektu; špendlík se přesto zachová. Po každé poznámce zůstanou poznámky zapnuté pro
další.

Každá připomínka projektu se ve VR ukazuje jako značka: barevná koule na tyčce, červená pro problém, modrá pro
komentář, žlutá pro dotaz a šedá pro jiný druh, a nad ní název připomínky. Připomínka stojí na svém špendlíku,
má-li ho, jinak na svém prvním objektu; připomínka bez špendlíku i bez objektu značku nemá. Připomínka
vytvořená, změněná nebo smazaná na ploše počítače, vrácením změny nebo importem souboru BCF se ukáže hned. U
stolu si špendlíky i značky zachovají svou velikost v místnosti. Špendlík se ukládá v projektu, ne v BCF, který
pro něj nemá místo.

## Pohodlí

Builder nikdy neotáčí ani neposouvá pohled bez vás: otáčí jím jen vaše hlava a páčka ovladače.

- **Otáčení po skocích** (výchozí): vychýlením pravé páčky do strany se otočíte o pevný úhel, 30°, pokud
  nezvolíte 15° nebo 45°. Otáčíte se kolem vlastní hlavy, takže zůstáváte stát na místě. Před dalším otočením
  nechte páčku vrátit do středu.
- **Plynulé otáčení**: dokud pravou páčku držíte do strany, otáčíte se rovnoměrně o 90° za sekundu. Ve výchozím
  stavu je vypnuté; někomu je méně příjemné.
- **Vinětace**: když se pohled podél země zrychluje nebo zpomaluje, okraje zorného pole ztmavnou, a to tím víc,
  čím prudší je změna rychlosti. Při stálé rychlosti a v klidu se vinětace neobjevuje. Ve výchozím stavu je
  zapnutá.

Nastavení pohodlí se ukládá spolu s ostatními nastaveními klienta, v oddílu `[xr]` souboru `settings.cfg`
(kde jej najdete, popisuje [Zprovoznění ze zdrojového kódu](01-installation.md)). Toto sestavení pro ně zatím
nemá stránku v **Nastavení**: chcete-li je změnit, zavřete Builder a upravte tyto řádky.

```ini
[xr]
snap_deg=30
smooth_turn=false
vignette=true
```

`snap_deg` je 15, 30 nebo 45. Při jiné hodnotě nebo poškozeném řádku platí výchozí hodnota.

## Záznam doby vykreslování snímků

VR je pohodlná, jen když je každý snímek hotový včas. Aplikace proto u každého snímku zaznamenává čas grafické
karty, čas vykreslovacího a hlavního vlákna, čas mezi snímky, počet volání vykreslení, počet primitiv, obsazenou
videopaměť a čas načítání: kolik hlavního vlákna zabralo načítání terénu, okolí a trati kolem vás. Na konci
zaznamenané trasy zapíše záznam `xr_timing\<trasa>-<datum>-<čas>.json` vedle souboru `settings.cfg`. Záznam
uvádí u každé veličiny medián (p50), p90, p99 a maximum, počet snímků, počet snímků delších než 22,2 ms (dvě
obnovení při 90 Hz) a počet snímků, které překročily časový limit, spolu s přepínači vzhledu, velikostí obrazu
pro každé oko, obnovovací frekvencí brýlí a verzí sestavení. V brýlích ukazuje panel na zápěstí hodnoty za
poslední sekundu.

### Zaznamenaná trasa

Soubor trasy přehraje pokaždé stejnou prohlídku, takže lze porovnat dvě měření: jízdu v kabině od zadaného času
jízdy, chůzi s přesuny na zadaná staničení a s celou otočkou po skocích a nakonec otáčení modelu na stole ve
dvou měřítkách. Parametr `--xr-route <soubor>` mezi vlastními parametry Builderu ji přehraje, jakmile je projekt
zobrazený, a do VR vstoupí, pokud v ní ještě není. Její záznam `xr_timing\<trasa>-<datum>-<čas>.json` obsahuje
každou část trasy i celek, limity ze souboru trasy s vyhodnocením každé veličiny, obnovovací frekvenci, o kterou
Builder požádal, a omezení snímků, se kterým běžel. Trasa scénáře 1 je
`client\addons\coypu_xr\route\vr_route_scenario1.json`; svůj projekt uvádí cestou pod `${COYPU_DATA}`.

`tools\run_vr_proxy.ps1 -Screen <monitor>` tuto trasu změří bez brýlí: spustí backend a Builder se simulovanými
brýlemi popsanými níže, na monitoru, který zadáte, s vypnutou vertikální synchronizací a nejvýš 90 snímky za
sekundu, přehraje trasu a vypíše hodnoty každé části i s vyhodnocením. Potřebuje proměnnou `COYPU_DATA`
nastavenou na vaši složku s daty. `-AllowNetwork` dovolí prvnímu běhu stáhnout terén, který projekt potřebuje; bez
něj běh zůstane bez sítě.

### Když je dlouhý jediný snímek

Jediný dlouhý snímek je cítit jako škubnutí. Záznam trasy uvádí deset nejdelších snímků (`longest_frames`): kdy a kde
každý přišel, kolik času zabraly skripty (`process_ms`), práce odložená na konec snímku (`deferred_ms`),
vykreslení (`draw_ms`), fyzika a zbytek, a co v něm běželo: připojené dlaždice, odpovědi backendu, překlad shaderů.
Konzole vypíše tři nejdelší a `run_vr_proxy.ps1` ke každému z nich vypíše, jak byl počítač v té sekundě
vytížený.

Dlouhý snímek, ve kterém nic neběželo a který je označený `THE PC WAS FULL`, způsobily jiné programy: když obsadí
všechna jádra procesoru, nechá Windows Builder čekat, než na něj přijde řada. Před prohlídkou ve VR proto zavřete
programy, které na pozadí hodně počítají, a po zapnutí počítače mu dejte několik minut, než dokončí spouštění.

## Bez brýlí

Pro vývoj nahradí parametr `--xr-mock` mezi vlastními parametry Builderu (za `--`) prostředí OpenXR simulovanými
brýlemi: hlásí dvě oči o 2 064 × 2 208 pixelech a běžící relaci, takže **Vstoupit do VR** funguje a plocha počítače
ukazuje levé oko tak, jak by je dostaly brýle. Nepotřebuje žádné běhové prostředí OpenXR.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```

---

Předchozí: [Vykreslování v Blenderu](29-offline-rendering.md) · [Obsah](index.md) · Další: [Zdvoukolejnění
úseku trati](31-doubling-a-section.md)
