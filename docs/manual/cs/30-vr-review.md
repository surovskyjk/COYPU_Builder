# 30. Prohlídka ve virtuální realitě

[Obsah](index.md) · [English](../en/30-vr-review.md)

COYPU Builder umí zobrazit svůj 3D pohled v brýlích pro virtuální realitu (brýle pro VR, dále jen brýle).
Můžete tak stát u koleje ve skutečném měřítku, jet v kabině nebo se naklonit nad model trati na stole. Ve VR
si trať prohlížíte, měříte a zapisujete poznámky. Do projektu přidává VR jen poznámky: z každé se stane
připomínka k revizi, stejná, jakou vytvoří **Přidat připomínku** na ploše počítače. Návrhové panely zůstávají
na ploše počítače.

## Připojení brýlí

Zvolte **Připojit brýle…** v nabídce **Nápověda ▾** na kartě **Projekt**. Najdete ho i v každém hlášení, které říká, proč VR nezačala. Řádek nahoře v okně vždy říká to jediné, co máte
udělat teď, a provede to modré tlačítko. Pod ním je pět kroků a každý má svou značku: *Hotovo*, *Zbývá*,
*Závada* nebo *Není známo*.

![Připojení brýlí: co udělat teď a pět kroků se značkami](../img/30-connect-headset.png)

1. **Software brýlí v tomto počítači.** Který software pro VR je nainstalovaný, který je aktivní a co je s ním
   špatně. V počítači jich může být víc, používá se ale jen ten aktivní. Mění se to v jeho vlastním nastavení a
   okno řekne kde.
2. **Připojení.** Zvolte své brýle a to, zda jsou připojené **Kabelem**, nebo **Bezdrátově**. Seznam **Co
   stisknout** po řadě uvádí vše, co uděláte na počítači a v brýlích. Pro Meta Quest 3 je přesný, pro jiné brýle
   obecný. Pokračujte, až brýle ukážou prostředí z počítače, ne svou vlastní nabídku.
3. **Brýle odpovídají.** Klikněte na **Vyzkoušet připojení** a do 20 sekund si nasaďte brýle. Test spustí software
   brýlí, pokud ještě neběží, a oněch 20 sekund začne, až tento software odpoví. V brýlích ukáže pozdrav a sám
   skončí, vždy do jedné minuty. Projekt zůstane otevřený. Pak uvidíte název brýlí, velikost jejich obrazu a
   obnovovací frekvence, nebo co se nepovedlo a co s tím.
4. **Ovladače.** Hledá je tentýž test. Ovladač, který spí, probudíte stisknutím kteréhokoli jeho tlačítka.
5. **Tento počítač.** Grafická karta a její volná paměť, hlavní paměť a napájení ze sítě.

Když něco změníte, tlačítko **Zkontrolovat znovu** přečte stav počítače znovu. Až bude vše připravené, klikněte na
**Vstoupit do VR**.

Okno v počítači nic nemění: nic neinstaluje, nic nenastavuje a program spouští jen test. **Kopírovat zprávu** dá do
schránky vše, co okno ví, jako prostý text pro toho, kdo vám pomáhá. Vaše jméno, vaše složky a sériová čísla v něm
nejsou. Během VR totéž okno ukazuje obnovovací frekvenci, čas na jeden snímek a ovladače.

## Prvních pět minut

1. **Připojte brýle k počítači** podle části [Připojení brýlí](#připojení-brýlí). Vezměte si do rukou oba ovladače.
2. Na ploše počítače otevřete projekt a klikněte na **Vstoupit do VR…** na pravém konci
   pásu karet. Builder oznámí, že se musí znovu spustit v režimu VR, a
   zeptá se na neuložené změny. Klikněte na **Restartovat v režimu VR**: Builder se spustí znovu se stejným
   projektem a stejným pohledem.
3. **Nasaďte si brýle.** Stojíte vedle koleje a před sebou máte vlak. Není-li v projektu vlak, stojíte vedle koleje
   nejblíž místu, na které se dívala kamera na ploše počítače. Jakmile hlavu na okamžik zklidníte, objeví se před
   vámi panel:

   ![Uvítací panel ve VR: jízda v kabině, chůze, model na stole, ukázka ovládání a volby pohodlí](../img/30-vr-welcome.png)

4. **Namiřte paprsek na tlačítko a stiskněte spoušť**, tedy tlačítko pod ukazováčkem. Tak se na panelu ovládá
   všechno. Slabé zavibrování ovladače znamená, že paprsek je na tlačítku, silnější, že jste ho stiskli.
5. Napoprvé stiskněte **Ukažte mi, jak na to**. V pěti krátkých krocích si vyzkoušíte stisknutí tlačítka,
   přesun, otočení, otevření panelu a otočení a zvětšení modelu na stole. Každý krok počká, až ho provedete;
   kdykoli můžete stisknout **Přeskočit tento krok** nebo **Konec**.
6. Zvolte, kam chcete jít: **Jízda v kabině**, **Chůze** nebo **Model na stole**. Na panelu volbu kdykoli
   změníte.

Zpátky se vždy dostanete takto:

- **Panel** otevřete a zavřete horním tlačítkem volné ruky, na levém ovladači **Y**. Je-li otevřené uvítání nebo
  **Ukažte mi, jak na to**, zavře **Y** nejdřív je.
- **Ztratili jste se, jste moc vysoko nebo nízko, nebo se díváte jinam?** Podržte totéž tlačítko asi sekundu,
  nebo stiskněte na panelu **Vycentrovat**.
- **Skončili jste?** Stiskněte **Opustit VR** na panelu nebo na ploše počítače.

Brýle si mezitím můžete sundat. Jedoucí vlak se zastaví a znovu ho rozjedete jen vy. Když brýle usnou, ukáže plocha
počítače svůj vlastní pohled a čeká. Nasaďte si je znovu a prohlídka pokračuje sama: v kabině, při chůzi nebo u
stolu, na místě, kde jste skončili, i s vaším měřením.

**Software brýlí můžete kdykoli zavřít.** Builder pak opustí VR, zavře se a sám se znovu otevře na ploše počítače se
stejným projektem a stejným pohledem. Změny, které jste neuložili, v něm zůstanou a dál budou neuložené.

**Projekt bez terénu** má ve VR také rovnou zem, ve výšce koleje. Není vidět, ale můžete se na ni přesunout a umístit
na ni poznámku.

## Průvodce

**Ukažte mi, jak na to** vás naučí tlačítka. Příkaz **Spustit průvodce** na uvítacím panelu a na stránce **Nápověda**
vás s nimi nechá dělat skutečné věci na vašem vlastním projektu. Má šest kapitol, každou na několik minut. Začněte
kteroukoli z nich a skončete, kdy chcete.

| Kapitola | Co v ní děláte |
|---|---|
| **U koleje** | Stojíte u koleje ve skutečné velikosti, přesunete se podél ní o 20 m od kruhu ke kruhu, otočíte se a vrátíte se pomocí **Vycentrovat**. |
| **Jízda** | Vstoupíte do kabiny, rozjedete a zastavíte vlak, přesunete se do další zastávky a vystoupíte vedle vlaku. |
| **Měření** | Změříte vzdálenost od kolejnice ke kolejnici, porovnáte ji se správnou hodnotou a vymažete ji. |
| **Poznámka** | Označíte objekt nebo místo na zemi, zvolíte, čeho se poznámka týká, uložíte ji a uvidíte, kde zůstala. |
| **Model** | Postavíte trať na stůl, posunete ji, otočíte, změníte její měřítko a přejdete na místo na modelu. |
| **Pohodlí** | Vyzkoušíte otáčení, tmavé okraje, sezení a velikost textu a ponecháte si, co vám vyhovuje. |

Jediná karta říká, co máte udělat, a ukazuje tlačítko tak, jak vypadá na vašem ovladači. Na co se máte dívat nebo
mířit, je označené oranžově, a další tlačítko panelu má oranžový rámeček. Je-li označená věc mimo váš pohled, šipka na
okraji karty ukazuje, kam se otočit.

![Krok průvodce: karta s tlačítkem, které máte stisknout, a kruhy, na které se přesunete](../img/30-vr-tour.png)

- **Krok skončí, až ho provedete**, a v obou rukou ucítíte slabé zavibrování. Čas se neměří. Uděláte-li nejdřív něco
  jiného, karta počká.
- **Přeskočit** přejde na další krok (celá přeskočená kapitola se nepočítá za hotovou), **Zpět** vrátí předchozí a
  **Konec** průvodce zavře. Na každé kartě je také **Opustit VR**.
- **Dokud se na kartu díváte, stojí na místě.** Je vedle toho, co máte vidět, na straně volné ruky. Když se od ní
  odvrátíte, popojdete nebo si sednete, za chvíli k vám pomalu přijde.
- **Brýle si můžete kdykoli sundat.** Průvodce pokračuje stejným krokem.
- **Co v projektu není, to průvodce vynechá** a karta řekne proč: bez jízdy se soupravou není jízda v kabině, na
  silnici nejsou kolejnice, které by se daly měřit, a do projektu otevřeného jen pro čtení nejde uložit poznámka.

V projektu bez terénu položí průvodce vymyšlenou, mírně zvlněnou zem. Je tam, jen dokud průvodce běží, a součástí
projektu se nikdy nestane.

Projekt změní jen poznámka a poslední krok její kapitoly nabídne, že ji zase smaže, i s dalšími, které jste
s průvodcem uložili. Když smazat nejde, karta to řekne a nabídku ponechá. Skončíte-li průvodce dřív, nabízí to seznam
kapitol, dokud Builder nezavřete. **Měření** i **Poznámka** se na konci své kapitoly zase vypnou.

Kdo se dívá na plochu počítače, vidí dole ve 3D pohledu kapitolu a krok.

## Co dělá které tlačítko

V rukou vidíte oba ovladače. Popisek spojený s tlačítkem čárou říká, co tlačítko dělá. Popisky se ukazují
prvních 20 sekund v každém režimu, potom vždy, když ovladač zvednete a půl sekundy se na něj díváte, a trvale,
když je zapnete tlačítkem **X**. Dalším stisknutím **X** je skryjete, a to i během prvních 20 sekund. Stisknuté
tlačítko se rozsvítí a pohne.

![Oba ovladače při chůzi, u každého tlačítka popisek](../img/30-vr-labels.png)

Tabulka platí pro praváka. Pro leváka (viz [Pro každého](#pro-každého)) si ruce úlohy vymění: místo X platí A
a místo Y platí B. Jen tlačítko nabídky zůstává na levém ovladači.

| Ruka | Tlačítko | Kdy | Co dělá |
|---|---|---|---|
| Pravý ovladač | Spoušť | vždy | Stiskne tlačítko nebo klávesu na pultu, na kterou míří paprsek. |
| Pravý ovladač | Spoušť | při zapnutém **Měření** | Zadá bod měření. |
| Pravý ovladač | Spoušť | při zapnutém příkazu **Poznámka** | Umístí poznámku tam, kam míří paprsek. |
| Pravý ovladač | Páčka dopředu | při chůzi | Dopředu ukáže, kde budete stát; po puštění se tam přesunete. |
| Pravý ovladač | Páčka do strany | vždy | Do strany vás otočí. |
| Pravý ovladač | A | v kabině | Rozjede nebo zastaví vlak. |
| Oba ovladače | Boční tlačítko | u stolu | Drží a posouvá model. Obě najednou ho otáčejí a mění měřítko. |
| Levý ovladač | Y | vždy | Otevře nebo zavře panel. |
| Levý ovladač | Y, podržet | vždy | Asi po sekundě držení vás vrátí na dobré místo. |
| Levý ovladač | X | vždy | Ukáže nebo skryje popisky. |
| Levý ovladač | Tlačítko nabídky | vždy | Totéž, pokud ho brýle nepoužívají samy. |

Tlačítko nabídky dělá totéž co **Y**, stisknuté i podržené. Dokud míříte na místo přesunu, páčka vás neotáčí:
otáčí šipkou v cíli. Když brýle ovladač nevidí, jeho model zmizí a
panel to oznámí.

## Co potřebujete

- Brýle k počítači s **běhovým prostředím OpenXR**, tedy softwarem, který k brýlím patří nebo je součástí
  jejich aplikace pro počítač. Builder pracuje s každým běhovým prostředím, které dodržuje standard OpenXR, ať
  jsou brýle připojené kabelem, nebo přes Wi-Fi. V jeho nastavení ho zvolte jako aktivní běhové prostředí
  OpenXR v systému.
- Grafickou kartu, která zvládne vykreslit pohled dvakrát, pro každé oko zvlášť, asi 2 000 × 2 000 pixelů, s
  obnovovací frekvencí brýlí.

## Když VR nezačne

OpenXR se může spustit jen zároveň s aplikací a při běžném spuštění Builder brýle nehledá. Proto se po
stisknutí tlačítka **Vstoupit do VR…** spustí znovu. Když něco chybí, hlášení řekne co. Jeho tlačítko
**Připojit brýle…** vás provede vším ostatním krok za krokem a najde, co chybí
([Připojení brýlí](#připojení-brýlí)):

| Hlášení | Co udělat |
|---|---|
| *V tomto počítači není běhové prostředí OpenXR. …* | Nainstalujte software brýlí pro počítač a v jeho nastavení ho zvolte jako běhové prostředí OpenXR. Pak znovu klikněte na **Vstoupit do VR…**. |
| *Brýle pro VR se při spuštění aplikace neozvaly. …* | Připojte brýle, u bezdrátových spusťte přenos obrazu, nasaďte si je a klikněte na **Restartovat v režimu VR**. |
| *Nasaďte si brýle pro VR. Prohlídka začne, jakmile budou připravené.* | Nasaďte si brýle a probuďte je. Prohlídka začne sama. **Zrušit** v liště nad 3D pohledem čekání ukončí. |
| *Brýle neodpovídají. …* | Software brýlí ukončil spojení, například po vypadnutí kabelu, nebo se brýle neozvaly 30 sekund. Připojte je znovu. Když prohlídka nezačne, klikněte v téže liště na **Restartovat v režimu VR**. |

Projekt, který ještě nemá soubor, se po restartu neotevře: když se Builder zeptá, uložte ho.

V režimu VR můžete začít i rovnou. Ve složce `<checkout>` spusťte `tools\run_dev.ps1 -VR`. Spouštíte-li klienta
sami, uveďte `--xr-mode on` před oddělovač `--`, za kterým začínají vlastní parametry Builderu, a `--vr` za něj.
Builder se pak nemusí spouštět znovu, prohlídka ale sama nezačne: otevřete projekt a klikněte na **Vstoupit do VR…**.

## Panel

Panel je nad zápěstím volné ruky. Když otočíte její dlaň k obličeji, na chvíli ho uvidíte; stisknutím **Y** ho
otevřete natrvalo. Panel, který vidíte, zavře **Y** vždy, ať jste ho otevřeli jakkoli. Panel i paprsek na něm jsou
vidět i skrz zeď nebo svah. **Nechat tady** ho postaví do místnosti 1 m před vás, takže máte obě ruce volné;
**K zápěstí** ho vrátí. Má pět stránek:

- **Místo**: pás trati s oblouky, zastávkami a vlakem, režimy **Kabina**, **Čelo**, **Chůze** a **Stůl** a přehrávání
  jízdy. Namiřte na pás, stiskněte spoušť a případně táhněte: nahoře vidíte staničení a zastávky, mezi kterými místo
  leží. U zastávky nebo na jejím názvu se vybere přímo ona. **Jít sem** vás na vybrané místo přenese. V kabině se na něj přesune vlak, při
  chůzi se ocitnete vedle koleje, u stolu se posune model. **Seznam míst** nabízí začátek trasy, zastávky, mosty
  a jiné stavební objekty a kolejové konstrukce podle staničení; stisknutím místa se na něj přenesete.
  **Staničení…** otevře číselnou klávesnici, na které zadáte jiné místo, například 13,45, a potvrdíte ho tlačítkem
  **Přejít**.
- **Mapa**: [mapa a údaje o trati](04-viewport-and-navigation.md#mapa-a-údaje-o-trati) jako na ploše počítače. Namiřte na místo na mapě a stiskněte
  spoušť: při chůzi se ocitnete vedle koleje nebo na terénu, v kabině popojede vlak po své koleji a u stolu se posune
  model. Když v kabině namíříte mimo kolej vlaku, budete na tom místě stát. Tlačítka na mapě ji přibližují a
  oddalují, otáčejí s pohledem, po posunutí ji vrátí na vaše místo a otevřou výběr údajů. Při chůzi patří údaje
  nejbližšímu místu na koleji. Pod mapou je uveden původ snímků.
- **Nástroje**: **Měření**, **Poznámka** a měřítko modelu na stole.
- **Nastavení**: volby z oddílu [Pro každého](#pro-každého), dohled v místě, kde právě jste, nejbližší měřítko a
  okraj [modelu na stole](#model-na-stole) a doba vykreslování snímků za poslední sekundu,
  zvlášť pro grafickou kartu a pro procesor.
- **Nápověda**: slovní popis tlačítek v právě zapnutém režimu a znovu **Ukažte mi, jak na to** a **Spustit průvodce**.

**Vycentrovat** a **Opustit VR** jsou dole na každé stránce. Šedé tlačítko použít nelze; když na něj namíříte
paprsek, dozvíte se proč. Například **Kabina** a **Čelo** potřebují jízdu se soupravou načtenou na ploše počítače.

![Stránka Místo na panelu: pás trati s vybraným místem, režimy a přehrávání](../img/30-vr-panel.png)

![Stránka Mapa na panelu: mapa s vlakem a směrem pohledu a vedle ní údaje o trati](../img/30-vr-map.png)

## Jízda v kabině

**Kabina** vás posadí na místo strojvedoucího v čelním voze soupravy, s očima tam, kde má kamera pohledu z
kabiny na ploše počítače. Jedete s vozem: oblouky, převýšení i sklon vnímáte ve skutečné velikosti a okraje
pohledu ztmavnou, když vlak zrychluje nebo brzdí. Hlavou v kabině pohybujete volně. **Vycentrovat** vás vrátí
na místo strojvedoucího, čelem ve směru jízdy. Páčka vás otáčí na sedadle. Kabina se kolem
vás kreslí ve skutečné velikosti, s displejem řidiče a s ukazateli z [kapitoly 4](04-viewport-and-navigation.md#z-kabiny-3).

Pět kláves na pultu ovládáte paprskem: namiřte na klávesu, nad ní si přečtěte její název a stiskněte spoušť. Jsou to
reflektory, světlo v kabině, stěrače, roleta a jas displeje. Páka se pohybuje podle jízdy a pohnout s ní nelze.

**Čelo** vás veze 1,5 m před vlakem a mezi vámi a tratí nic není. Ostatní je stejné jako v kabině.

## Chůze podél trati

**Chůze** vás postaví na zem pod místem, kde právě jste; přecházíte-li z kabiny, vedle vlaku, 3,5 m od koleje.

Chcete-li se přesunout, zatlačte páčku dopředu a držte ji. Od ovladače se vykreslí oblouk a kroužek na jeho
konci ukáže, kde budete stát. Natočením páčky otáčíte šipku na kroužku: tím směrem se budete dívat. Když páčku
pustíte, jste na místě; pohled přitom na desetinu sekundy ztmavne.

![Oblouk, kroužek v místě, kde budete stát, a šipka, která ukazuje, kam se budete dívat](../img/30-vr-move.png)

Stát můžete na terénu, na tělese trati, na stavebním objektu, například na mostovce, nebo na nástupišti.
Červený kroužek označuje místo, kde stát nelze, a popisek řekne proč: **Příliš strmé místo** (sklon přes 30°),
**Tady se stát nedá** (stěna, střecha, vlak) nebo **Příliš daleko: miřte blíž**.

## Model na stole

**Stůl** postaví scénu před vás na stůl jako model v měřítku 1:500. Stůl stojí 0,6 m před vámi a jeho deska je
ve výšce pasu, 0,9 m nad podlahou. Uprostřed stolu je místo, kde jste stáli, nebo střed pohledu z plochy
počítače, pokud jste přišli odtud. U velké scény zůstane obraz chvíli černý, než je model připravený. Vaše velikost se nemění: stůl můžete obejít a naklonit se nad něj.

- **Posun modelu**: držte jedno boční tlačítko a pohněte rukou. Model se posouvá s ní, jako byste ho tlačili
  po stole.
- **Měřítko a otočení**: držte obě boční tlačítka. Oddálením rukou model zvětšíte, přiblížením zmenšíte,
  krouživým pohybem rukou kolem sebe ho otočíte. Středem změny je bod mezi vašima rukama. Měřítko lze měnit od
  1:10 do 1:20 000; tlačítka **1:10** až **1:5 000** na stránce **Nástroje** je nastaví přímo. V měřítku 1:10 a
  1:20 rozeznáte jednotlivé pražce a upevnění. Terén nebo kolej uprostřed stolu zůstává ve výšce jeho desky, i
  když model posouváte.
- **Nejbližší měřítko** si zvolíte sami: 1:10, 1:20, 1:50 nebo 1:100, na stránce **Nastavení** panelu nebo na
  ploše počítače. Vzdálenější zvolte, pokud se vám model nechtěně příliš zvětšuje. Tlačítka bližších měřítek pak
  zšednou.
- Model zůstává vodorovný: otáčí se jen kolem svislé osy.
- **Model končí na hraně stolu**: řez vede rovně terénem, kolejí i vším, co tam stojí, a na jeho bocích je vidět
  zemina a štěrk. Odříznuté části nevrhají stín a nelze na ně ukázat. Název se zobrazí celý, nebo vůbec. Kde je
  terén nízko, stojí níž i stůl, takže model leží na něm. Když vypnete **Ukončit model přesně na hraně stolu** (na
  panelu **Řez na hraně stolu: vypnutý**), pokračuje krajina po celých dlaždicích i kolem stolu. Slunce se otáčí s modelem, takže stíny padají jako ve scéně.
- Dokud je model na stole, 3D pohled na ploše počítače nepřijímá kliknutí, takže v něm nikdo nic omylem nenakreslí ani
  neposune. Půdorys, podélný profil a panely fungují jako obvykle.
- **Vycentrovat** postaví stůl znovu před vás, ať jste v místnosti kdekoli.

**Kabina** nebo **Chůze** vás od stolu vrátí do skutečného měřítka; **Chůze** vás postaví na zem v místě,
které bylo uprostřed stolu.

## Měření

Na stránce **Nástroje** panelu stiskněte **Měření**, pak namiřte na místo a stiskněte spoušť: to je bod A.
Namiřte na druhé místo a stiskněte spoušť znovu: to je bod B. Oba body mají malou značku a spojuje je čára.
Panel ukazuje na milimetry vzdálenost z A do B, její vodorovnou délku a výškový rozdíl z A do B (záporný, když
je B níž). Třetím stisknutím začnete nové měření od nového bodu A, tlačítkem **Vymazat** měření smažete. Měřit
lze v kabině, při chůzi i u stolu; body zůstávají na svém místě ve scéně, i když se pohybujete. Dalším
stisknutím **Měření** nástroj vypnete; výsledek zůstane, dokud nestisknete **Vymazat** nebo neopustíte VR.

## Poznámky

Poznámkou označíte přímo na místě něco, na co se má někdo podívat. V projektu z ní vznikne připomínka k
revizi, stejná, jakou vytvoří **Přidat připomínku** na ploše počítače (viz [Připomínky k
revizi](27-review-topics.md)). Je tedy v seznamu připomínek a zapíše se i do souboru BCF jako každá jiná.

1. Na stránce **Nástroje** panelu stiskněte **Poznámka**. Zapnutá může být jen poznámka, nebo měření: jedno
   vypne druhé.
2. Namiřte na danou věc, například na stožár, a stiskněte spoušť. Tam, kde na ni paprsek dopadl, se objeví
   červený špendlík a panel ukáže stránku poznámky. Builder si v tu chvíli zapamatuje, na co jste namířili,
   polohu špendlíku, polohu a směr vaší hlavy a obraz levého oka.
3. Na stránce zvolte **Problém**, **Komentář** nebo **Dotaz** a jeden z krátkých textů: **Ověřit volný
   prostor**, **Ověřit polohu**, **Ověřit výšku**, **Tady něco chybí**, **Kolize s jiným prvkem**, **Tohle
   nevypadá dobře** nebo **Na později**. Delší text dopište potom na ploše počítače.
4. Stiskněte **Uložit**. Nejdřív se odešle obraz, potom vznikne připomínka. Název se složí z druhu, textu a
   označené věci; stojí-li u koleje, i s jejím staničením, například „Problém: Ověřit volný prostor, Trakční
   vedení v km 4,250“. Pohled připomínky odpovídá poloze vaší hlavy ve chvíli, kdy jste stiskli spoušť, i když
   jste se mezitím pohnuli. Jejím obrázkem je obraz levého oka, nejvýš 1 920 pixelů široký. Jako autor se
   uvede **Vaše jméno**, uložené na ploše počítače.

**Zrušit** odstraní špendlík a nic nevytvoří. Když se obraz nebo připomínku nepodaří vytvořit, špendlík zmizí,
stránka řekne proč a v projektu nic nezůstane; **Zavřít** stránku skryje. Poznámka na terénu nebo v okolí
trati vytvoří připomínku bez připojeného objektu; špendlík se přesto zachová. Nástroj zůstane po každé
poznámce zapnutý pro další.

Každá připomínka projektu má ve VR značku, barevnou kouli na tyčce: červenou pro problém, modrou pro komentář,
žlutou pro dotaz a šedou pro jiný druh. Nad značkou je název připomínky. Značka stojí na místě špendlíku, a
pokud ho připomínka nemá, u jejího prvního objektu; bez obojího se neukáže. Změna na ploše počítače, vrácení
kroku i import souboru BCF se na značkách projeví hned. U stolu si špendlíky i značky zachovají svou velikost
v místnosti. Špendlík se ukládá jen do projektu, protože formát BCF pro něj nemá místo.

## Pro každého

Tyto volby jsou na uvítacím panelu, na stránce **Nastavení** panelu a na ploše počítače v okně **Nastavení** na
stránce **VR**. Zůstanou uložené pro příště.

- **Ruka s paprskem**: pravá, nebo levá. Druhá ruka drží panel.
- **Poloha**: vestoje, nebo vsedě. Vsedě se oči zvednou do výšky stojícího člověka, takže můžete pracovat ze
  židle. Až si sednete, stiskněte **Vycentrovat**.
- **Otáčení** (na ploše počítače **Otáčení páčkou**): po 15°, 30° nebo 45°, nebo plynule o 90° za sekundu,
  dokud páčku držíte do strany. Výchozí je otáčení po 30°; plynulé může být někomu nepříjemné.
- **Ztmavení okrajů**: při rozjezdu a brzdění okraje pohledu ztmavnou, a to tím víc, čím prudší je změna
  rychlosti. Při stálé rychlosti a v klidu neztmavne nic. Ve výchozím stavu je zapnuté.
- **Text** (na ploše počítače **Velikost textu**): běžný, velký nebo velmi velký, pro panel, popisky tlačítek
  a popisek oblouku.
- **Popisky tlačítek**: zpočátku, nebo vždy.
- **Dohled**: na panelu blízký, střední nebo daleký, zvlášť pro kabinu, chůzi a stůl; mění se ten pro místo, kde
  právě jste. Kratší dohled počítači ulehčí. V [nastavení](04-viewport-and-navigation.md#dohled) na ploše počítače
  lze zadat libovolnou vzdálenost.

Na ploše počítače lze navíc zvolit, zda se použijí vlastní modely ovladačů, pokud je brýle nabízejí. Builder
pohledem nikdy sám neotáčí: otáčí jím jen vaše hlava a páčka.

## Na ploše počítače

3D pohled na ploše počítače ukazuje, co vidí vaše levé oko, takže ten, kdo sedí u počítače, může sledovat
totéž. Na ploše počítače lze mezitím otevřít výkresy, pohled v brýlích běží dál. V liště nad 3D pohledem jsou
**Vycentrovat** a **Opustit VR**, takže vás pomocník může vrátit na dobré místo nebo VR ukončit. Vzhled se
přepne na vzhled pro VR, který zachovává čáry a hrany technického vzhledu, krajinu kolem trati kreslí jako
[prezentační vzhled](28-presentation-and-output.md#okolí-trati), jen úsporněji, a drží obnovovací frekvenci
brýlí. Po opuštění VR jsou kamera na ploše, její pohled i váš vzhled stejné jako předtím.

## Obnovovací frekvence

Builder je stavěný na 90 snímků za sekundu. Při vstupu do VR požádá běhové prostředí OpenXR o 90 Hz, pokud
prostředí 90 Hz uvádí mezi frekvencemi, které brýle zvládnou, a frekvenci, kterou dostal, vypíše do konzole,
například `XrSession: refresh rate 90.0 Hz; asked for 90.0 Hz: yes; listed [72.0, 90.0]`.

Některá prostředí žádné frekvence neuvádějí nebo aplikaci volbu nedovolí. Konzole pak hlásí, že frekvence je
nastavením prostředí: nastavte brýle na 90 Hz v nastavení běhového prostředí, ještě než Builder spustíte. Brýle,
které 90 Hz nezvládnou, si ponechají svou frekvenci.

## Záznam doby vykreslování snímků

VR je příjemná, jen když je každý snímek hotový včas. Builder proto u každého snímku zaznamenává čas grafické
karty, čas vykreslovacího a hlavního vlákna, čas mezi snímky, počet volání vykreslení, počet primitiv,
obsazenou videopaměť a čas načítání: kolik hlavního vlákna zabralo načítání terénu, okolí a trati kolem vás.
Na konci zaznamenané trasy zapíše soubor `xr_timing\<trasa>-<datum>-<čas>.json` vedle souboru `settings.cfg`.
Soubor uvádí u každé veličiny medián (p50), p90, p99 a maximum, počet snímků, počet snímků delších než 22,2 ms
(dvě obnovení při 90 Hz) a počet snímků nad rozpočtem, spolu s přepínači vzhledu, velikostí obrazu pro každé
oko, obnovovací frekvencí brýlí a verzí sestavení. V brýlích ukazuje poslední sekundu stránka **Nastavení**
panelu.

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

Pro vývoj nahradí parametr `--xr-mock` mezi vlastními parametry Builderu (za `--`) prostředí OpenXR
simulovanými brýlemi: hlásí dvě oči o 2 064 × 2 208 pixelech a běžící relaci, takže tlačítko **Vstoupit do VR…** funguje a
plocha počítače ukazuje levé oko tak, jak by je dostaly brýle. Nepotřebuje žádné běhové prostředí OpenXR.

```powershell
tools\godot\Godot_v4.7.2-stable_win64.exe --path client -- --xr-mock
```

---

Předchozí: [Vykreslování v Blenderu](29-offline-rendering.md) · [Obsah](index.md) · Další: [Zdvoukolejnění
úseku trati](31-doubling-a-section.md)
