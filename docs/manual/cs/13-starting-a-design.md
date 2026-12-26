# 13. Začátek návrhu

[Obsah](index.md) · [English](../en/13-starting-a-design.md)

Nový projekt může začít prázdný, ze šablony projektu, z jízdy programu COYPU, ze souboru LandXML nebo ze souboru
IFC. Návrh lze také kdykoli nakreslit klikáním a jeho body PI a VPI lze načíst ze souborů CSV a do nich zapsat.
Na konci je návrh vždy vybraný a v režimu úprav (viz [Úprava trasy](12-editing-an-alignment.md)).

## Dialog Nový projekt

Na pásu karet ve skupině **Soubor** stiskněte **Nový**, nebo klávesy `Ctrl+N`. Nejprve se aplikace zeptá na
neuložené změny. Dialog **Nový projekt** se pak zeptá, jak začít:

| Začátek | Co vybíráte | Co se stane |
|---|---|---|
| **Prázdný** | souřadnicový systém; předvyplněn je EPSG:5514 | otevře se prázdný projekt s nástrojem **Nakreslit návrh** |
| **Ze šablony** | šablonu projektu | projekt převezme souřadnicový systém šablony a otevře se nástroj **Nakreslit návrh**; nakreslené oblouky dostanou poloměr a přechodnice šablony |
| **Z jízdy COYPU** | soubor `.coypu` | jízda se naimportuje, z její trasy se odvodí návrh a ten se otevře v režimu úprav |
| **Z LandXML** | soubor LandXML a souřadnicový systém pro případ, že ho soubor neuvádí | soubor se naimportuje; obsahuje-li více tras, jednu vyberete; z ní se odvodí návrh a otevře se v režimu úprav |
| **Z tras IFC 4.3** | soubor IFC a jeho souřadnicový systém | totéž z tras souboru IFC ([kapitola 26](26-ifc.md#import-tras)) |

Prázdný projekt a projekt ze šablony se ptají i na polohu (**Poloha**): E a N v metrech v souřadnicovém systému
projektu, nebo **Ze souboru…**, které vezme střed souboru s terénem, snímkem nebo výkresem. Model se kreslí
kolem tohoto bodu, takže později naimportovaný terén leží pod návrhem. V EPSG:5514 lze zadat i kladné Y a X. Bez
zadané polohy leží návrh v bodě E 0, N 0 a při prvním kreslení na to aplikace upozorní.

Nelze-li trasu zapsat jako návrh, projekt se otevře jen s importem a zpráva vypíše důvody, každý jednou větou.
Importovaná trasa zůstane a lze ji používat jako dosud.

## Šablony projektu

Šablona obsahuje výchozí hodnoty určitého druhu trati: druh dopravy (železnice, tramvaj, trolejbus),
souřadnicový systém, rozchod, základnu převýšení, počet kolejí a jejich osovou vzdálenost a výchozí hodnoty
oblouku: poloměr, druh přechodnice, pravidlo délky přechodnice (například `max(10 m, 0.1 * R)`, kde `R` je
poloměr), poloměr výškového oblouku, největší převýšení a návrhovou rychlost.

S aplikací se dodávají čtyři šablony: `heavy_rail_single`, `heavy_rail_double`, `tram` a `trolleybus`.
Jejich hodnoty jsou jen zaokrouhlené příklady, žádná není převzata z normy: ověřte je podle předpisů pro svůj projekt.

Vlastní šablony jsou soubory YAML ve složce `templates` vedle konfigurace backendu
(`%APPDATA%\COYPU Builder\templates\` ve Windows, `~/.config/coypu-builder/templates/` v Linuxu). Zkopírujte
vestavěnou šablonu ze zdrojového stromu (`backend/packages/params/src/coypu_params/templates/`), přejmenujte ji
a změňte její `name`. Má-li vaše šablona stejné jméno jako vestavěná, použije se místo ní.

Šablona, kterou nelze načíst, je v dialogu uvedena šedě a důvod je v její nápovědě, například
`my_line.yaml:20:22: defaults/transition_length must be a length`. Ostatní šablony to neovlivní. Projekt si
ponechá kopii své šablony, takže pozdější změna souboru ho nezmění.

## Kreslení návrhu

Na kartě **Návrh** (Construct) ve skupině **Trasa** stiskněte **Nakreslit návrh**. Není-li otevřen žádný
projekt, otevře se nejprve dialog **Nový projekt**. Prázdný projekt se zobrazí shora v takovém rozsahu, aby se
do něj vešel oblouk s poloměrem ze šablony. Pak ve 3D pohledu:

| Akce | Účinek |
|---|---|
| Kliknutí | umístí další bod |
| `Backspace` | odebere poslední bod |
| Dvojklik nebo `Enter` | dokončí kreslení: první a poslední bod jsou konce trasy, ostatní jsou body PI |
| `Esc` | zruší; nic se nevytvoří |

Pohled ukazuje jen body, na které jste klikli, a úsečky mezi nimi. Vedle ukazatele je délka až k němu, poloměr
ze šablony v posledním bodě PI a největší poloměr, který se tam vejde. Bod PI, do kterého se poloměr nevejde, je
větší a červený. Po dokončení vytvoří návrh backend: každý bod PI dostane poloměr a přechodnice ze šablony
projektu (bez šablony žádné) a niveleta je mezi konci vodorovná, ve výšce terénu pod každým koncem, nebo 0 tam,
kde terén není. Stavový řádek pak uvede jméno a délku návrhu. Není-li návrh možný, uvede stavový řádek jednu
krátkou větu pro každý bod PI, který nevyhovuje, například *PI 1: a radius of 1000 m does not fit; 640 m does*
(poloměr 1000 m se nevejde, 640 m ano). Body zůstanou: poslední odeberte klávesou `Backspace` a body umístěte
dál od sebe.

## Import a export CSV

**Z CSV…** a **Do CSV…** jsou na kartě **Návrh** ve skupině **Trasa**. Návrh tvoří dva soubory: soubor bodů PI a
soubor bodů VPI. Formát souborů popisuje `docs/data-contracts/design-csv.md`.

- **Z CSV…** načte soubor bodů PI, soubor bodů VPI nebo oba. Bez vybraného návrhu vytvoří ze souboru PI nový
  návrh. Je-li vybraný návrh a zaškrtnete-li **Nahradit PI a VPI vybraného návrhu**, nahradí jeho body PI nebo
  VPI jednou změnou, kterou vrátí `Ctrl+Z`. Hodnota, která je v souboru prázdná, se převezme z návrhu, potom ze
  šablony.
- **Do CSV…** zapíše vybraný návrh. Pořadí souřadnic se řídí souřadnicovým systémem projektu, pokud nezvolíte
  **E, N** nebo **N, E**. Zpětné načtení souborů dá stejný návrh.

Soubor s chybou se nenačte vůbec: dialog vypíše každý chybný řádek jako `soubor:řádek: zpráva` a návrh se
nezmění. Soubory nad 10 MiB nebo nad 100 000 řádků jsou odmítnuty.

---

Předchozí: [Úprava trasy](12-editing-an-alignment.md) · [Obsah](index.md) · Další:
[Historie, varianty a stavební etapy](14-history-and-variants.md)
