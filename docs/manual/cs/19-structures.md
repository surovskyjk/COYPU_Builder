# 19. Stavební objekty

[Obsah](index.md) · [English](../en/19-structures.md)

Stavební objekt je most, tunel, propustek nebo zeď na trase návrhu v určitém úseku staničení. Vzniká z rodiny,
která určuje jeho tvar a výchozí hodnoty. Most nebo tunel odebere ve svém úseku zemní práce z koridoru, zeď
nahradí svah na jedné straně svislou stěnou a propustek vede pod násypem. Objekty sledují každou úpravu svého
návrhu.

## Umístění objektu

1. Vyberte návrh v panelu **Vrstvy** (Layers) (viz [Úprava trasy](12-editing-an-alignment.md)). Má-li projekt jediný
   návrh, použije se ten.
2. Na kartě **Návrh** (Construct) ve skupině **Stavební objekty** stiskněte **Stavební objekt…**. Nabídka uvede
   rodiny určené pro druh dopravy návrhu, každou s druhem objektu, například *Bridge — bridge_beam_spans_max30*.
3. Zvolte rodinu. Stavový řádek se zeptá na začátek: klikněte ve 3D pohledu na kolej tam, kde objekt začíná.
   Staničení se přichytí na celé metry a ukáže je žlutá značka.
4. Pohybujte ukazatelem po koleji. Průsvitný náhled ukazuje, jak backend objekt mezi začátkem a ukazatelem
   rozvrhne: mostovku a pilíře, tubus tunelu, propustek nebo zeď. Je-li k rozvržení varování, náhled zoranžoví.
   Kde rodinu použít nelze, například když je úsek kratší než obě opěry, náhled zmizí.
5. Klikněte na konec. Objekt se umístí jako jedna změna, kterou `Ctrl+Z` vrátí.

Klávesou `Esc` nebo dalším stisknutím **Stavební objekt…** skončíte, aniž cokoli umístíte. Když backend umístění
odmítne, zvolený začátek zůstane a stavový řádek uvede důvod.

### Parametry rodiny

Dokud nástroj běží, karta **Stavební objekt** vedle panelu **Vrstvy** uvádí parametry zvolené
rodiny: pro každý pole s jednotkou, s rozsahem v nápovědě a s výchozí hodnotou rodiny. Hodnotu můžete změnit
před klikáním nebo mezi kliknutími: náhled ji ukáže při dalším pohybu ukazatele a s objektem se uloží každá
hodnota, která se od hodnoty rodiny liší. Hodnota mimo rozsah se nepřijme; pole si ponechá poslední platnou.

**Strana** zdi je seznam. Výchozí volba je **Podle kliknutí**: zeď bude na té straně koleje, na kterou padne
první kliknutí, vlevo nebo vpravo ve směru koleje. Volbou **Vlevo** nebo **Vpravo** určíte stranu bez ohledu na
to, kam kliknete.

![Karta Stavební objekt pod panelem Vrstvy s parametry rodiny noise_wall_3m, strana nastavená na Podle kliknutí](../img/19-parameters.png)

## Ukázkové rodiny

Builder obsahuje dvanáct ukázkových rodin. Jejich hodnoty jsou zaokrouhlená, pro ukázku vymyšlená čísla, která
nepocházejí z žádné normy: než se na rozvržení spolehnete, importujte vlastní rodiny.

| Rodina | Druh | Co to je |
|---|---|---|
| `bridge_beam_spans_max30` | most | stejná pole nejvýš 30 m na pilířích, s opěrou 10 m na každém konci |
| `bridge_frame_single_span` | most | jedno pole nejvýš 20 m mezi dvěma opěrami, bez pilířů |
| `tunnel_single_track`, `tunnel_double_track` | tunel | tubus s portálem na každém konci a s požadovaným krytím nad vrcholem klenby |
| `tunnel_single_track_lined` | tunel | jednokolejný tubus s ostěním tlustým 0,5 m vně jeho líce |
| `culvert_box_2x2`, `culvert_pipe_1_2` | propustek | rám nebo trouba pod násypem, s přesahem za paty svahů |
| `retaining_wall_l` | zeď | svislá stěna na levé straně místo svahu |
| `noise_wall_3m` | zeď | panely vysoké 3 m na sloupcích po 4 m, 4 m od osy koleje |
| `cut_and_cover_box` | tunel | obdélníkový rám postavený v otevřené jámě a znovu zasypaný, s portály |
| `underpass_box_single_track` | propustek | rám pod kolejí pro cestu, 4 m široký a 3 m vysoký |
| `underpass_box_road` | propustek | širší rám pod kolejí pro silnici, 8 m široký a 4,5 m vysoký |

## Co objekt dělá

- **Most** má na každém konci opěru a mezi nimi stejně dlouhá pole, co nejméně polí podle největšího dovoleného
  rozpětí. Každý pilíř stojí na základu pod terénem. Mezi opěrami nemá koridor zářez ani násyp: příčné řezy tam
  jsou označeny jako *objekt* a do kubatur se nezapočítají. U opěr zemní práce zůstávají.
- **Tunel** má na každém konci portál a mezi nimi nejsou žádné zemní práce. Kde je nad vrcholem klenby menší
  krytí, než rodina požaduje, objeví se varování se staničením daného úseku.
- U propustku (**Propustek**) zemní práce zůstávají. Kříží kolej ve svém počátečním staničení pod zadanou
  šikmostí a sahá až za paty násypu. K určení pat je potřeba sestavený koridor.
- **Zeď** nahradí svah na své straně svislou stěnou od hrany pláně k terénu, s přesahem nad terén. Kubatury
  počítají s příčným řezem se zdí. I pro zeď je potřeba sestavený koridor.

- **Protihluková stěna** stojí vedle koleje v dané vzdálenosti od osy na povrchu koridoru v tom místě (na svahu
  násypu nebo zářezu), se sloupky ve stejných roztečích po celém úseku. Zemní práce nemění.
- **Portály tunelu**: ukázkové tunely a hloubený rám mají na každém konci čelní zeď kolem otvoru se dvěma křídly
  rozevřenými do svahu. Rodina bez hodnot čelní zdi má tubus zakončený bez ní.
- **Ostění tunelu**: profil raženého tunelu je vnitřní líc jeho ostění. Rodina, která udává
  `lining_thickness_m`, má ostění této tloušťky vně líce: 3D pohled, půdorys, export IFC i příčný řez je ukazují
  s tloušťkou a výkaz výměr uvádí jeho objem jako `structure.tunnel.lining`. Bez ní se ukazuje jen vnitřní líc
  ostění.
- **Hloubený tunel** je tunel obdélníkového průřezu se stěnami, stropem a dnem. Kontrola krytí počítá s horním
  lícem stropu. Zvlášť se u něj uvádí **zásyp**, objem zeminy nasypané zpět nad strop až k terénu, který výkaz
  výměr uvádí jako `structure.tunnel.backfill`.
- **Podchod** je propustek, kterým lze projít nebo projet: má desku pod kolejí, dvě stěny, dno a čtyři křídla.
  Kříží kolej ve svém počátečním staničení, jako propustek, se stejnými kontrolami, a jeho dno leží pod temenem
  kolejnice o součet hloubky pláně, tloušťky desky a světlé výšky.

Po umístění jsou kubatury koridoru zastaralé, dokud se koridor znovu nesestaví. Při novém sestavení se přepočítá
jen úsek objektu.

## V podélném profilu a v pásech

Podélný profil návrhu ukazuje spodní líc mostovky každého mostu jako čáru, jeho pilíře jako svislé čáry k
základům, vrchol klenby tunelu a horní hranu zdi. Uvnitř mostu nebo tunelu nejsou zářez a násyp vyšrafovány a
údaje u kurzoru ukazují *Výkop —* a *Násyp —*. Pás **Stavební objekty** pod profilem ukazuje každý objekt jako
pruh přes jeho úsek, s druhem objektu (viz [Editor podélného profilu a půdorysný
pohled](15-profile-and-plan-view.md)).

## V příčném řezu

Ve staničení, kde stojí objekt, nakreslí panel **Příčný řez** (Cross-section) díly, které řez protíná, vyplněné
podle materiálu: mostovku mostu a v místě pilíře i pilíř, strop, dno a stěny hloubeného tunelu se zásypem nad
ním, zeď, troubu propustku v podélném řezu. U portálu tunelu řez protne čelní zeď s otvorem a její křídla, i
tam, kde sahají za vlastní úsek tunelu. Ostění s tloušťkou je nakresleno jako vyplněný prstenec kolem koleje;
ostění bez tloušťky je nakresleno jako silný obrys kolem koleje. Na mostě řez ukazuje kolej na mostovce:
kolejnice, pražce a kolejové lože na horním líci mostovky, bez pláně a zemních prací. Most nebo tunel na koleji
vedle návrhu, například mostovka sousední koleje, se v řezu ukáže také, i se svým názvem. Legenda v levém dolním
rohu panelu uvádí každý objekt a jeho materiály. Kliknutím na díl nebo do blízkosti obrysu ostění objekt
vyberete, stejně jako ve 3D pohledu.

Na výkresovém listu se díl, který je na papíře tenčí než mez ve stylu kresby (v ukázkových stylech 1 mm), místo
šrafování vyplní plnou barvou, jak je u tenkých řezů obvyklé: protihluková stěna tlustá 0,2 m je v měřítku 1:500
plný pás a v 1:50 je šrafovaná. Legenda ukazuje plnou výplň s názvem dílu. Na listu s příčnými řezy je kolej na
mostovce nakreslena stejně jako v panelu, bez pláně a zemních prací.

## V Inspektoru

Je-li vybrán návrh, Inspektor uvede jeho objekty v oddílu **Stavební objekty**: druh a rodinu, pak úsek v metrech.
**Smazat** objekt odstraní jako jednu změnu, kterou `Ctrl+Z` vrátí.

**Upravit** otevře objekt nad seznamem: jeho rodinu, počáteční a koncové staničení a parametry, stejně jako při
umísťování. Každá změna se ukáže jako náhled ve 3D pohledu. Staničení se přichytí na celé metry, jako při
umísťování. **Použít** objekt změní jako jednu změnu, kterou `Ctrl+Z` vrátí, a znovu se zkontroluje. Odmítne-li
backend změnu, zůstane formulář otevřený a uvede důvod. **Zrušit** nebo `Esc` ponechá objekt beze změny.

![Úprava protihlukové stěny v Inspektoru, její konec posunutý o 20 m dál, a náhled úpravy modře přes stěnu](../img/19-edit.png)

## Import rodiny

Nabídka rodin příkazu **Stavební objekt…** končí položkou **Importovat rodinu…**. Zvolte soubor rodiny (`.yaml`,
schéma `coypu/structure/1`): Builder jej zkontroluje stejně jako ukázkové rodiny a uloží jeho text do projektu.
Nabídka rodinu pak uvede v oddílu **Importováno** a umísťuje se jako každá jiná. Soubor, který nelze použít,
Builder odmítne a důvod uvede ve stavovém řádku. Opakovaný import téhož souboru nic nepřidá a `Ctrl+Z` import
vrátí.

## Když se návrh změní

Objekt sleduje svůj návrh. Když táhnete PI před mostem, úsek mostu se posune se staničením koleje pod ním v téže
změně, kterou jedno `Ctrl+Z` vrátí. Jeho pilíře se rozvrhnou znovu na nové koleji a příští sestavení koridoru
přepočítá starý i nový úsek.

Úpravou návrhu se objekt nikdy nesmaže:

- Když se jeho úsek po úpravě ocitne mimo kolej, objekt zůstane a dostane poznámku *Jeho úsek už na koleji
  neleží: ukáže se, až ho přesunete zpět na kolej.* Nekreslí se a nemění zemní práce, dokud jej další úprava
  nevrátí na kolej.
- Když se jeho návrh smaže, objekt zůstane s poznámkou *Jeho kolej byla smazána: zůstává v projektu, ale
  neukazuje se.* Vrátíte-li smazání příkazem Zpět, objekt se obnoví.

## V souboru projektu

Projekt uchovává text každé rodiny, kterou jeho objekty používají, takže se otevře i na jiném počítači bez
souborů rodin.

---

Předchozí: [Knihovna a umísťování objektů](18-library-and-placement.md) · [Obsah](index.md) · Další: [Systémy podle
pravidla](20-systems.md)
