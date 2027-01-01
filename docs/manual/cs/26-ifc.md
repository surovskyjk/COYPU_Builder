# 26. IFC

[Obsah](index.md) · [English](../en/26-ifc.md)

COYPU Builder zapíše návrh jako soubor IFC 4.3, který čtou jiné programy BIM: jeho georeferenci, prostorovou
strukturu, trasy, kolej s jejími vrstvami, zemní práce, stavební objekty, výhybky a umístěné prvky s jejich
etapami a vlastnostmi. Soubor zkontroluje bez připojení k síti, takže víte, že je platný, dřív než ho odešlete.
Trasy ze souboru IFC 4.3 umí také načíst jako trasy, ze kterých lze navrhovat, a cizí model IFC ukáže v pohledu
jako okolí.

## Nabídka IFC

Nabídka **IFC ▾** je na konci karty **Model**. Má čtyři příkazy, které jsou také na kartě **Projekt**: exporty v nabídce
**Export ▾** a import vedle **Importovat…**.


- **Exportovat IFC…** otevře dialog exportu.
- **Exportovat glTF…** zapíše 3D model pro prohlížeč nebo jiný 3D program (viz [Export glTF](#export-gltf)).
- **Vytyčovací tabulka…** zapíše body koleje pro geodeta (viz [Jak je to přesné?](40-accuracy.md)).
- **Importovat trasy IFC…** načte do projektu trasy ze souboru IFC 4.3.

## Export

**Exportovat IFC…** otevře dialog s těmito poli:

- **Uložit do**: úplná cesta k souboru `.ifc`, s tlačítkem **Procházet…** pro výběr. Cestu bez složky nebo
  název, který nekončí na `.ifc`, dialog odmítne dřív, než se cokoli zapíše. Soubor musí ležet mimo složku se
  zdrojovým kódem COYPU Builderu.
- **Varianta**: jedna varianta na soubor. Vybrána je preferovaná varianta; chcete-li exportovat jinou,
  vyberte ji.
- **Terén**: ve výchozím stavu vypnuto. Je-li zapnuto, zapíše se i terén v koridoru kolejí, rozšířeném na každou
  stranu o šířku z vedlejšího pole (1 až 5 000 m, výchozí 50 m), rozdělený na dlaždice.
- **Pražce**: ve výchozím stavu **Žádné**. **Každý pražec jako prvek** zapíše každý pražec jako samostatný
  prvek, což soubor značně zvětší.
- **Ověřit po exportu**: ve výchozím stavu zapnuto; soubor se zkontroluje hned po zapsání.

Stiskněte **Exportovat**. Pokud soubor už existuje, dialog se zeptá, zda ho nahradit; po volbě **Ponechat
stávající soubor** se nic nezapíše. Během exportu a ověření ukazuje řádek pod poli jejich postup a tlačítkem
**Zrušit** je zastavíte: zrušený export nezapíše nic, zrušené ověření nechá soubor zapsaný, ale nezkontrolovaný.

Když export není možný, například proto, že projekt nemá souřadnicový systém, dialog uvede důvod jednou větou a
zůstane otevřený, takže můžete pole změnit a zkusit to znovu.

### Výsledek

Dialog zůstane otevřený s výsledkem:

- počet zapsaných prvků a cesta k souboru;
- seznam toho, co bylo vynecháno nebo změněno, pokud něco takového je: každý řádek má důvod, počet a objekt.
  Kliknutím objekt vyberete; po zavření dialogu ho uvidíte v pohledu a v Inspektoru. V seznamu jsou i druhy
  objektů bez třídy IFC; když žádné nejsou, dialog uvede **Každý druh je přiřazen.** Listy a sady listů nemají
  třídu IFC, takže je export vynechá a jednou to uvede: výkresy se exportují do PDF a DXF (viz
  [Výkresy](25-drawings.md)). Úsek trasy kratší než 1 mm, například sklon, který zbude, když poslední VPI návrhu
  leží mikrometr před jeho koncem, se sloučí s úsekem před ním, aby šlo trasu přečíst zpět, a řádek uvede počet
  sloučených úseků;
- nálezy ověření seskupené podle vrstvy. Každý nález je jedna věta s GlobalId prvku, kterého se týká. Tlačítkem
  kopírování vedle GlobalId ho zkopírujete a prvek pak najdete v jiném programu. Hlášení **Žádné nálezy: soubor
  je platný.** znamená, že soubor prošel všemi kontrolami.

Stavový řádek zopakuje počet prvků a údaj, zda je soubor platný.

## Export glTF

**Exportovat glTF…** zapíše jeden soubor `.glb` se stejnými barvami jako v aplikaci. Pole dialogu:

- **Uložit do** a **Stávající soubor**: úplná cesta; stávající soubor se nahradí, jen když
  zaškrtnete políčko.
- **Varianta**: vybrána je varianta, ve které pracujete.
- **Úsek**: **Celá varianta**, nebo *Podél trasy …* mezi dvěma staničeními, s okrajem na každou stranu (výchozí
  200 m). Nabízejí se trasy varianty, ve které pracujete.
- **Obsah**: zapisované vrstvy. **Terén** je ve výchozím stavu vypnutý, protože soubor značně
  zvětší.

**Zrušit** vedle řádku s postupem export zastaví a žádný soubor se nezapíše. Výsledek vypíše, co soubor
vynechává, stejně jako export IFC. Soubor glTF nikdy neobsahuje kabely, popisky míst, stromy a keře ani snímky
na terénu.

Exporty na kartě **Výkresy** (Drawings) vypisují, co vynechaly, stejně: **Exportovat…** po listech a **Model
jako DXF…** po objektech.

## Ověření

Ověření soubor přečte zpět a zkontroluje ve třech vrstvách:

1. **Pravidla schématu**: každá entita, atribut a pravidlo schématu IFC 4.3.
2. **Pravidla struktury**: každé GlobalId je jedinečné, každý prvek je v prostorové struktuře obsažen právě
   jednou, každá vlastnost má typ, který její sada očekává, a žádná vlastní sada vlastností nepoužívá předponu,
   kterou si vyhrazuje norma.
3. **Zpětné přečtení tras**: každá trasa souboru se přečte stejně jako při příkazu **Importovat trasy IFC…**. Po
   exportu se přečtené trasy musí shodovat se zapsanými do 1e-9 m.

Stejná kontrola běží i bez aplikace, na libovolném souboru IFC:

```text
coypu-builder-backend ifc validate <soubor> [--json]
```

Vypíše jeden řádek na nález (jeho vrstvu, klíč, GlobalId a větu) a počet každého klíče, nebo s `--json` jeden
objekt JSON. Návratový kód je 0 pro platný soubor, 3 pro soubor s nálezy a 2, když soubor chybí nebo ho nelze
přečíst. Při kontrole z příkazového řádku není s čím trasy porovnat, takže třetí vrstva hlásí jen trasy, které
nelze přečíst.

## Třída IFC objektu

Každý objekt, který export zapíše, dostane třídu IFC a, má-li ji třída, předdefinovaný typ. Bere je z jednoho ze
tří míst, v tomto pořadí:

1. **Vaše přepsání**, nastavené v **Inspektoru** (Inspector).
2. **Vlastní třída položky**, uvedená v definici položky knihovny.
3. **Převodní tabulka**: třída, kterou export dává každému druhu objektu.

Vyberte umístěný prvek, výhybku nebo návrh: Inspektor ukáže pod tlačítkem **Další vlastnosti** oddíl **IFC** se třídou, předdefinovaným typem,
jejich původem a s GlobalId, které export pro objekt zapíše, s tlačítkem **Kopírovat**.

Chcete-li třídu změnit, vyhledejte ji v seznamu tříd IFC 4.3 pod **Přepsat třídu**, vyberte ji a pak zvolte
předdefinovaný typ ze seznamu, který končí položkou `USERDEFINED`. **Použít** nastaví třídu a typ vybraným
objektům jedním krokem, který lze vrátit. **Obnovit** vaše přepsání zruší, takže opět platí třída položky nebo
převodní tabulka. Třídu nebo typ, které schéma nepovoluje, dialog odmítne, uvede je v hlášení a nic se nezmění.

GlobalId objektu se nezmění, když ho posunete, změníte jeho parametry, zařadíte ho do etapy nebo změníte jeho
třídu, takže ho jiný program může sledovat od jednoho exportu k dalšímu.

## Import tras

**Importovat trasy IFC…** se zeptá na soubor IFC 4.3 a načte jeho trasy do projektu, každou s jejím směrovým a
výškovým řešením, převýšením a skoky ve staničení. Importovaná trasa je stejná jako trasa importovaná z LandXML:
chcete-li ji upravovat, odvoďte z ní návrh.

Když importujete týž soubor znovu, aplikace se zeptá, zda nahradit trasy, které z něj byly importovány dříve.
**Nahradit a ukázat změny** je nahradí a otevře přehled změn: jednu položku na každý úsek, který přibyl, změnil
se nebo zmizel, pojmenovanou podle druhu řešení (směrově, výškově, převýšení) a čísla úseku, s původním a novým
typem v nápovědě. Návrhy odvozené z nahrazených tras zůstanou beze změny.

Nový projekt může začít také ze souboru IFC: v **Nový projekt…** zvolte **Z tras IFC 4.3**, vyberte soubor a
souřadnicový systém a projekt začne s návrhem odvozeným z trasy, kterou vyberete.

## Modely IFC jako okolí

Cizí model IFC, například staniční budovu nebo most, lze ukázat v pohledu jako okolí. V dialogu **Importovat…**
zvolte **Modely** a soubor IFC. Každý prvek modelu se stane jedním objektem okolí, označeným svým GlobalId.
Umístí se podle převodu do souřadnicového systému (IfcMapConversion), který model obsahuje, nebo, když ho nemá,
podle bodu vložení, který zadáte. Objekty okolí se v pohledu zobrazují, ale nikdy se neexportují.

---

Předchozí: [Výkresy](25-drawings.md) · [Obsah](index.md) · Další: [Připomínky k revizi](27-review-topics.md)
