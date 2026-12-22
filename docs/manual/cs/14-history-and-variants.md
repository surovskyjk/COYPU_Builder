# 14. Historie, varianty a stavební etapy

[Obsah](index.md) · [English](../en/14-history-and-variants.md)

Každá změna projektu je jedna položka jeho **historie**. Návrh může existovat v několika **variantách** a
každý objekt návrhu má **stav**, **stavební etapu** a **vlastnosti**. Tato kapitola ukazuje, kde je vidíte a
měníte.

## Karta History

Spodní panel má tři karty: **Timeline**, **Profile** a **History**. Karta History vypisuje změny projektu,
nejstarší nahoře:

| Sloupec | Ukazuje |
|---|---|
| **Change** | Co změna udělala, například „Edit design: Move VPI“ nebo „Add a stage“ |
| **Time** | Kdy byla provedena, v časovém pásmu vašeho počítače |
| **By** | Kdo ji provedl, pokud to nebyl uživatel v aplikaci: „Assistant“ nebo „Command line“ |

- První řádek, **Start of the history**, znamená projekt před první změnou.
- Řádek změny, u které projekt právě je, je zvýrazněný a seznam se na něj posune.
- Změny za ním jsou ty, které jste vrátili zpět. Jsou ztlumené a lze je provést znovu.
- Změna označená **(cannot be undone)** byla uložena starší verzí aplikace. Její popisek říká
  „This change cannot be undone; earlier changes are kept as they are.“

**Přechod na změnu.** Vyberte řádek a stiskněte Enter, nebo na něj dvakrát klikněte. Projekt přejde jedním
krokem do stavu těsně po této změně: pozdější změny se vrátí zpět, nebo se vrácené změny až po ni provedou
znovu. Pohledy se obnoví jednou. Volbou **Start of the history** vrátíte zpět všechno.

Za změnu označenou **(cannot be undone)** přejít nelze. Leží-li zvolený řádek na její druhé straně, nic se
nezmění a stavový řádek uvede změnu, na které historie končí.

Karta vypisuje posledních 200 změn. Je-li jich víc, druhý řádek je **Show earlier changes…**; stiskem Enter
nebo dvojklikem na něj vypíšete předchozích 200.

Ctrl+Z a Ctrl+Y dál vracejí a opakují vždy jednu změnu, pokud žádné textové pole nemá zaostření.

## Varianty

**Varianta** je jedna verze návrhů projektu. Každý projekt má aspoň jednu a jedna varianta je
**preferovaná**: projekt se otevírá na ní. Pracujete vždy v jedné variantě; pohledy ukazují její návrhy.

Stavový řádek ukazuje za trasami variantu, ve které pracujete, například **Variant: Base**. Klikem na ni
otevřete dialog **Variants**.

Přepínač variant je rozbalovací seznam variant projektu, preferovaná je označena „(preferred)“, a tlačítko
**Variants…**. Volbou varianty se do ní přepnete: pohledy ukážou její návrhy a kamera zůstane, kde je.

### Dialog Variants

Dialog vypisuje každou variantu s jejím názvem (**Name**), poznámkou (**Note**), variantou, ze které byla
zkopírována (**Copied from**), časem vytvoření (**Created**) a počtem objektů návrhu (**Design objects**).
Tlačítka působí na vybranou variantu:

| Tlačítko | Udělá |
|---|---|
| **New** | Zeptá se na název a vytvoří kopii vybrané varianty i s jejími objekty návrhu |
| **Rename…** | Zeptá se na nový název |
| **Note…** | Zeptá se na poznámku, například proč varianta existuje |
| **Make preferred** | Udělá z vybrané varianty tu, na které se projekt otevírá |
| **Delete…** | Nejdřív se zeptá a uvede, kolik objektů návrhu s variantou zmizí, pak ji smaže. Preferovanou variantu smazat nelze |
| **Compare with** | Otevře dialog Compare pro vybranou variantu a variantu zvolenou vedle tlačítka |

Každá akce je jedna změna v historii, takže ji Ctrl+Z vrátí. Odmítne-li aplikace akci, například název,
který už má jiná varianta, důvod se ukáže pod seznamem.

### Dialog Compare

Dialog Compare ukazuje, jak se liší objekty návrhu dvou variant. Nahoře jsou počty:

- **Added**: objekty, které má druhá varianta a první ne;
- **Removed**: objekty, které má první varianta a druhá ne;
- **Changed**: objekty, které mají obě, s jinými hodnotami;
- **The same**: objekty, které mají obě, beze změny.

Pod nimi je jeden řádek na objekt: jeho název, druh, změna a změněná pole (**Changed fields**: geometrie,
stav, etapa, vlastnosti a další). Rozbalovací seznam **Show** ukáže vždy jen jeden druh změny.

Vyberte řádek a stiskněte Enter, nebo na něj dvakrát klikněte: aplikace přepne do varianty, která objekt
obsahuje (do druhé; u odebraného objektu do první), objekt vybere a přesune k němu kameru.

## Stav, etapa a vlastnosti objektu návrhu

Když vyberete návrh, Inspector pod jeho obvyklými poli ukáže tři další oddíly:

- **Status**: Existing, New, Modified nebo To be removed (stávající, nový, upravený, k odstranění).
- **Stage**: stavební etapa, ve které se objekt staví nebo odstraňuje, nebo **No stage**. Tlačítko
  **Stages…** otevře dialog Stages.
- **Properties**: klasifikace, materiál, výrobce a typ výrobku objektu a jeho uživatelské vlastnosti.
  Vlastnost ano/ne je zaškrtávací políčko a číslo má za polem svou jednotku.

Změna stavu nebo etapy se uloží hned po volbě. Vlastnost se uloží po stisku Enter nebo při opuštění pole;
zaškrtávací políčko hned. Escape vrátí uloženou hodnotu. Odmítne-li aplikace hodnotu, pole znovu ukáže
uloženou hodnotu a důvod se ukáže pod ním červeně.

Etapa pravidla, které umísťuje objekty (pole, stožáry trolejového vedení, nástupiště zastávky), je zároveň
etapou objektů, které umístí, hned i pokaždé, když je umístí znovu. Objekt, kterému potom dáte vlastní etapu,
si ji ponechá, dokud znovu nenastavíte etapu pravidla. Jedno **Undo** vrátí celou změnu.

Importovaná trasa a kontextový objekt (budova, les, voda) tyto oddíly nemají.

### Dialog Stages

Dialog vypisuje stavební etapy v pořadí a počet objektů návrhu v každé:

| Tlačítko | Udělá |
|---|---|
| **New…** | Zeptá se na název a přidá etapu na konec |
| **Rename…** | Zeptá se na nový název |
| **Up**, **Down** | Posune vybranou etapu o jedno místo dřív nebo později |
| **Delete…** | Nejdřív se zeptá. Má-li etapa objekty, zvolíte etapu, která je převezme, nebo **No stage** |

Každá akce je jedna změna v historii.

## Klávesnice

- F6 přesune zaostření do spodního panelu; zaostřený je pruh karet a klávesy Left a Right přepínají kartu.
  Tab přesune zaostření do seznamu History, kde fungují Up, Down a Enter.
- Každý dialog z této kapitoly se zavře klávesou Escape a zaostření se vrátí, kde bylo.
- Ctrl+Z a Ctrl+Y vracejí a opakují změny mimo textová pole; v textovém poli působí na text.

---

Předchozí: [Začátek návrhu](13-starting-a-design.md) · [Obsah](index.md) · Další: [Editor podélného profilu a
půdorysný pohled](15-profile-and-plan-view.md)
