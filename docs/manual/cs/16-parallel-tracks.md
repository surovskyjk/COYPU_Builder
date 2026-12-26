# 16. Souběžné koleje

[Obsah](index.md) · [English](../en/16-parallel-tracks.md)

Druhá kolej se odvozuje od návrhu, který je její výchozí kolejí. Odvozená kolej má pravidlo osové vzdálenosti a
sleduje každou změnu výchozí koleje: když táhnete PI výchozí koleje, odvozená kolej se posune s ní v téže změně,
takže obojí vrátí jedno `Ctrl+Z`. Odvozená kolej je samostatný návrh s vlastním staničením a lze ji exportovat
jako každý jiný návrh.

## Přidání souběžné koleje

Vyberte návrh nebo jej otevřete v režimu úprav (viz [Úprava trasy](12-editing-an-alignment.md)). Na kartě
**Návrh** (Construct) ve skupině **Trasa** stiskněte **Souběžná kolej…**. Dialog se ptá na:

| Pole | Význam |
|---|---|
| **Strana** | vlevo nebo vpravo ve směru staničení výchozí koleje |
| **Osová vzdálenost (m)** | vzdálenost os obou kolejí v přímé |

V poli je nejprve hodnota `track_spacing_m` ze šablony projektu a řádek pod ním šablonu jmenuje. Když hodnotu
ponecháte, kolej převezme i tabulku rozšíření ze šablony. Když ji změníte, řádky rozšíření ze šablony zůstanou s
vaší vzdáleností. V projektu bez šablony, nebo se šablonou bez osové vzdálenosti, je pole prázdné: vzdálenost
zadejte.

Stiskněte **Přidat**. Nová kolej dostane jméno podle výchozí koleje, například `Main line (left)`, a pod ním ji
najdete v panelu **Vrstvy** (Layers). Otevře se v režimu úprav a vedle ní je vykreslena výchozí kolej. Když
kolej nelze sestavit, dialog uvede důvod a příslušný PI, například když je vzdálenost větší než poloměr oblouku
nebo když rozšíření potřebuje delší přechodnici, než dovolí přímá.

## Jak se odvozená kolej sestaví

- Její přímé jsou přímé výchozí koleje posunuté stranou o osovou vzdálenost.
- Její oblouky mají stejné středy jako oblouky výchozí koleje. V oblouku, jehož poloměr nepřesahuje
  poloměr některého řádku rozšíření, se vzdálenost zvětší o rozšíření toho řádku (platí řádek s nejmenším
  poloměrem, který oblouk ještě pokrývá).
- Její přechodnice jsou stejného druhu jako u výchozí koleje, s délkami dopočtenými tak, aby oblouky
  zůstaly soustředné.
- Její niveleta drží obě koleje ve stejné výšce: kolmo proti každému bodu výchozí koleje má odvozená kolej
  stejnou výšku. Vnitřní kolej je v oblouku kratší, proto tam má o něco větší sklon. Její niveleta má proto navíc
  výškové oblouky v přechodnicích a krátké zaoblení na začátku a konci oblouku bez přechodnice. Patří k odvození
  a kontroly podle nich sklon nedělí: každý sklon hlásí jednou.
- Její převýšení je v každém oblouku stejné jako u výchozí koleje, pokud oblouku nezadáte vlastní.

## Úprava osové vzdálenosti

Otevřete odvozenou kolej v režimu úprav. Inspektor ukáže oddíl **Souběžná kolej**: návrh, od kterého je odvozena,
stranu a pravidlo osové vzdálenosti:

- **Osová vzdálenost**: vzdálenost v přímé.
- **Rozšíření v obloucích**: jeden řádek na poloměr, **R ≤** a rozšíření **e**, v metrech. **Přidat řádek
  rozšíření** řádek přidá, **×** jej odebere.
- **Převýšení po obloucích**: jedno pole na oblouk. Prázdné pole znamená převýšení výchozí koleje, které je v
  poli šedě; vyplněná hodnota je vlastní převýšení této koleje.

Po každé změně se kolej hned znovu sestaví, jako jediná změna, kterou `Ctrl+Z` vrátí. Pravidlo, se kterým kolej
sestavit nelze, je odmítnuto s důvodem pod poli a staré hodnoty se vrátí.

## Kolej ze staršího projektu

Starší verze držely stejnou výšku jen v lomech sklonu výchozí koleje: při 40 ‰ v oblouku R 300 m se výšky obou kolejí
mohly lišit o 8 cm. Otevření takového projektu nic nezmění, ale každou takovou kolej vyjmenuje. Otevřete ji
v režimu úprav: Inspektor uvede, o kolik milimetrů se liší. Tlačítko **Odvodit znovu** spočítá její výšky znovu.
Těleso a výkaz výměr podél ní se pak označí jako neaktuální, panel Historie krok uvede a `Ctrl+Z` ho vrátí. Kolej
se znovu odvodí i při každé změně výchozí koleje nebo osové vzdálenosti.

## Odvozená kolej ve 3D pohledu

Body PI odvozené koleje jsou modrošedé a nelze je táhnout. Když na některý ukážete, uvidíte důvod, *Odvozeno z
„Main line“; odpojte ji, abyste ji mohli upravovat.*, se staničením PI a staničením výchozí koleje proti němu.

Když je v režimu úprav výchozí kolej, jsou vedle ní vykresleny její odvozené koleje a po každém tažení PI
výchozí koleje se při uvolnění tlačítka posunou.

## Odpojení

**Odpojit** v Inspektoru udělá z odvozené koleje samostatný návrh. Geometrie zůstane přesně stejná, PI lze
táhnout a kolej už výchozí kolej nesleduje. `Ctrl+Z` ji znovu připojí.

Smazáním výchozí koleje se její odvozené koleje v téže změně odpojí.

---

Předchozí: [Editor podélného profilu a půdorysný pohled](15-profile-and-plan-view.md) · [Obsah](index.md) · Další:
[Kontroly](17-checks.md)
