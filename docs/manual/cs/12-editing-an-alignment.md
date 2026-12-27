# 12. Úprava trasy

[Obsah](index.md) · [English](../en/12-editing-an-alignment.md)

Půdorys trasy můžete změnit, aniž byste upravovali její soubor LandXML. Z importované trasy vytvoříte **návrh
trasy**; ten obsahuje vrcholy tečnového polygonu (PI, průsečíky tečen), poloměry oblouků, přechodnice a
převýšení. Import zůstává zachován. Každá změna návrhu je jedna úprava, kterou backend před uložením ověří.
Úpravu, po které by trasu nešlo sestavit, odmítne a návrh zůstane beze změny.

Tato kapitola popisuje úpravu půdorysu (PI a jejich oblouků) a převýšení. Lomy nivelety (VPI) lze upravit v
Inspektoru a táhnout v podélném profilu; editor profilu a půdorysný pohled popisuje [kapitola
15](15-profile-and-plan-view.md).

## Vytvoření návrhu

1. Vyberte importovanou trasu v panelu **Vrstvy** (Layers) nebo ve 3D pohledu.
2. Na kartě **Návrh** (Construct) ve skupině **Trasa** stiskněte **Odvodit návrh…**. Otevře se dialog **Odvodit
   návrh**.
3. Zvolte **Polohová tolerance**: 1 mm (výchozí), 5, 10 nebo 50 mm, nebo **Jiná…** pro libovolnou hodnotu do 100
   mm. Návrh se uloží, jen když se od importu nikde neodchýlí o víc. Tolerance staničení je stejná a tolerance
   výšky s ní roste.
4. Stiskněte **Odvodit**. Návrh se objeví jako nová trasa a je vybraný.
5. Nelze-li import v dané toleranci zapsat jako návrh, dialog vypíše důvody, každý jednou větou, a zůstane
   otevřený. Nic se neuloží; můžete zkusit větší toleranci.

U existujícího návrhu se místo toho nabízí **Upravit návrh**; importovaná trasa, ze které vznikl, zůstává v projektu.

### Volba tolerance

Některé soubory nejsou zcela konzistentní: délka prvku a jeho staničení se mohou lišit o milimetr nebo dva.
Takový soubor je při 1 mm odmítnut a při 5 mm se odvodí. Je-li návrh odvozen s tolerancí nad 1 mm, je to u něj
uvedeno: Inspektor ukáže řádek **Odvozeno v toleranci** a poznámka je i ve zprávě o odvození. Volte toleranci
tak malou, jak to soubor dovolí.

### Zlomy

Zlom je náhlá změna směru mezi dvěma po sobě jdoucími prvky o víc než 0,01°, tedy lom osy bez oblouku.
Návrh z PI a oblouků ho mít nemůže, proto vás na zlomy Builder upozorní při importu souboru i při odvození:

- Import vydá jedno varování a vypíše v něm staničení a úhel prvních deseti zlomů a počet dalších. Varování je
  v Inspektoru v řádku **Varování** importované trasy.
- Příkaz **Spustit kontroly** vypíše každý zlom importované trasy jako varování **Směrové lomy v importované
  trase** s jeho staničením.
- **Odvodit návrh…** trasu se zlomem odmítne a uvede první zlom, jeho staničení a úhel, a jejich počet.
  Větší tolerance nepomůže: opravte soubor v místě zlomu a importujte jej znovu.

Práh 0,01° je nastavení projektu `import.kink_deg`. Může být větší než 0° a nejvýše 10° a platí pro následující
importy, kontroly a odvození.

## Vstup do režimu úprav a odchod z něj

Vyberte návrh a na kartě **Návrh** stiskněte **Upravit návrh**. Ve 3D pohledu se objeví úchyty PI a Inspektor ukáže
hodnoty vybraného PI.

Režim opustíte dalším stisknutím **Upravit návrh** nebo klávesou `Esc`. Stisknete-li `Esc` během tažení PI,
zruší se nejprve tažení a nic se neodešle; režim opustíte až druhým stisknutím.

## Tažení PI

- Každý vnitřní PI má žlutou kouli; dva koncové PI mají zelené krychle. Tečny mezi PI jsou čárkované a malé
  značky na oblouku ukazují, kde začínají a končí přechodnice a kruhový oblouk.
- Stiskněte úchyt a pohybujte ukazatelem. PI sleduje ukazatel a **náhledová čára** ukazuje, kudy by trasa po
  úpravě vedla. Karta s údaji vedle ukazatele ukáže novou délku, změnu délky, poloměr, parametr klotoidy A a
  úhel lomu tečen.
- Podržíte-li `Shift`, pohybuje se PI jen po vstupní tečně, s klávesou `Ctrl` jen po výstupní.
- Uvolněním tlačítka myši úpravu odešlete. Trať se překreslí, až ji backend uloží.

Není-li úprava možná, je náhledová čára oranžová. Karta pak uvede důvod jednou větou a návrh se nezmění.
Stejná věta se objeví ve stavovém řádku.

## Přidání a odebrání PI

- `Ctrl`+klik na čárkovanou tečnu vloží v tom místě nový PI. Jeho poloměr a přechodnice nastavíte
  v Inspektoru.
- Vyberte vnitřní PI a stiskněte `Delete` nebo **Smazat PI** v Inspektoru, a tím ho odeberete. Dva koncové PI
  trasy odebrat nelze; jejich tlačítko **Smazat PI** je zašedlé a důvod uvádí jeho nápověda.

## Hodnoty v Inspektoru

Je-li vybrán návrh, Inspektor ukazuje jeho čísla. Zapište hodnotu a stiskněte `Enter`, nebo opusťte pole: teprve
tehdy se úprava odešle, a jen pokud se hodnota změnila. Je-li hodnota odmítnuta, objeví se pod polem důvod a v
poli je znovu platná hodnota.

U PI nastavíte:

- **E** a **N**, polohu PI v souřadnicích projektu;
- **Poloměr**, poloměr kruhového oblouku (prázdné pro přímou);
- **Vstupní přechodnice** a **Výstupní přechodnice**: jejich druh (**Žádná**, **Klotoida**, **Kubická parabola**
  nebo **Blossova**) a délku;
- **Převýšení** oblouku v milimetrech, s délkou a tvarem vstupní a výstupní vzestupnice.

U VPI nastavíte jeho staničení, výšku a poloměr výškového oblouku.

## Zachovat staničení

Volba **Zachovat staničení za úpravou** určuje, co se stane se staničením za úpravou, která mění délku trati.
Je-li zapnutá, na konci upraveného úseku vznikne skok ve staničení (styk staničení): staničení za ním zůstane
stejné jako před úpravou a změna délky se projeví právě tímto skokem. Je-li vypnutá, každé staničení za úpravou
se posune o změnu délky. U stávajícího návrhu je volba na začátku zapnutá, u nového vypnutá. Přepínač je na
kartě s údaji i v Inspektoru a oba ukazují totéž nastavení.

## Zpět a znovu

Každá úprava je jeden krok v historii projektu. Zpět (`Ctrl+Z`) a znovu (`Ctrl+Y`) vrátí návrh i jeho trať
přesně do příslušného stavu, takže můžete úpravu zkusit a vrátit se k předchozímu půdorysu.

## Omezení tohoto sestavení

- Úprava se týká půdorysu a převýšení návrhu. Terén a letecké snímky se nemění.
- Nezmění-li úprava délku, překreslí se jen ty části trati, kterých se dotkla. Změní-li délku, překreslí se
  trať od úpravy dál.
- Návrh je uložen v projektu. Zpět do LandXML jej zapíše příkazový řádek
  ([kapitola 8](08-command-line-tools.md#export--exporty-uloženého-projektu)); okno pro to příkaz nemá.

---

Předchozí: [Klávesnice](11-keyboard.md) · [Obsah](index.md) · Další: [Začátek návrhu](13-starting-a-design.md)
