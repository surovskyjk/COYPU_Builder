# 30. Prohlídka ve virtuální realitě

[Obsah](index.md) · [English](../en/30-vr-review.md)

COYPU Builder umí zobrazit svůj 3D pohled v brýlích pro virtuální realitu (VR), takže můžete stát u koleje ve
skutečném měřítku, jet v kabině nebo se naklonit nad model trati na stole. Ve VR se díváte, měříte a píšete
poznámky. Poznámka je jediné, co VR do projektu přidá: stane se z ní připomínka k revizi, stejně jako z **Add
topic** na ploše počítače. Návrhové panely zůstávají na ploše počítače.

## Prvních pět minut

1. **Připojte brýle k počítači** a u bezdrátových spusťte přenos obrazu. Vezměte si do rukou oba ovladače.
2. Na ploše počítače otevřete projekt a stiskněte **VR** (Enter VR, vstoupit do VR) na konci skupiny **View** na
   kartě **Home**. Builder řekne, že se musí znovu spustit v režimu VR, a zeptá se na neuložené změny. Stiskněte
   **Restart in VR mode** (restartovat v režimu VR): vrátí se se stejným projektem a stejným pohledem.
3. **Nasaďte si brýle.** Stojíte tam, kde byla kamera na ploše, a před vámi stojí panel:

   ![Uvítací panel ve VR: jízda v kabině, chůze, model na stole, ukázka ovládání a volby pohodlí](../img/30-vr-welcome.png)

4. **Namiřte paprsek na tlačítko a stiskněte spoušť**, tedy tlačítko pod ukazováčkem. Tak se na panelu tiskne
   všechno. Lehké ťuknutí v ruce říká, že paprsek je na tlačítku, silnější, že jste ho stiskli.
5. Poprvé stiskněte **Show me how** (ukažte mi, jak na to). V pěti krátkých krocích si vyzkoušíte stisk, přesun,
   otočení, otevření panelu a otočení a zvětšení modelu na stole. Každý krok čeká, až ho uděláte; **Skip this
   step** (přeskočit tento krok) a **End** (konec) jsou po ruce vždy.
6. Zvolte, kam chcete: **Ride in the cab** (jízda v kabině), **Walk** (chůze) nebo **Model on a table** (model
   na stole). Na panelu to můžete kdykoli změnit.

Tři věci vás vždy vrátí:

- **Panel** otevřete a zavřete horním tlačítkem volné ruky, na levém ovladači **Y**.
- **Ztratili jste se, jste moc vysoko, moc nízko nebo se díváte jinam?** Podržte totéž tlačítko na sekundu, nebo
  stiskněte na panelu **Recentre** (vycentrovat).
- **Hotovo?** Stiskněte **Leave VR** (opustit VR) na panelu nebo na ploše počítače. Když si brýle sundáte nebo
  ukončíte jejich software, Builder VR opustí sám.

## Co dělá které tlačítko

V rukou vidíte oba ovladače. U tlačítka je napsáno, co dělá, a vede k němu čára: prvních 20 sekund v každém
režimu, vždy když ovladač zvednete a půl sekundy se na něj díváte, a pořád, dokud je zapnutá nápověda **Help**.
Stisknuté tlačítko se rozsvítí a pohne.

![Oba ovladače při chůzi, u každého tlačítka popisek](../img/30-vr-labels.png)

Tabulka platí pro praváka. Pro leváka (viz [Pro každého](#pro-každého)) si ruce úlohy vymění, X s A a Y s B; jen
tlačítko nabídky zůstává na levém ovladači.

| Ruka | Tlačítko | Kdy | Co dělá |
|---|---|---|---|
| Pravý ovladač | Spoušť | vždy | Stiskne tlačítko, na které míří paprsek. |
| Pravý ovladač | Spoušť | při zapnutém **Measure** (měření) | Zadá bod měření. |
| Pravý ovladač | Spoušť | při zapnutém **Markup** (poznámka) | Umístí poznámku tam, kam míří paprsek. |
| Pravý ovladač | Páčka dopředu | při chůzi | Dopředu ukáže, kde budete stát; po puštění se tam přesunete. |
| Pravý ovladač | Páčka do strany | vždy | Do strany vás otočí. |
| Pravý ovladač | A | v kabině | Rozjede nebo zastaví vlak. |
| Oba ovladače | Boční tlačítko | u stolu | Drží a posouvá model. Obě najednou ho otáčejí a mění měřítko. |
| Levý ovladač | Y | vždy | Otevře nebo zavře panel. |
| Levý ovladač | Y, podržet | vždy | Po sekundě držení vás vrátí na dobré místo. |
| Levý ovladač | X | vždy | Ukáže nebo skryje popisky. |
| Levý ovladač | Tlačítko nabídky | vždy | Totéž, pokud ho brýle nepoužívají samy. |

Tlačítko nabídky dělá totéž co **Y**, stisknuté i podržené. Když brýle ovladač nevidí, jeho model se ztratí a
panel to řekne.

## Co potřebujete

- Brýle pro VR k počítači s **běhovým prostředím OpenXR**, tedy softwarem, který k brýlím patří nebo je součástí
  jejich aplikace pro počítač. Builder pracuje s každým běhovým prostředím, které dodržuje standard OpenXR, ať
  jsou brýle připojené kabelem, nebo přes Wi-Fi. V nastavení tohoto prostředí je zvolte jako aktivní běhové
  prostředí OpenXR v systému.
- Grafickou kartu, která zvládne vykreslit pohled dvakrát, pro každé oko zvlášť, asi 2 000 × 2 000 pixelů, s
  obnovovací frekvencí brýlí.

## Když VR nezačne

VR je způsob spuštění aplikace: OpenXR se spouští spolu s aplikací, nebo vůbec. Běžné spuštění brýle nehledá.
Proto **Enter VR** Builder spustí znovu. Když něco chybí, zpráva řekne co:

| Zpráva říká | Co udělat |
|---|---|
| This computer has no OpenXR runtime (v počítači není běhové prostředí OpenXR) | Nainstalujte software brýlí pro počítač a v jeho nastavení ho zvolte jako běhové prostředí OpenXR. Pak znovu stiskněte **Enter VR**. |
| The headset did not answer when the app started (brýle se při spuštění neozvaly) | Připojte brýle, spusťte přenos obrazu, nasaďte si je a stiskněte **Restart in VR mode**. |
| Put the headset on. VR begins when it is ready. (nasaďte si brýle) | Nasaďte si je a probuďte je. VR začne sama. **Cancel** (zrušit) v liště nad 3D pohledem čekání ukončí. |

Projekt, který ještě nemá soubor, se po restartu neotevře: když se Builder zeptá, uložte ho.

V režimu VR můžete začít i rovnou. Ve složce `<checkout>` spusťte `tools\run_dev.ps1 -VR`. Spouštíte-li klienta
sami, uveďte `--xr-mode on` před oddělovač `--`, za kterým začínají vlastní parametry Builderu, a `--vr` za něj.

## Panel

Panel je nad zápěstím volné ruky. Otočte její dlaň k obličeji a na chvíli ho uvidíte, nebo ho stiskem **Y**
nechte otevřený. **Put it here** (nechat tady) ho postaví do místnosti, 1 m před vás, takže máte obě ruce volné;
**To the wrist** (k zápěstí) ho vrátí. Má čtyři stránky:

- **Go** (místa): **Cab**, **Walk** a **Table** (kabina, chůze, stůl), místa na trati a přehrávání jízdy. Místo
  vás tam přenese: začátek, zastávky, mosty a jiné stavební objekty a kolejové konstrukce, podle staničení.
  **Chainage…** (staničení) otevře číselnou klávesnici pro jiné místo, například 13,45. V kabině se tam přesune
  vlak, při chůzi se ocitnete vedle koleje, u stolu se posune model.
- **Tools** (nástroje): **Measure**, **Markup** a měřítko modelu na stole.
- **Settings** (nastavení): volby z oddílu [Pro každého](#pro-každého) a časování snímků za poslední sekundu,
  pro grafickou kartu a pro procesor.
- **Help** (nápověda): tlačítka právě platného režimu slovy a znovu **Show me how**.

**Recentre** a **Leave VR** jsou dole na každé stránce. Šedé tlačítko řekne proč, když na něj namíříte: **Cab**
potřebuje jízdu se soupravou, načtenou na ploše počítače.

![Stránka Go na panelu: kabina, chůze a stůl, místa na trati a přehrávání](../img/30-vr-panel.png)

## Jízda v kabině

**Cab** vás posadí na místo strojvedoucího v čelním voze jízdy, do stejného místa očí, jaké má kamera kabiny na
ploše počítače. Jedete s vozem: oblouky, převýšení i sklon se ukazují tak, jak jsou, a okraje pohledu ztmavnou,
když vlak zrychluje nebo brzdí. Hlavou v kabině pohybujete volně. **Recentre** vrátí vaše oči do místa očí,
pohledem ve směru jízdy. Páčka vás otáčí na sedadle. Skříň vlastního vozu kolem vás vykreslena není, stejně jako
v pohledu z kabiny na ploše.

## Chůze podél trati

**Walk** vás postaví na zem pod místem, kde jste; z kabiny vedle vlaku, 3,5 m od koleje.

Chcete-li se přesunout, zatlačte páčku dopředu a držte ji. Z ruky vyletí oblouk a kroužek ukáže, kde budete
stát. Když páčku přitom **natáčíte**, otáčí se šipka na kroužku: tím směrem se budete dívat. Pusťte páčku a jste
tam. Pohled na desetinu sekundy ztmavne.

![Oblouk, kroužek v místě, kde budete stát, a šipka, která ukazuje, kam se budete dívat](../img/30-vr-move.png)

Stát můžete na terénu, na tělese trati, na stavebním objektu, například na mostovce, nebo na nástupišti. Červený
kroužek je místo, kde stát nelze, a řekne proč: **Too steep to stand on** (příliš strmé místo, přes 30°), **Not
a place to stand** (tady se stát nedá: stěna, střecha, vlak) nebo **Too far: aim nearer** (příliš daleko: miřte
blíž).

## Model na stole

**Table** postaví scénu na stůl před vás jako model v měřítku 1:500. Stůl stojí 0,6 m před vámi a jeho deska je
ve výšce pasu, 0,9 m nad podlahou. Uprostřed stolu je místo, kde jste stáli, nebo, pokud jste přišli z pohledu
na ploše počítače, střed tohoto pohledu. Sami si zachováte svou velikost: můžete stůl obejít a naklonit se nad
něj.

- **Posun modelu**: držte jedno boční tlačítko a pohněte rukou. Model ruku následuje, jako byste jej posouvali
  po stole.
- **Měřítko a otočení**: držte obě boční tlačítka. Roztažením rukou model zvětšíte, přiblížením zmenšíte,
  otočením rukou kolem sebe jej otočíte. Mění se a otáčí kolem bodu mezi vašima rukama. Měřítko jde od 1:100 do
  1:20 000 a tlačítka **1:200** až **1:5 000** na stránce **Tools** je nastaví přímo.
- Model zůstává vodorovný: otáčí se jen kolem svislé osy.
- Ukazuje se jen část scény na stole a kolem něj; co leží dál, je skryto, vždy po celých dlaždicích. Slunce se
  otáčí s modelem, takže stíny padají jako ve scéně.
- **Recentre** postaví stůl znovu před vás, ať jste v místnosti přešli kamkoli.

**Cab** nebo **Walk** vás od stolu vrátí do skutečného měřítka; **Walk** vás postaví na zem v místě, které bylo
uprostřed stolu.

## Měření

Na stránce **Tools** panelu stiskněte **Measure**, pak ukažte na místo a stiskněte spoušť: to je bod A. Ukažte
na druhé místo a stiskněte spoušť znovu: to je bod B. Každý bod ukazuje malá značka a mezi nimi vede čára. Panel
ukazuje s přesností na milimetr vzdálenost z A do B, její vodorovnou část a výšku bodu B nad bodem A (zápornou,
když je B níž). Třetí stisk začne nové měření od nového bodu A a **Clear** měření smaže. Měřit lze v kabině, při
chůzi i u stolu; body zůstávají na svém místě ve scéně, i když se pohybujete. Dalším stiskem **Measure** měření
vypnete; výsledek zůstane, dokud nestisknete **Clear** nebo neopustíte VR.

## Poznámky

Poznámkou označíte něco, na co se má někdo podívat, přímo tam, kde to vidíte. Stane se z ní připomínka k revizi
v projektu, stejně jako z **Add topic** na ploše počítače (viz [Připomínky k revizi](27-review-topics.md)), takže
je v seznamu připomínek a do souboru BCF se zapíše jako každá jiná.

1. Na stránce **Tools** panelu stiskněte **Markup**. Poznámky a měření se střídají: zapnutí jednoho vypne druhé.
2. Ukažte na danou věc, například na stožár, a stiskněte spoušť. Tam, kde paprsek věc zasáhl, se
   objeví červený špendlík a panel ukáže stránku poznámky. Builder si v tu chvíli zapamatuje, na co jste ukázali,
   místo špendlíku, kde byla vaše hlava a kam se dívala, a obraz, který vidělo vaše levé oko.
3. Na stránce zvolte **Issue**, **Comment** nebo **Question** (problém, komentář, dotaz) a jeden z krátkých textů:
   **Check the clearance** (ověřit volný prostor), **Check the position** (ověřit polohu), **Check the height**
   (ověřit výšku), **Something is missing here** (tady něco chybí), **Conflict with another element** (kolize
   s jiným prvkem), **This looks wrong** (tohle nevypadá dobře) nebo **Note for later** (na později). Cokoli
   delšího dopište později na ploše počítače.
4. Stiskněte **Save** (uložit). Nejdřív se odešle obraz, potom vznikne připomínka. Jejím názvem je druh, text
   a to, na co jste ukázali, se staničením, stojí-li to na koleji, například „Issue: Check the clearance, catenary
   at km 4.250“. Jejím pohledem je pohled vaší hlavy v okamžiku stisku spouště, i když jste se mezitím pohnuli,
   a jejím obrázkem je obraz levého oka, nejvýš 1 920 pixelů široký. Jako autor se uvede jméno uložené na ploše
   počítače jako **vaše jméno**.

**Cancel** (zrušit) odstraní špendlík a nic nevytvoří. Když se obraz nebo připomínku vytvořit nepodaří, špendlík
zmizí, stránka řekne proč a nic nezůstane napůl hotové; **Close** (zavřít) stránku skryje. Bod na terénu nebo na
okolí vytvoří připomínku bez připojeného objektu; špendlík se přesto zachová. Po každé poznámce zůstanou poznámky
zapnuté pro další.

Každá připomínka projektu se ve VR ukazuje jako značka: barevná koule na tyčce, červená pro problém, modrá pro
komentář, žlutá pro dotaz a šedá pro jiný druh, nad ní její název. Připomínka stojí na svém špendlíku, má-li ho,
jinak na svém prvním objektu; připomínka bez obojího značku nemá. Připomínka vytvořená, změněná nebo smazaná na
ploše počítače, vrácením kroku nebo importem souboru BCF se ukáže hned. U stolu si špendlíky i značky zachovají
svou velikost v místnosti. Špendlík se ukládá v projektu, ne v BCF, který pro něj nemá místo.

## Pro každého

Tyto volby jsou na uvítacím panelu, na stránce **Settings** panelu a na ploše počítače v **Settings**
(nastavení) v oddílu **VR**. Zůstanou uložené pro příště.

- **Pointing hand** (ruka s paprskem): pravá, nebo levá. Druhá ruka drží panel.
- **Posture** (poloha): vsedě se oči zvednou do výšky stojícího člověka, takže můžete pracovat ze židle. Až si
  sednete, stiskněte **Recentre**.
- **Turning** (otáčení): po 15°, 30° nebo 45°, nebo plynule o 90° za sekundu, dokud páčku držíte do strany.
  Výchozí je otáčení po 30°; plynulé je někomu méně příjemné.
- **Dark edges in motion** (ztmavení okrajů): když se pohled podél země zrychluje nebo zpomaluje, jeho okraje
  ztmavnou, a to tím víc, čím prudší je změna rychlosti. Při stálé rychlosti a v klidu neztmavne nic. Ve
  výchozím stavu zapnuté.
- **Text**: běžný, velký nebo velmi velký, pro panel, popisky u tlačítek a u oblouku.
- **Button labels** (popisky tlačítek): zpočátku, nebo vždy.

Na ploše počítače lze navíc zvolit, zda se použijí vlastní modely ovladačů, když je brýle nabízejí. Builder
nikdy neotáčí ani neposouvá pohled bez vás: otáčí jím jen vaše hlava a páčka.

## Na ploše počítače

3D pohled na ploše počítače ukazuje, co vidí vaše levé oko, takže ten, kdo sedí u počítače, může sledovat totéž.
V liště nad ním jsou **Recentre** a **Leave VR**: pomocník vás může vrátit na dobré místo nebo z VR vyvést.
Vzhled se přepne na vzhled pro VR, který zachovává čáry a hrany technického vzhledu, krajinu kolem trati kreslí
jako [prezentační vzhled](28-presentation-and-output.md#okolí-trati), jen úsporněji, a drží obnovovací frekvenci
brýlí. Po opuštění VR jsou kamera na ploše, její pohled i váš vzhled stejné jako předtím.

## Obnovovací frekvence

Builder je stavěný na 90 snímků za sekundu. Při vstupu do VR požádá běhové prostředí OpenXR o 90 Hz, pokud
prostředí 90 Hz uvádí mezi frekvencemi, které brýle zvládnou, a frekvenci, kterou dostal, vypíše do konzole,
například `XrSession: refresh rate 90.0 Hz; asked for 90.0 Hz: yes; listed [72.0, 90.0]`.

Některá prostředí žádné frekvence neuvádějí nebo aplikaci volbu nedovolí. Konzole pak hlásí, že frekvence je
nastavením prostředí: nastavte brýle na 90 Hz v nastavení běhového prostředí, ještě než Builder spustíte. Brýle,
které 90 Hz nezvládnou, si ponechají svou frekvenci.

## Záznam časování snímků

VR je pohodlná, jen když je každý snímek hotový včas. Sledování časování snímků zaznamenává pro každý snímek
čas grafické karty, čas vykreslovacího a hlavního vlákna, čas mezi snímky, počet volání vykreslení, počet
primitiv, obsazenou videopaměť a čas načítání: kolik hlavního vlákna zabralo načítání terénu, okolí a trati
kolem vás. Na konci zaznamenané trasy zapíše záznam `xr_timing\<trasa>-<datum>-<čas>.json` vedle souboru
`settings.cfg`. Záznam uvádí u každé veličiny medián (p50), p90, p99 a maximum, počet snímků, počet snímků delších
než 22,2 ms (dvě obnovení při 90 Hz) a počet snímků nad rozpočtem, spolu s přepínači vzhledu, velikostí obrazu
pro každé oko, obnovovací frekvencí brýlí a verzí sestavení. V brýlích ukazuje poslední sekundu stránka
**Settings** panelu.

### Zaznamenaná trasa

Soubor trasy přehraje pokaždé stejnou prohlídku, takže lze porovnat dvě měření: jízdu v kabině od zadaného času
jízdy, chůzi s přesuny na zadaná staničení a s celou otočkou po skocích a model na stole, otočený a ukázaný ve
dvou měřítkách. Parametr `--xr-route <soubor>` mezi vlastními parametry Builderu ji přehraje, jakmile je projekt
zobrazený, a do VR vstoupí, pokud v ní ještě není. Její záznam `xr_timing\<trasa>-<datum>-<čas>.json` obsahuje
každou část trasy i celek, rozpočet ze souboru trasy s kontrolou každé veličiny, obnovovací frekvenci, o kterou
Builder požádal, a omezení snímků, se kterým běžel. Trasa scénáře 1 je
`client\addons\coypu_xr\route\vr_route_scenario1.json`; svůj projekt uvádí cestou pod `${COYPU_DATA}`.

`tools\run_vr_proxy.ps1 -Screen <monitor>` tuto trasu změří bez brýlí: spustí backend a Builder se simulovanými
brýlemi popsanými níže, na monitoru, který zadáte, s vypnutou vertikální synchronizací a nejvýš 90 snímky za
sekundu, přehraje trasu a vypíše hodnoty každé části a kontrolu každé z nich. Potřebuje proměnnou `COYPU_DATA`
nastavenou na vaši složku s daty. `-AllowNetwork` dovolí prvnímu běhu stáhnout terén, který projekt potřebuje; bez
něj běh zůstane bez sítě.

### Když je dlouhý jediný snímek

Jediný dlouhý snímek je cítit jako škubnutí. Záznam trasy uvádí deset nejdelších snímků (`longest_frames`): kdy a kde
každý přišel, jak se jeho čas dělí na skripty (`process_ms`), práci odloženou na konec snímku (`deferred_ms`),
vykreslení (`draw_ms`), fyziku a zbytek, a co v něm běželo: připojené dlaždice, odpovědi backendu, překlad shaderů.
Konzole vypíše tři nejdelší a `run_vr_proxy.ps1` ke každému z nich vypíše, jak byl počítač v té sekundě
vytížený.

Dlouhý snímek, ve kterém nic neběželo a který je označený `THE PC WAS FULL`, způsobily jiné programy: když obsadí
všechna jádra procesoru, nechá Windows Builder čekat, než na něj přijde řada. Před prohlídkou ve VR proto zavřete
programy, které na pozadí hodně počítají, a po zapnutí počítače mu dejte několik minut, než dokončí spouštění.

## Bez brýlí

Pro vývoj nahradí parametr `--xr-mock` mezi vlastními parametry Builderu (za `--`) prostředí OpenXR simulovanými
brýlemi: hlásí dvě oči o 2 064 × 2 208 pixelech a běžící relaci, takže **Enter VR** funguje a plocha počítače
ukazuje levé oko tak, jak by je dostaly brýle. Nepotřebuje žádné běhové prostředí OpenXR.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```

---

Předchozí: [Vykreslování v Blenderu](29-offline-rendering.md) · [Obsah](index.md) · Další: [Zdvoukolejnění
úseku trati](31-doubling-a-section.md)
