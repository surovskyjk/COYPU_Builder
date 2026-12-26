# 36. Materiály a textury

[Obsah](index.md) · [English](../en/36-materials-and-textures.md)

S vlastním materiálem se povrchy v projektu kreslí s obrázkem: kolejové lože se štěrkem, komunikace s dlažbou,
zeď s cihlami. Funguje to v obou vzhledech 3D pohledu. Obrázky se ukládají do projektu, takže se jinde otevře
i bez původních souborů.

![Tramvajový přejezd s texturou štěrku a dlážděnou ulicí, vlevo otevřená stránka Materiály v knihovně](../img/36-materials.png)

## Import textury

1. Otevřete knihovnu (karta **Model**, **Knihovna** (Library)) a zvolte stránku **Materiály**.
2. Stiskněte **Importovat texturu…** a potom **Zvolit obrázek…** pro jeden obrázek PNG nebo JPEG, nebo **Zvolit
   složku…** pro složku. Názvy obrázků ve složce končí na `_color`, `_normal` a `_roughness`.
3. Podle metrové sítě v náhledu nastavte **Obrázek pokryje [m]**, tedy délku, kterou jeden obrázek na zemi pokryje.
4. Zvolte **Mapování**:
   - **Pevně k zemi**: obrázek má stálý směr, ať se kolej stáčí jakkoli.
   - **Podél koleje nebo komunikace**: obrázek sleduje staničení a odsazení.
   - **Pevně ke každému objektu**: obrázek se otáčí a posouvá s objektem.
5. Vyplňte **Licence** a **Zdroj**. Obě pole jsou povinná, protože se obrázky předávají s projektem.
6. Stiskněte **Importovat**.

Obrázek smí mít nejvýše 4096 pixelů na stranu a 16 MB. V ostatních polích nastavíte barvu, drsnost, kovovost,
neprůhlednost a svit.

Aplikace obsahuje šest ukázkových materiálů: štěrk, beton, asfalt, trávu, dlažbu a cihly. Na stránce
**Položky** stiskněte **Importovat balíček…**, potom **Dodané ▾** a *Ukázkové materiály (example_materials)*.

## Použití materiálu

- **Pro druh povrchu:** vyberte materiál a zaškrtněte povrchy v nabídce **Použít pro ▾**. Celý projekt je pak
  kreslí tímto materiálem. **Svahy** a **Mosty, zdi a tunely** mají přednost před volbami **Tráva** a **Beton**,
  které platí pro zbytek.
- **Pro jeden objekt:** vyberte objekt a v Inspektoru zvolte materiál pod nadpisem **Materiál**, pro celý objekt
  nebo pro jednu jeho část.

Když povrch odškrtnete nebo zvolíte **Původní vzhled**, vrátí se původní vzhled. Každou změnu vrátíte jedním
krokem **Zpět**.

V technickém vzhledu se kreslí jen barevný obrázek, v prezentačním i normály a drsnost. Z dálky obrázek přechází
do své průměrné barvy, takže opakování není vidět.

Všechny obrázky dohromady zaberou nejvýše 256 MB paměti grafické karty. Po překročení této meze se největší
kreslí zmenšené a stránka uvede, kolik jich je.

## Úpravy a odebrání

Materiál změníte dvojitým kliknutím na dlaždici nebo tlačítkem **Upravit…**. Změní se všechno, co ho používá.
Tlačítko **Odebrat** ho z projektu odebere a to, co ho používalo, bude vypadat jako dřív.

## Při exportu

Export glTF obsahuje obrázky materiálů s mapováním podél koleje nebo komunikace a pevně ke každému objektu.
Povrch s materiálem pevně k zemi v něm má původní barvu.

---

Předchozí: [Balíček české železnice a odkud pocházejí jeho hodnoty](35-czech-pack.md) · [Obsah](index.md)
· Další: [Kabely a jejich zapojení](37-cables.md)
