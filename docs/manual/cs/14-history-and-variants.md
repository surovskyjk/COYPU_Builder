# 14. Historie, varianty a stavební etapy

[Obsah](index.md) · [English](../en/14-history-and-variants.md)

Každá změna projektu je jedna položka jeho **historie**. Návrh může existovat v několika **variantách** a každý
objekt návrhu má **stav**, **stavební etapu** a **vlastnosti**. Tato kapitola ukazuje, kde je najdete a jak je
měníte.

## Karta Historie

První karty spodního panelu jsou **Jízda** (Ride), **Podélný profil** (Profile) a **Historie** (History).
Karta **Historie** vypisuje změny projektu, nejstarší nahoře:

| Sloupec | Ukazuje |
|---|---|
| **Změna** | Co změna udělala, například *Upravit návrh: posunout VPI* nebo *Přidat etapu* |
| **Čas** | Kdy byla provedena, v časovém pásmu vašeho počítače |
| **Kdo** | Kdo ji provedl, pokud to nebyl uživatel v aplikaci: *Asistent* nebo *Příkazový řádek* |

- První řádek, **Začátek historie**, znamená stav projektu před první změnou.
- Řádek změny, u které projekt právě je, je zvýrazněný a seznam se na něj posune.
- Změny za ním jsou ty, které jste vrátili zpět. Jsou ztlumené a lze je provést znovu.
- Změna označená **(nelze vrátit)** byla uložena starší verzí aplikace. Její nápověda říká *Tuto změnu nelze
  vrátit; dřívější změny zůstávají, jak jsou.*

**Přechod na změnu.** Vyberte řádek a stiskněte `Enter`, nebo na něj dvakrát klikněte. Projekt přejde jedním
krokem do stavu těsně po této změně: pozdější změny se vrátí zpět, nebo se vrácené změny až po ni provedou
znovu. Pohledy se přitom překreslí jen jednou. Volbou **Začátek historie** vrátíte zpět všechno.

Za změnu označenou **(nelze vrátit)** přejít nelze. Leží-li zvolený řádek na její druhé straně, nic se
nezmění a stavový řádek uvede změnu, na které historie končí.

Karta vypisuje posledních 200 změn. Je-li jich víc, je na druhém řádku **Ukázat dřívější změny…**; klávesou
`Enter` nebo dvojklikem na něj vypíšete předchozích 200.

`Ctrl+Z` a `Ctrl+Y` dál vracejí a opakují vždy jednu změnu, pokud zrovna nepíšete do textového pole.

## Varianty

**Varianta** je jedna verze návrhů projektu. Každý projekt má aspoň jednu a jedna varianta je
**preferovaná**: v té se projekt otevírá. Pracujete vždy v jedné variantě a pohledy ukazují její návrhy.

Stavový řádek ukazuje za souřadnicovým systémem variantu, ve které pracujete, například **Varianta: Base**. Kliknutím na ni
otevřete dialog **Varianty**.

Nabídka **Varianty ▾** na kartě **Projekt** uvádí varianty projektu, preferovaná je označena *(preferovaná)*, a pod nimi
**Varianty…** a **Etapy…**. Volbou varianty se do ní přepnete: pohledy ukážou její návrhy a kamera zůstane, kde je.

### Dialog Varianty

Dialog vypisuje každou variantu s jejím názvem (**Název**), poznámkou (**Poznámka**), variantou, ze které byla
zkopírována (**Kopie z**), časem vytvoření (**Vytvořeno**) a počtem objektů návrhu (**Objekty návrhu**).
Tlačítka působí na vybranou variantu:

| Tlačítko | Co udělá |
|---|---|
| **Nová** | Zeptá se na název a vytvoří kopii vybrané varianty i s jejími objekty návrhu |
| **Přejmenovat…** | Zeptá se na nový název |
| **Poznámka…** | Zeptá se na poznámku, například proč varianta existuje |
| **Nastavit jako preferovanou** | Projekt se bude otevírat ve vybrané variantě |
| **Smazat…** | Nejdřív se zeptá a uvede, kolik objektů návrhu s variantou zmizí, pak ji smaže. Preferovanou variantu smazat nelze |
| **Porovnat s** | Otevře dialog **Porovnat varianty** pro vybranou variantu a variantu zvolenou vedle tlačítka |

Každá akce je jedna změna v historii, takže ji `Ctrl+Z` vrátí. Odmítne-li aplikace akci, například název,
který už má jiná varianta, důvod se ukáže pod seznamem.

### Dialog Porovnat varianty

Dialog **Porovnat varianty** ukazuje, jak se liší objekty návrhu dvou variant. Nahoře jsou počty:

- **Přidáno**: objekty, které má druhá varianta a první ne;
- **Odebráno**: objekty, které má první varianta a druhá ne;
- **Změněno**: objekty, které mají obě, s jinými hodnotami;
- **Beze změny**: objekty, které mají obě a které se neliší.

Pod nimi je jeden řádek na objekt: jeho název, druh, změna a změněná pole (**Změněná pole**: geometrie,
stav, etapa, vlastnosti a další). Rozbalovací seznam **Ukázat** ukáže vždy jen jeden druh změny.

Vyberte řádek a stiskněte `Enter`, nebo na něj dvakrát klikněte: aplikace přepne do varianty, která objekt
obsahuje (do druhé; u odebraného objektu do první), objekt vybere a přesune k němu kameru.

## Stav, etapa a vlastnosti objektu návrhu

Když vyberete návrh, Inspektor pod jeho obvyklými poli ukáže tři další oddíly:

- **Stav**: **Stávající**, **Nový**, **Upravený** nebo **K odstranění**.
- **Etapa**: stavební etapa, ve které se objekt staví nebo odstraňuje, nebo **Bez etapy**. Tlačítko
  **…** vedle ní otevře dialog **Etapy výstavby**.
- **Vlastnosti**, pod tlačítkem **Další vlastnosti**: klasifikace, materiál, výrobce a typ výrobku objektu a jeho uživatelské vlastnosti.
  Vlastnost typu ano/ne je zaškrtávací políčko, u čísla je za polem jednotka.

Změna stavu nebo etapy se uloží hned po volbě. Vlastnost se uloží po stisku `Enter` nebo při opuštění pole;
zaškrtávací políčko hned. Klávesa `Esc` vrátí uloženou hodnotu. Odmítne-li aplikace hodnotu, pole znovu ukáže
uloženou hodnotu a důvod se ukáže pod ním červeně.

Etapa pravidla, které umísťuje objekty (pole, stožáry trolejového vedení, nástupiště zastávky), platí i pro
objekty, které umístí, a to hned i pokaždé, když je umístí znovu. Objekt, kterému potom dáte vlastní etapu, si
ji ponechá, dokud znovu nenastavíte etapu pravidla. Jedno **Zpět** vrátí celou změnu.

Importovaná trasa a objekt okolí (budova, les, voda) tyto oddíly nemají.

### Dialog Etapy výstavby

Dialog vypisuje stavební etapy v pořadí a počet objektů návrhu v každé:

| Tlačítko | Co udělá |
|---|---|
| **Nová…** | Zeptá se na název a přidá etapu na konec |
| **Přejmenovat…** | Zeptá se na nový název |
| **Nahoru**, **Dolů** | Posune vybranou etapu o jedno místo dřív nebo později |
| **Smazat…** | Nejdřív se zeptá. Má-li etapa objekty, zvolíte etapu, která je převezme, nebo **Bez etapy** |

Každá akce je jedna změna v historii.

## Klávesnice

- `F6` přesune klávesnici do spodního panelu na lištu karet; karty přepínáte šipkami vlevo a vpravo. `Tab`
  přejde do seznamu na kartě **Historie**, kde fungují šipky nahoru a dolů a `Enter`.
- Každý dialog z této kapitoly se zavře klávesou `Esc` a klávesnice se vrátí tam, kde byla.
- `Ctrl+Z` a `Ctrl+Y` vracejí a opakují změny mimo textová pole; v textovém poli se týkají textu.

---

Předchozí: [Začátek návrhu](13-starting-a-design.md) · [Obsah](index.md) · Další: [Editor podélného profilu a
půdorysný pohled](15-profile-and-plan-view.md)
