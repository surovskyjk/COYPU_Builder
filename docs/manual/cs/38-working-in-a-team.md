# 38. Práce v týmu

[Obsah](index.md) · [English](../en/38-working-in-a-team.md)

Projekt často používá data, která připravují jiní: terén, snímky, mračna bodů, fotogrammetrické modely, výkresy a
modely IFC. Takový soubor
může zůstat mimo projekt a být k němu připojen odkazem, podobně jako externí reference v programu CAD. Tato
kapitola popisuje, kde soubory leží, co uvidí ostatní a jak práci sdílet.

## Vložit, nebo připojit odkazem

| | **V projektu** | **Odkaz** |
|---|---|---|
| Kde soubor je | Kopie uvnitř souboru `.coypub` | Mimo něj; projekt uchovává jeho název, velikost a kontrolní součet |
| Soubor projektu | Zvětší se o velikost souboru | Zůstane malý |
| Když se originál změní | Nic se nestane | Aplikace to oznámí a vy rozhodnete, kdy změnu převzít |
| Co potřebují ostatní | Jen soubor projektu | Soubor projektu i připojený soubor |

Dialog importu navrhne volbu podle velikosti: soubor do 10 MB se vloží, větší se připojí odkazem. Můžete zvolit
opak, nebo to změnit později. Do připojeného souboru se nikdy nezapisuje a projekt nikdy sám nepřevezme změněný
soubor.

Fotogrammetrický model má často stovky megabajtů, a proto se většinou připojuje odkazem. Spolu s ním se připojí i
jeho soubor `.mtl`, obrázky a soubor s posunem: sdílejte celou složku. Změní-li se některý z nich, má model stav
**Změněn na disku**.

## Okno Odkazy

Okno otevře tlačítko **Odkazy** (References) ve skupině **Import** na kartě **Domů** (Home). Když se tlačítko
na pás karet nevejde, je v nabídce **Další ▾**. Okno se otevírá i z okna **Zdroje dat**, z místní nabídky
zdroje v panelu **Vrstvy** (Layers) a z karty zdroje v Inspektoru.

![Okno Odkazy se zdrojem v každém stavu a se slovním popisem vybraného zdroje](../img/38-references.png)

Řádek nahoře uvádí velikost souboru projektu a kolik z ní tvoří vložená data. V tabulce jsou všechny zdroje.
Text pod ní popisuje, kde leží soubory vybraného zdroje, kdo další je uvidí a co udělat.

| Tlačítko | Co dělá |
|---|---|
| **Vložit do projektu** | Zkopíruje soubory do souboru projektu. |
| **Připojit odkazem…** | Zapíše vložené soubory do složky a připojí je. Složka je `<projekt>_files` vedle projektu, pokud nezvolíte jinou. |
| **Načíst znovu** | Načte změněný soubor znovu se stejným nastavením a vypíše, co se změnilo. Mračno bodů a fotogrammetrický model přitom znovu připraví k zobrazení, i když se soubor nezměnil. `Ctrl+Z` to vrátí. |
| **Vyhledat…** | Najde přesunutý soubor. Vyberte soubor, nebo složku k prohledání; přijme se jen soubor se stejným obsahem, i když má jiný název. |
| **Zobrazit ve složce** | Otevře správce souborů ve složce, kde soubor leží. |
| **Podrobnosti…** | Kód dokumentu, revize, status, vhodnost, profese, autor a poznámka. Všechny údaje jsou nepovinné. |
| **Ověřit nyní** | Znovu ověří všechny připojené soubory. Aplikace to dělá i po otevření projektu a při návratu do jejího okna. |

### Co znamenají stavy

| Stav | Význam | Co udělat |
|---|---|---|
| **Aktuální** | Soubor je na místě a od načtení do projektu se nezměnil. | Nic. |
| **Změněn na disku** | Někdo uložil novou verzi. Projekt stále ukazuje dřívější obsah. | **Načíst znovu**, až budete novou verzi chtít. |
| **Soubor chybí** | Soubor není na svém místě. Projekt ukazuje dříve načtený obsah, pokud ho má uložený. | **Vyhledat…** |
| **Složka nenastavena** | Odkaz uvádí pojmenovanou složku, která v tomto počítači nemá nastavené umístění. | **Pojmenované složky…** |
| **Umístění neznámé** | Soubor byl připojen v jiném počítači a neleží ve složce projektu ani v pojmenované složce. | **Vyhledat…** |
| **Zatím neověřeno** | Soubor nebyl ověřen, jeho disk není dostupný, nebo soubor používá jiný program. | **Ověřit nyní** |

Když se soubor změnil nebo ho nelze najít, oznámí to stavový řádek. Kliknutím na oznámení otevřete okno s
vybraným zdrojem. Dialogem vás aplikace kvůli tomu nikdy nepřeruší.

## Kam soubory uložit

**Do složky projektu.** Nejjednodušší způsob: dejte data do složky vedle souboru projektu a připojte je tam. Kdo
dostane celou složku, uvidí vše. Projekt nejprve uložte, protože odkaz se počítá od jeho složky. Dialog importu na
to upozorní, když projekt ještě nebyl uložen, a nabídne zkopírovat soubor odjinud vedle projektu. Příkaz **Uložit jako…**
do jiné složky připojené soubory nepřenese; aplikace vypíše ty, které zůstaly na původním místě.

**Do pojmenované složky.** Velká data často leží na síťovém disku, který má v každém počítači jiné písmeno
nebo cestu. V okně **Nastavení** v části **Pojmenované složky (tento počítač)** napište název složky,
například `projectdata`, stiskněte **Přidat složku…** a zvolte složku ve svém počítači. Projekt uchovává jen
název. Všichni v týmu používají stejný název a každý si k němu nastaví vlastní umístění.

Připojit lze i soubor odjinud, ale jeho umístění zná jen váš počítač. Soubor projektu nikdy neobsahuje cestu ke
složce ve vašem počítači.

## Sdílení práce

1. **Rozdělte projekt podle profesí.** Jeden soubor projektu pro kolej, jeden pro trakční vedení, jeden pro
   odvodnění. Model jiné profese se připojí odkazem jako soubor IFC.
2. **Jeden editor na soubor.** Otevřený soubor projektu je zamčený a druhý člověk ho může otevřít jen ke
   čtení. Dva lidé tedy nemohou upravovat jeden soubor současně.
3. **Dohodněte se na pojmenovaných složkách** a jejich názvy zapište do plánu projektu.
4. **Vyplňujte podrobnosti.** Revize a status říkají, z jaké verze podkladů návrh vychází: *Rozpracováno*,
   *Sdíleno*, *Publikováno* nebo *Archivováno*.
5. **Načítejte znovu s rozmyslem.** Po načtení si přečtěte přehled změn a pak znovu spusťte kontroly.

## Zabalení projektu

**Zabalit projekt…** zapíše kopii projektu s připojenými soubory, k odeslání nebo archivaci. Příkaz je ve
skupině **Soubor**, případně v její nabídce **Další ▾**, a v okně **Odkazy**. Váš vlastní projekt se nezmění.

- **Jeden soubor ZIP**: projekt a jeho soubory v jednom souboru. Příjemce ho rozbalí a otevře projekt.
- **Složka**: totéž v nové nebo prázdné složce.
- **Jediný soubor projektu**: vše je vloženo v jednom souboru `.coypub`, který může být velmi velký.

V prvních dvou případech vedou odkazy na soubory v balíčku a seznam `references.json` uvádí každý soubor s
kontrolním součtem a podrobnostmi. Soubor, který nelze najít, se vynechá a dialog uvede, který to je a proč. Než
aplikace přepíše existující soubor, zeptá se, a projekt, který má někdo otevřený, nepřepíše nikdy. Balíček si
ponechává historii kroků: obsahuje vložené soubory zdrojů, které jste odebrali, a u vynechaného souboru i jeho odkaz
s názvy složek.

---

Předchozí: [Kabely a jejich zapojení](37-cables.md) · [Obsah](index.md) · Další: [Jízdní
řády](39-timetables.md)
