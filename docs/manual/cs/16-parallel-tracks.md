# 16. Souběžné koleje

[Obsah](index.md) · [English](../en/16-parallel-tracks.md)

Druhá kolej se odvozuje od návrhu, své referenční koleje. Odvozená kolej má pravidlo osové vzdálenosti a
sleduje každou změnu referenční koleje: když táhnete PI referenční koleje, odvozená kolej se posune s ní ve
stejné změně, kterou jedno Ctrl+Z vrátí. Odvozená kolej je samostatný návrh s vlastním staničením a lze ji
exportovat jako každý jiný návrh.

## Přidání souběžné koleje

Vyberte návrh nebo jej otevřete v režimu úprav (viz [Úprava trasy](12-editing-an-alignment.md)). Na kartě
**Construct** ve skupině Alignment stiskněte **Parallel track…** (souběžná kolej). Dialog se ptá na:

| Pole | Význam |
|---|---|
| **Side** (strana) | vlevo nebo vpravo ve směru staničení referenční koleje |
| **Spacing (m)** (osová vzdálenost) | vzdálenost os obou kolejí v přímé |

Osová vzdálenost začíná na hodnotě `track_spacing_m` ze šablony projektu a řádek pod polem šablonu jmenuje.
Když hodnotu ponecháte, kolej převezme i tabulku rozšíření ze šablony. Když ji změníte, řádky rozšíření ze
šablony zůstanou s vaší vzdáleností. Projekt bez šablony, nebo se šablonou bez osové vzdálenosti, začíná s
prázdným polem: vzdálenost zadejte.

Stiskněte **Add** (přidat). Nová kolej dostane jméno podle referenční koleje, například `Main line (left)`, a tak
ji uvidíte v panelu Vrstvy. Otevře se v režimu úprav a vedle ní je vykreslena referenční kolej. Když kolej
nelze sestavit, dialog řekne proč a jmenuje PI, například když je vzdálenost větší než poloměr oblouku nebo
když rozšíření potřebuje delší přechodnici, než dovolí přímá.

## Jak se odvozená kolej sestaví

- Její přímé jsou přímé referenční koleje posunuté stranou o osovou vzdálenost.
- Její oblouky mají stejné středy jako oblouky referenční koleje. V oblouku, jehož poloměr nepřesahuje
  poloměr některého řádku rozšíření, se vzdálenost zvětší o rozšíření toho řádku (platí řádek s nejmenším
  poloměrem, který oblouk ještě pokrývá).
- Její přechodnice jsou stejných druhů jako u referenční koleje, s délkami dopočtenými tak, aby oblouky
  zůstaly soustředné.
- Její výškové řešení má lomy sklonu, výšky a poloměry zakružovacích oblouků referenční koleje, umístěné v
  bodech proti nim.
- Její převýšení je převýšení referenční koleje, oblouk po oblouku, pokud oblouku nezadáte vlastní.

## Úprava osové vzdálenosti

Otevřete odvozenou kolej v režimu úprav. Inspector ukáže oddíl **Parallel track** (souběžná kolej): návrh, od kterého je odvozena,
stranu a pravidlo osové vzdálenosti:

- **Spacing** (osová vzdálenost): vzdálenost v přímé.
- **Widening in curves** (rozšíření v obloucích): jeden řádek na poloměr, **R ≤** a rozšíření **e**, v metrech. **Add widening
  row** řádek přidá, **×** jej odebere.
- **Cant per curve** (převýšení po obloucích): jedno pole na oblouk. Prázdné pole znamená převýšení referenční koleje, které
  je v poli šedě; hodnota je vlastní převýšení této koleje.

Každá změna kolej hned znovu sestaví, jako jednu změnu, kterou Ctrl+Z vrátí. Pravidlo, se kterým kolej
sestavit nelze, je odmítnuto s důvodem pod poli a staré hodnoty se vrátí.

## Odvozená kolej ve 3D pohledu

Body PI odvozené koleje jsou modrošedé a nelze je táhnout. Když na jeden ukážete, uvidíte důvod, *Derived
from "Main line"; detach it to edit.*, se staničením PI a staničením referenční koleje proti němu. Stisk na
něj tažení nezačne.

Když je v režimu úprav referenční kolej, jsou vedle ní vykresleny její odvozené koleje a každé tažení PI
referenční koleje je po uvolnění tlačítka posune.

## Odpojení

**Detach** (odpojit) v Inspectoru udělá z odvozené koleje samostatný návrh. Geometrii si ponechá přesně, její PI lze
táhnout a referenční kolej už nesleduje. Ctrl+Z ji znovu připojí.

Smazání referenční koleje odpojí její odvozené koleje ve stejné změně.

---

Předchozí: [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md) · [Obsah](index.md) · Další:
[Kontroly](17-checks.md)
