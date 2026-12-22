# 19. Objekty

[Obsah](index.md) · [English](../en/19-structures.md)

Objekt stojí na koleji návrhu v úseku staničení: most, tunel, propustek nebo opěrná zeď. Sestaví se z rodiny,
která dává jeho tvar a výchozí hodnoty. Most nebo tunel odebere ve svém úseku zemní práce z koridoru, zeď nahradí
svah na jedné straně svislou stěnou a propustek vede pod násypem. Objekty sledují každou úpravu svého návrhu.

## Umístění objektu

1. Vyberte návrh na panelu Layers (viz [Úprava trasy](12-editing-an-alignment.md)). Má-li projekt jediný
   návrh, použije se ten.
2. Na kartě **Construct** ve skupině Structures stiskněte **Structure…** (objekt). Nabídka uvede rodiny, které
   slouží druhu dopravy návrhu, každou s druhem objektu, například *Bridge — bridge_beam_spans_max30*.
3. Zvolte rodinu. Stavový řádek se zeptá na začátek: klikněte ve 3D pohledu na kolej tam, kde objekt začíná.
   Staničení se přichytí na celé metry a ukáže je žlutá značka.
4. Pohybujte ukazatelem po koleji. Průsvitný náhled ukazuje objekt, jak jej backend rozvrhne mezi začátkem a
   ukazatelem: mostovku a pilíře, tubus tunelu, propustek nebo zeď. Má-li rozvržení varování, náhled zoranžoví.
   Kde rodina úsek přijmout nemůže, například když je kratší než obě opěry, náhled zmizí.
5. Klikněte na konec. Objekt se umístí jako jedna změna, kterou Ctrl+Z vrátí.

Klávesou **Esc** nebo dalším stiskem **Structure…** skončíte, aniž cokoli umístíte. Když backend umístění
odmítne, začátek zůstane a stavový řádek řekne proč.

### Parametry rodiny

Dokud nástroj běží, karta **Structure** vedle panelu Layers uvádí parametry zvolené rodiny: pole pro každý,
s jednotkou, s rozsahem v popisku a na začátku s hodnotou rodiny. Hodnotu změňte před kliknutími nebo mezi
nimi: náhled ji ukáže při dalším pohybu ukazatele a umístění ponese každou hodnotu, která se od hodnoty rodiny
liší. Hodnota mimo rozsah se nepřijme; pole si ponechá poslední platnou.

**Side** (strana) zdi je seznam. Začíná na **From the click** (podle kliknutí): zeď stane na té straně koleje,
na kterou padne první kliknutí, vlevo nebo vpravo ve směru koleje. Volbou **Left** nebo **Right** ji tam
umístíte, ať kliknete kamkoli.

![Karta Structure pod panelem Layers s parametry rodiny noise_wall_3m, strana nastavená na From the click](../img/19-parameters.png)

## Ukázkové rodiny

Builder obsahuje dvanáct ukázkových rodin. Jejich hodnoty jsou zaokrouhlená čísla vymyšlená pro tyto soubory,
nepocházejí z žádné normy: než se na rozvržení spolehnete, importujte vlastní rodiny.

| Rodina | Druh | Co to je |
|---|---|---|
| `bridge_beam_spans_max30` | most | stejná pole nejvýš 30 m na pilířích, s opěrou 10 m na každém konci |
| `bridge_frame_single_span` | most | jedno pole nejvýš 20 m mezi dvěma opěrami, bez pilířů |
| `tunnel_single_track`, `tunnel_double_track` | tunel | tubus s portálem na každém konci a krytím, které nad vrcholem klenby potřebuje |
| `tunnel_single_track_lined` | tunel | jednokolejný tubus s ostěním tlustým 0,5 m vně jeho líce |
| `culvert_box_2x2`, `culvert_pipe_1_2` | propustek | rám nebo trouba pod násypem, až za jeho paty |
| `retaining_wall_l` | zeď | svislá stěna na levé straně místo svahu |
| `noise_wall_3m` | zeď | panely vysoké 3 m na sloupcích po 4 m, 4 m od osy koleje |
| `cut_and_cover_box` | tunel | obdélníkový rám postavený v otevřené jámě a znovu zasypaný, s portály |
| `underpass_box_single_track` | propustek | rám pod kolejí pro cestu, 4 m široký a 3 m vysoký |
| `underpass_box_road` | propustek | širší rám pod kolejí pro silnici, 8 m široký a 4,5 m vysoký |

## Co objekt dělá

- **Most** má na každém konci opěru a mezi nimi stejná pole, co nejméně, kolik dovolí jeho největší pole.
  Každý pilíř stojí na základu pod terénem. Mezi opěrami nemá koridor zářez ani násyp: příčné řezy tam jsou
  označeny jako *objekt* a kubatury je vynechají. Opěry své zemní práce ponechají.
- **Tunel** má na každém konci portál a mezi nimi žádné zemní práce. Kde je terén nad vrcholem klenby níž, než
  kolik krytí rodina potřebuje, rozvržení varuje se staničením toho úseku.
- **Propustek** zemní práce ponechá. Kříží kolej ve svém počátečním staničení, natočený o své zkosení, a sahá
  až za paty násypu. K nalezení pat potřebuje sestavený koridor.
- **Zeď** nahradí svah na své straně svislou stěnou od hrany pláně k terénu, s převýšením nad ním. Kubatury
  počítají s příčným řezem se zdí. I zeď potřebuje sestavený koridor.

- **Protihluková stěna** stojí vedle koleje ve své vzdálenosti od osy, na terénu koridoru v tom místě (na
  koruně násypového svahu nebo na boku zářezu), se sloupky ve stejných roztečích přes celý úsek. Zemní práce
  ponechá.
- **Portály tunelu**: ukázkové tunely a hloubený rám mají na každém konci čelní zeď, která rámuje otvor, se
  dvěma křídly rozevřenými zpět do svahu. Rodina bez hodnot čelní zdi má prosté konce.
- **Ostění tunelu**: profil raženého tunelu je líc jeho ostění. Rodina, která udává `lining_thickness_m`, má
  ostění této tloušťky vně líce: 3D pohled, půdorys, export IFC i příčný řez je ukazují s tloušťkou a výkaz
  výměr uvádí jeho objem jako `structure.tunnel.lining`. Bez ní je ostění jen svým lícem.
- **Hloubený tunel** (cut-and-cover) je tunel s obdélníkovým vnitřkem: stěnami, stropem a dnem. Kontrola
  krytí počítá s horním lícem stropu. Jeho rozvržení uvádí **zásyp**, objem zeminy vrácené nad strop až
  k terénu, který výkaz výměr uvádí jako `structure.tunnel.backfill`.
- **Podchod** je propustek s vnitřkem, kterým lze projít nebo projet: mostovkovou deskou pod kolejí, dvěma
  stěnami, dnem a čtyřmi křídly. Kříží kolej ve svém počátečním staničení, jako propustek, se stejnými
  kontrolami, a dno jeho otvoru leží pod temenem kolejnice o svou hloubku pláně, desku a světlou výšku.

Po umístění jsou kubatury koridoru zastaralé, dokud se koridor znovu nesestaví. Nové sestavení přepočítá jen
úsek objektu.

## V profilu a v pásech

Profil návrhu kreslí spodní líc mostovky každého mostu jako čáru, jeho pilíře jako svislé čáry dolů k základům,
vrchol klenby tunelu a horní hranu zdi. Uvnitř mostu nebo tunelu nejsou zářez a násyp vyšrafovány a odečet
ukazuje *Cut —* a *Fill —*. Pás **Structures** (objekty) pod profilem ukazuje každý objekt jako pruh přes jeho
úsek, s druhem objektu (viz [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)).

## V příčném řezu

Ve staničení, kde stojí objekt, nakreslí panel příčného řezu části, které řez protíná, vyplněné podle
materiálu: mostovku mostu a u pilíře i pilíř, strop, dno a stěny hloubeného tunelu se zásypem nad ním, zeď,
troubu propustku proříznutou podél její osy. U portálu tunelu řez protne čelní zeď s vynechaným otvorem a její
křídla, i tam, kde sahají za vlastní úsek tunelu. Ostění s tloušťkou je nakresleno jako vyplněný prstenec kolem
koleje; ostění bez ní obklopuje kolej jako silný obrys, takže kolej je v něm vidět. Na mostě řez ukazuje kolej
na mostovce: kolejnice, pražce a štěrkové lože stojící na horním líci mostovky, bez pláně a zemních prací,
které řez má jinde. Most nebo tunel na koleji vedle návrhu, například mostovka sousední koleje, je proříznut
a vyplněn také, se svým názvem. Legenda v levém dolním rohu panelu uvádí každý objekt a jeho materiály.
Klepnutí na část nebo blízko obrysu ostění vybere objekt, stejně jako klepnutí ve 3D pohledu.

Na výkresovém listu je část, která je na papíře tenčí než mez stylu výkresu (v ukázkových stylech 1 mm),
vyplněna plně barvou svého pera místo šrafování, jak se tenké řezy obvykle kreslí: protihluková stěna tlustá
0,2 m je v měřítku 1:500 plný pás a v 1:50 je šrafovaná. Legenda ukazuje plnou výplň s názvem části. List
s příčnými řezy kreslí kolej na mostovce stejně jako panel, bez pláně a zemních prací.

## V Inspectoru

Je-li vybrán návrh, Inspector uvede jeho objekty v oddílu **Structures**: druh a rodinu, pak úsek v metrech.
**Delete** (smazat) objekt odstraní jako jednu změnu, kterou Ctrl+Z vrátí.

**Edit** (upravit) otevře objekt nad seznamem: jeho rodinu, počáteční a koncové staničení a parametry, jak je
ukazuje nástroj. Každá změna se ukáže jako náhled ve 3D pohledu. Staničení se přichytí na celé metry, jako při
umísťování. **Apply** (použít) objekt změní jako jednu změnu, kterou Ctrl+Z vrátí, a jeho kontroly proběhnou
znovu; změna, kterou backend odmítne, nechá formulář otevřený s důvodem. **Cancel** nebo **Esc** jej ponechá,
jak byl.

![Úprava protihlukové stěny v Inspectoru, její konec posunutý o 20 m dál, a náhled úpravy modře přes stěnu](../img/19-edit.png)

## Import rodiny

Nabídka rodin příkazu **Structure…** končí položkou **Import family…** (importovat rodinu). Zvolte soubor
rodiny (`.yaml`, schéma `coypu/structure/1`): Builder jej zkontroluje stejně jako ukázkové rodiny a uloží jeho
text do projektu. Nabídka jej pak uvede v oddílu **Imported** (importované) a umísťuje se jako každá jiná
rodina. Soubor, který nelze použít, se odmítne s důvodem ve stavovém řádku. Druhý import téhož souboru nic
nepřidá a Ctrl+Z import vrátí.

## Když se návrh změní

Objekt sleduje svůj návrh. Když táhnete PI před mostem, úsek mostu se posune se staničením koleje pod ním, ve
stejné změně, kterou jedno Ctrl+Z vrátí. Jeho pilíře se rozvrhnou znovu na nové koleji a příští sestavení
koridoru přepočítá starý i nový úsek.

Úprava objekt nikdy nesmaže:

- Když úprava posune jeho úsek mimo kolej, objekt zůstane a dostane poznámku *Its range left the track* (jeho
  úsek opustil kolej). Nekreslí se a nemění zemní práce, dokud jej další úprava nevrátí na kolej.
- Když se jeho návrh smaže, objekt zůstane s poznámkou *Its track was deleted* (jeho kolej byla smazána).
  Vrácení smazání jej obnoví, jak byl.

## V souboru projektu

Projekt uchovává text každé rodiny, kterou jeho objekty používají, takže se otevře i na jiném počítači bez
souborů rodin. Objekt může také odkazovat na importovaný model; dokud import modelů není k dispozici, takové
umístění se odmítne.

---

Předchozí: [Knihovna a umísťování objektů](18-library-and-placement.md) · [Obsah](index.md) · Další: [Systémy podle
pravidla](20-systems.md)
