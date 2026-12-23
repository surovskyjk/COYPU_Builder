# 36. Materiály a textury

[Obsah](index.md) · [English](../en/36-materials-and-textures.md)

Vlastní materiál položí obrázek na to, co projekt kreslí: štěrk na kolej, dlažbu na silnici, cihly na zeď. Funguje
v obou vzhledech 3D pohledu. Obrázky se ukládají do projektu, takže se jinde otevře i bez původních souborů.

![Tramvajový přejezd s texturou štěrku a dlážděnou ulicí, vlevo otevřená stránka Materials v knihovně](../img/36-materials.png)

## Import textury

1. Otevřete knihovnu (karta **Model**, **Library**) a zvolte stránku **Materials**.
2. Stiskněte **Import texture…** a potom **Choose image…** pro jeden obrázek PNG nebo JPEG, nebo **Choose
   folder…** pro složku. Názvy obrázků ve složce končí na `_color`, `_normal` a `_roughness`.
3. Podle metrové sítě v náhledu nastavte **Image covers**, tedy délku, kterou jeden obrázek na zemi pokryje.
4. Zvolte **Mapping**:
   - **Fixed to the ground**: obrázek běží rovně přes všechno, ať se kolej stáčí jakkoli.
   - **Along the track or road**: obrázek sleduje staničení a odsazení.
   - **Fixed to each object**: obrázek se otáčí a posouvá s objektem.
5. Vyplňte **Licence** a **Source**. Obě pole jsou povinná, protože obrázky putují s projektem.
6. Stiskněte **Import**.

Obrázek smí mít nejvýše 4096 pixelů na stranu a 16 MB. Ostatní pole nastavují odstín, drsnost, kovovost,
neprůhlednost a svit.

Aplikace obsahuje šest ukázkových materiálů: štěrk, beton, asfalt, trávu, dlažbu a cihly. Na stránce **Items**
stiskněte **Import pack…**, potom **Bundled ▾** a **Example materials**.

## Použití materiálu

- **Pro druh povrchu:** vyberte materiál a zaškrtněte povrchy v nabídce **Use for ▾**. Celý projekt je pak kreslí
  tímto materiálem. **Slopes** nebo **Bridges, walls and tunnels** mají přednost před **Grass** nebo **Concrete**,
  které platí pro zbytek.
- **Pro jeden objekt:** vyberte objekt a v Inspectoru zvolte materiál pod nadpisem **Material**, pro celý objekt
  nebo pro jednu jeho část.

Když povrch odškrtnete nebo zvolíte **As it was made**, vrátí se původní vzhled. Každá změna je jeden krok
**Undo**.

Technický vzhled kreslí barevný obrázek. Prezentační vzhled přidává normály a drsnost. Z dálky obrázek přechází do
své průměrné barvy, takže se opakování neprojeví.

Všechny obrázky dohromady zaberou nejvýše 256 MB paměti grafické karty. Nad tuto mez se největší kreslí zmenšené
a stránka uvede, kolik jich je.

## Úpravy a odebrání

Materiál změníte dvojitým kliknutím na dlaždici nebo tlačítkem **Edit…**. Vše, co ho používá, se změní s ním.
Tlačítko **Remove** ho z projektu odebere a to, co ho používalo, vypadá zase jako předtím.

## Při exportu

Export glTF obsahuje obrázky materiálů položených podél koleje a materiálů pevných k objektu. Povrch s materiálem
pevným k zemi si v něm ponechá původní barvu.

---

Předchozí: [Balíček české železnice a odkud pocházejí jeho hodnoty](35-czech-pack.md) · [Obsah](index.md)
· Další: [Kabely a jejich zapojení](37-cables.md)
