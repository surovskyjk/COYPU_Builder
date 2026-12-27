# 38. Práce v týmu

[Obsah](index.md) · [English](../en/38-working-in-a-team.md)

Projekt často stojí na datech, která připravují jiní: na terénu, snímcích, mračnech bodů, výkresech a modelech.
Takový soubor může ležet mimo projekt a být připojen odkazem, podobně jako externí reference v programu CAD. Tato
kapitola říká, kde soubory leží, co uvidí ostatní a jak práci sdílet.

## Vložit, nebo připojit odkazem

| | **In the project** (vloženo v projektu) | **Linked** (odkaz) |
|---|---|---|
| Kde soubor je | Kopie uvnitř souboru `.coypub` | Mimo něj; projekt uchovává jeho název, velikost a kontrolní součet |
| Soubor projektu | Zvětší se o velikost souboru | Zůstane malý |
| Když se originál změní | Nic se nestane | Aplikace to oznámí a vy rozhodnete, kdy změnu převzít |
| Co potřebují ostatní | Jen soubor projektu | Soubor projektu i připojený soubor |

Dialog importu navrhne volbu podle velikosti: soubor do 10 MB se vloží, větší se připojí odkazem. Můžete zvolit
opak, nebo to změnit později. Do připojeného souboru se nikdy nezapisuje a projekt nikdy sám nepřevezme změněný
soubor.

## Okno References

Otevře je tlačítko **References** (odkazy) ve skupině **Import** na pásu karet. Když pro ně není místo, je
v nabídce **More** (další). Vede sem také okno **Data sources**, místní nabídka zdroje v panelu Layers a karta
zdroje v Inspektoru.

![Okno References se zdrojem v každém stavu a se slovním popisem vybraného zdroje](../img/38-references.png)

Řádek nahoře uvádí velikost souboru projektu a kolik z ní tvoří vložená data. Tabulka uvádí všechny zdroje. Pod ní
čtete, kde leží soubory vybraného zdroje, kdo další je uvidí a co udělat.

| Tlačítko | Co dělá |
|---|---|
| **Embed** (vložit do projektu) | Zkopíruje soubory do souboru projektu. |
| **Link…** (připojit odkazem) | Zapíše vložené soubory do složky a připojí je. Složka je `<projekt>_files` vedle projektu, pokud nezvolíte jinou. |
| **Reload** (načíst znovu) | Načte změněný soubor znovu se stejným nastavením a vypíše, co se změnilo. **Ctrl+Z** to vrátí. |
| **Locate…** (vyhledat) | Najde přesunutý soubor. Vyberte soubor, nebo složku k prohledání; přijme se jen soubor se stejným obsahem, i pod jiným názvem. |
| **Show in folder** (zobrazit ve složce) | Otevře správce souborů tam, kde soubor leží. |
| **Details…** (podrobnosti) | Kód dokumentu, revize, status, vhodnost, profese, autor a poznámka. Vše je nepovinné. |
| **Check now** (ověřit nyní) | Znovu ověří všechny připojené soubory. Aplikace to dělá i po otevření projektu a při návratu do jejího okna. |

### Co znamenají stavy

| Stav | Význam | Co udělat |
|---|---|---|
| **Up to date** (aktuální) | Soubor je na místě a je to ten, který projekt načetl. | Nic. |
| **Changed on disk** (změněn na disku) | Někdo uložil novou verzi. Projekt stále ukazuje dřívější obsah. | **Reload**, až budete novou verzi chtít. |
| **File missing** (soubor chybí) | Soubor není na svém místě. Projekt ukazuje, co načetl dříve, pokud si to uchoval. | **Locate…** |
| **Folder not set** (složka nenastavena) | Odkaz uvádí složku, která v tomto počítači nemá umístění. | **Named folders…** |
| **Place not known** (umístění neznámé) | Soubor byl připojen v jiném počítači mimo všechna sdílená místa. | **Locate…** |
| **Not checked yet** (zatím neověřeno) | Soubor nebyl ověřen, jeho disk není dostupný, nebo jej používá jiný program. | **Check now** |

Když se soubor změnil nebo se nenašel, oznámí to stavový řádek. Kliknutí na oznámení otevře okno u daného zdroje.
Aplikace vás kvůli tomu nikdy nezastaví dialogem.

## Kam soubory uložit

**Do složky projektu.** Nejjednodušší způsob: dejte data do složky vedle souboru projektu a připojte je tam. Kdo
dostane celou složku, uvidí vše. Projekt nejprve uložte, protože odkaz se počítá od jeho složky. Dialog importu na
to upozorní, když projekt ještě nebyl uložen, a nabídne zkopírovat soubor odjinud vedle projektu. Příkaz **Uložit jako…**
do jiné složky připojené soubory nepřenese; aplikace vypíše ty, které zůstaly na původním místě.

**Do pojmenované složky.** Velká data často leží na síťovém disku, který má v každém počítači jiné písmeno nebo
cestu. Dejte mu název v okně **Settings** (nastavení) v části **Named folders** (pojmenované složky), například
`projectdata`, a zvolte složku ve svém počítači. Projekt uchovává jen název. Všichni v týmu používají stejný název
a každý k němu nastaví své umístění.

Připojit lze i soubor odjinud, ale jeho umístění zná jen váš počítač. Soubor projektu nikdy neobsahuje cestu ke
složce ve vašem počítači.

## Sdílení práce

1. **Rozdělte projekt podle profesí.** Jeden soubor projektu pro kolej, jeden pro trakční vedení, jeden pro
   odvodnění. Model jiné profese se připojí odkazem jako soubor IFC.
2. **Jeden editor na soubor.** Otevřený soubor projektu je zamčený a druhý člověk jej může otevřít jen ke čtení.
   Dva lidé neupravují jeden soubor současně.
3. **Dohodněte se na pojmenovaných složkách** a jejich názvy zapište do plánu projektu.
4. **Vyplňujte podrobnosti.** Revize a status říkají, na jakém stavu dat návrh stojí: *Work in progress*
   (rozpracováno), *Shared* (sdíleno), *Published* (publikováno) nebo *Archived* (archivováno).
5. **Načítejte znovu s rozmyslem.** Po načtení si přečtěte přehled změn a pak znovu spusťte kontroly.

## Zabalení projektu

**Pack project…** (zabalit projekt) zapíše kopii projektu s připojenými soubory, k odeslání nebo archivaci. Příkaz
je ve skupině **File** nebo v její nabídce **More** a v okně References. Váš vlastní projekt se nezmění.

- **One ZIP file** (jeden soubor ZIP) — projekt a jeho soubory v jednom souboru. Příjemce jej rozbalí a otevře
  projekt.
- **A folder** (složka) — totéž v nové nebo prázdné složce.
- **A single project file** (jediný soubor projektu) — vše je vloženo v jednom souboru `.coypub`, který může být
  velmi velký.

V prvních dvou případech vedou odkazy do balíčku a seznam `references.json` uvádí každý soubor s kontrolním
součtem a podrobnostmi. Soubor, který se nenašel, se vynechá a dialog uvede, který to je a proč. Než aplikace přepíše
existující soubor, zeptá se, a projekt, který má někdo otevřený, nepřepíše nikdy. Balíček si ponechává historii kroků:
obsahuje vložené soubory zdrojů, které jste odebrali, a u vynechaného souboru i jeho odkaz s názvy složek.

---

Předchozí: [Kabely a jejich zapojení](37-cables.md) · Další: [Jízdní řády](39-timetables.md)
