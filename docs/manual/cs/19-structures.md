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

## Ukázkové rodiny

Builder obsahuje sedm ukázkových rodin. Jejich hodnoty jsou zaokrouhlená čísla vymyšlená pro tyto soubory,
nepocházejí z žádné normy: než se na rozvržení spolehnete, importujte vlastní rodiny.

| Rodina | Druh | Co to je |
|---|---|---|
| `bridge_beam_spans_max30` | most | stejná pole nejvýš 30 m na pilířích, s opěrou 10 m na každém konci |
| `bridge_frame_single_span` | most | jedno pole nejvýš 20 m mezi dvěma opěrami, bez pilířů |
| `tunnel_single_track`, `tunnel_double_track` | tunel | tubus s portálem na každém konci a krytím, které nad vrcholem klenby potřebuje |
| `culvert_box_2x2`, `culvert_pipe_1_2` | propustek | rám nebo trouba pod násypem, až za jeho paty |
| `retaining_wall_l` | zeď | svislá stěna na levé straně místo svahu |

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

Po umístění jsou kubatury koridoru zastaralé, dokud se koridor znovu nesestaví. Nové sestavení přepočítá jen
úsek objektu.

## V profilu a v pásech

Profil návrhu kreslí spodní líc mostovky každého mostu jako čáru, jeho pilíře jako svislé čáry dolů k základům,
vrchol klenby tunelu a horní hranu zdi. Uvnitř mostu nebo tunelu nejsou zářez a násyp vyšrafovány a odečet
ukazuje *Cut —* a *Fill —*. Pás **Structures** (objekty) pod profilem ukazuje každý objekt jako pruh přes jeho
úsek, s druhem objektu (viz [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md)).

## V Inspectoru

Je-li vybrán návrh, Inspector uvede jeho objekty v oddílu **Structures**: druh a rodinu, pak úsek v metrech.
**Delete** (smazat) objekt odstraní jako jednu změnu, kterou Ctrl+Z vrátí.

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
