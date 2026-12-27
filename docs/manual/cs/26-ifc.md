# 26. IFC

[Obsah](index.md) · [English](../en/26-ifc.md)

COYPU Builder zapíše návrh jako soubor IFC 4.3, který čtou jiné programy BIM: jeho georeferenci, prostorovou
strukturu, osy, kolej s jejími vrstvami, zemní práce, objekty, výhybky a umístěné prvky s jejich etapami a
vlastnostmi. Soubor zkontroluje bez připojení k síti, takže víte, že je platný, dřív než ho odešlete. Osy ze
souboru IFC 4.3 umí načíst zpět jako osy, ze kterých lze navrhovat, a model IFC jiné strany ukáže v pohledu jako
kontext.

## Skupina IFC

Karta pásu karet **Model** má za skupinou **Snap** (přichycení) skupinu **IFC**. Její jediné tlačítko, **IFC ▾**,
otevře nabídku se čtyřmi příkazy (příručka zatím popisuje anglické rozhraní, proto jsou popisky anglické):

- **Export IFC…** (exportovat IFC) otevře dialog exportu.
- **Export glTF…** (exportovat glTF) zapíše 3D model pro prohlížeč nebo jiný 3D program (viz
  [Export glTF](#export-gltf)).
- **Setting-out table…** (vytyčovací tabulka) zapíše body koleje pro geodeta (viz [Jak je to přesné?](38-accuracy.md)).
- **Import IFC alignments…** (importovat osy IFC) načte do projektu osy ze souboru IFC 4.3.

## Export

**Export IFC…** otevře dialog s těmito poli:

- **Save to** (uložit do): úplná cesta k souboru `.ifc`, s tlačítkem **Browse…** (procházet) pro výběr. Cesta
  bez složky nebo název, který nekončí na `.ifc`, je odmítnut dřív, než se cokoli zapíše. Soubor musí ležet mimo
  složku se zdrojovým kódem COYPU Builderu.
- **Variant** (varianta): jedna varianta na soubor. Vybrána je preferovaná varianta; chcete-li exportovat jinou,
  vyberte ji.
- **Terrain** (terén): ve výchozím stavu vypnuto. Je-li zapnuto, zapíše se i terén uvnitř koridoru kolejí,
  rozšířeného o pás vedle pole (1 až 5 000 m, výchozí 50 m), rozdělený na dlaždice.
- **Sleepers** (pražce): ve výchozím stavu **None** (žádné). **Each sleeper as an element** (každý pražec jako
  prvek) zapíše každý pražec jako samostatný prvek, což soubor značně zvětší.
- **Validate after export** (ověřit po exportu): ve výchozím stavu zapnuto; soubor se zkontroluje hned po
  zapsání.

Stiskněte **Export**. Pokud soubor už existuje, druhá otázka se zeptá, zda ho nahradit; **Keep the existing file**
(ponechat stávající soubor) skončí, aniž by se cokoli zapsalo. Během exportu a ověření ukazuje řádek pod poli
jejich postup a **Cancel** (zrušit) je zastaví: zrušený export nezapíše nic, zrušené ověření nechá soubor zapsaný,
ale nezkontrolovaný.

Když je export odmítnut, například proto, že projekt nemá souřadnicový referenční systém, dialog řekne proč jednou
větou a zůstane otevřený, takže můžete pole změnit a zkusit to znovu.

### Výsledek

Dialog zůstane otevřený s výsledkem:

- počet zapsaných produktů a cesta k souboru;
- seznam toho, co bylo vynecháno nebo změněno, pokud něco takového je: každý řádek má důvod, počet a objekt.
  Kliknutím objekt vyberete; po zavření dialogu ho uvidíte v pohledu a v Inspectoru. V seznamu jsou i druhy objektů
  bez třídy IFC; když žádné nejsou, dialog řekne **Every kind is mapped.** (každý druh je přiřazen). Listy a sady listů nemají třídu IFC, takže je export vynechá a řekne to jednou:
  výkresy se exportují do PDF a DXF (viz [Výkresy](25-drawings.md)). Úsek osy kratší než 1 mm, například sklon,
  který zbude, když poslední VPI návrhu stojí mikrometr před jeho koncem, se sloučí s úsekem před ním, aby
  se osa přečetla zpět, a řádek uvede počet sloučených úseků;
- nálezy ověření seskupené podle vrstvy. Každý nález je jedna věta s GlobalId prvku, kterého se týká. Tlačítkem
  kopírování vedle GlobalId ho zkopírujete a prvek pak najdete v jiném programu. **No findings: the file is
  valid.** (žádné nálezy: soubor je platný) říká, že soubor prošel všemi kontrolami.

Stavový řádek zopakuje počet produktů a to, zda je soubor platný.

## Export glTF

**Export glTF…** zapíše jeden soubor `.glb` s barvami, které ukazuje aplikace. Pole dialogu:

- **Save to** (uložit do) a **Existing file** (stávající soubor): úplná cesta; stávající soubor se nahradí, jen když
  zaškrtnete políčko.
- **Variant** (varianta): vybrána je varianta, ve které pracujete.
- **Range** (rozsah): **The whole variant** (celá varianta), nebo **Along** (podél) jedné osy mezi dvěma staničeními,
  s okrajem na všechny strany (výchozí 200 m). Osy se nabízejí pro variantu, ve které pracujete.
- **Content** (obsah): zapisované vrstvy. **Terrain** (terén) je ve výchozím stavu vypnutý, protože soubor značně
  zvětší.

**Cancel** (zrušit) vedle řádku s postupem export zastaví a žádný soubor se nezapíše. Výsledek vypíše, co soubor
vynechává, stejně jako export IFC. Soubor glTF nikdy neobsahuje kabely, popisky míst, stromy a keře ani snímky na terénu.

Exporty na kartě **Drawings** (výkresy) vypisují své nedostatky stejně: **Export…** po listech a **Model as DXF…**
(model jako DXF) po objektech.

## Ověření

Ověření soubor přečte zpět a zkontroluje ve třech vrstvách:

1. **Pravidla schématu**: každá entita, atribut a pravidlo schématu IFC 4.3.
2. **Strukturní pravidla**: každé GlobalId je jedinečné, každý prvek je v prostorové struktuře obsažen právě
   jednou, každá vlastnost má typ, který její sada očekává, a žádná vlastní sada vlastností nepoužívá předponu,
   kterou si vyhrazuje norma.
3. **Osy přečtené zpět**: každou osu souboru přečte stejný čtenář jako **Import IFC alignments…**. Po exportu se
   osy přečtené zpět musí shodovat se zapsanými do 1e-9 m.

Stejná kontrola běží i bez aplikace, na libovolném souboru IFC:

```text
coypu-builder-backend ifc validate <soubor> [--json]
```

Vypíše jeden řádek na nález (jeho vrstvu, klíč, GlobalId a větu) a počet každého klíče, nebo s `--json` jeden
objekt JSON. Návratový kód je 0 pro platný soubor, 3 pro soubor s nálezy a 2, když soubor chybí nebo ho nelze
přečíst. Soubor kontrolovaný z příkazové řádky nemá vedle sebe projekt, takže jeho třetí vrstva hlásí jen osy,
které čtenář odmítne.

## Třída IFC objektu

Každý objekt, který export zapíše, dostane třídu IFC a, má-li ji třída, předdefinovaný typ. Pocházejí z jednoho
ze tří míst, v tomto pořadí:

1. **Vaše přepsání** nastavené v Inspektoru.
2. **Vlastní třída položky**, kterou položka knihovny deklaruje.
3. **Tabulka přiřazení**, třída, kterou export dává každému druhu objektu.

Vyberte umístěný prvek, výhybku nebo návrh: Inspektor ukáže oddíl **IFC** se třídou, předdefinovaným typem, tím,
odkud pocházejí, a GlobalId, které pro objekt zapíše export, s tlačítkem **Copy** (kopírovat).

Chcete-li třídu změnit, vyhledejte v seznamu tříd IFC 4.3 pod **Override the class** (přepsat třídu) jednu,
vyberte ji a pak vyberte předdefinovaný typ ze seznamu třídy, který končí položkou **USERDEFINED**. **Apply**
(použít) nastaví třídu a typ vybraným objektům jedním krokem, který lze vrátit. **Reset** (obnovit) vaše přepsání
zruší, takže opět platí třída položky nebo tabulka přiřazení. Třída nebo typ, které schéma nepovoluje, jsou
odmítnuty větou, která je jmenuje, a nic se nezmění.

GlobalId objektu se nezmění, když ho posunete, změníte jeho parametry, zařadíte ho do etapy nebo změníte jeho
třídu, takže ho jiný program může sledovat od jednoho exportu k dalšímu.

## Import os

**Import IFC alignments…** se zeptá na soubor IFC 4.3 a načte jeho osy do projektu, každou s jejím směrovým a
výškovým řešením, převýšením a skoky staničení jejích stanic. Importovaná osa je jako osa importovaná z LandXML:
chcete-li ji upravovat, odvoďte z ní návrh.

Nový import téhož souboru se zeptá, zda nahradit osy, které z něj byly importovány dříve. **Replace and show the
changes** (nahradit a ukázat změny) je nahradí a otevře zprávu o změnách: jednu položku na každý úsek, který
přibyl, změnil se nebo zmizel, pojmenovanou podle řešení a čísla úseku, s jeho typem před a po v popisku. Návrhy
odvozené z nahrazených os zůstanou, jak jsou.

Nový projekt může začít také ze souboru IFC: v **New project…** (nový projekt) zvolte **From IFC 4.3 alignments**
(z os IFC 4.3), vyberte soubor a souřadnicový referenční systém a projekt začne s návrhem odvozeným z osy, kterou
vyberete.

## Modely IFC jako kontext

Model IFC jiné strany, například budovu stanice nebo most, lze ukázat v pohledu jako kontext. V **Import…** zvolte
**Models** (modely) a soubor IFC. Každý prvek modelu se stane jedním objektem kontextu s klíčem podle svého
GlobalId, umístěným podle převodu na mapu, který model obsahuje, nebo, když ho nemá, podle bodu vložení, který
zadáte. Objekty kontextu se v pohledu zobrazují, ale nikdy se neexportují.

---

Předchozí: [Výkresy](25-drawings.md) · [Obsah](index.md) · Další: [Připomínky k revizi](27-review-topics.md)
