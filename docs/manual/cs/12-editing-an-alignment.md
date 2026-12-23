# 12. Úprava trasy

[Obsah](index.md) · [English](../en/12-editing-an-alignment.md)

Půdorys trasy můžete změnit, aniž byste upravovali její soubor LandXML. Z importované trasy vytvoříte
**návrh trasy**; návrh obsahuje body vrcholu (PI), poloměry oblouků, přechodnice a převýšení. Import zůstává
zachován. Každá změna návrhu je jedna úprava, kterou backend před uložením ověří, takže úprava, která by
trať učinila nemožnou, je odmítnuta a návrh zůstane beze změny.

Tato kapitola popisuje úpravu půdorysu (PI a jejich oblouků) a převýšení. Vertikální body vrcholu (VPI)
lze upravit v Inspectoru a táhnout v profilu; editor profilu a půdorysný pohled popisuje [kapitola
15](15-profile-and-plan-view.md).

## Vytvoření návrhu

1. Vyberte importovanou trasu v panelu Vrstvy nebo ve 3D pohledu.
2. Na kartě **Trasa** v liště stiskněte **Odvodit návrh…**. Otevře se dialog **Derive design**.
3. Zvolte **Position tolerance** (polohová tolerance): 1 mm (výchozí), 5, 10 nebo 50 mm, nebo **Other…**
   (jiná) pro libovolnou hodnotu do 100 mm. Návrh se uloží, jen když se od importu nikde neodchýlí o víc.
   Tolerance staničení je stejná a tolerance výšky s ní roste.
4. Stiskněte **Derive** (odvodit). Návrh se objeví jako nová trasa a stane se výběrem.
5. Nelze-li import v dané toleranci zapsat jako návrh, dialog vypíše důvody, každý jednou větou, a zůstane
   otevřený. V tom případě se nic neuloží; můžete zkusit větší toleranci.

Existující návrh se nabízí jako **Upravit návrh**; importovaná trasa, ze které vznikl, zůstává v projektu.

### Volba tolerance

Některé soubory nejsou zcela konzistentní: délka prvku a jeho staničení se mohou lišit o milimetr nebo dva.
Takový soubor je při 1 mm odmítnut a při 5 mm se odvodí. Návrh odvozený s tolerancí nad 1 mm to říká:
Inspector ukáže řádek **Derived within** (odvozeno v toleranci) s tolerancí a zpráva o odvození nese poznámku,
která ji uvádí. Volte toleranci tak malou, jak to soubor dovolí.

### Zlomy

Zlom je skok směru mezi dvěma po sobě jdoucími prvky o víc než 0,01°, kde by se trať stočila bez oblouku.
Návrh z PI a oblouků ho mít nemůže, proto vás na zlomy Builder upozorní při importu souboru i při odvození:

- Import jednou varuje a vypíše staničení a úhel prvních deseti zlomů a počet dalších. Varování je
  v Inspectoru v řádku **Warnings** (varování) importované trasy.
- **Run checks** (spustit kontroly) vypíše každý zlom importované trasy jako varování **Heading kinks of an
  import** (zlomy směru importu) s jeho staničením.
- **Odvodit návrh…** trasu se zlomem odmítne a uvede první zlom, jeho staničení a úhel, a jejich počet.
  Větší tolerance nepomůže: opravte soubor v místě zlomu a importujte jej znovu.

Práh 0,01° je nastavení projektu `import.kink_deg`. Bere hodnotu nad 0 a nejvýše 10° a platí pro importy,
kontroly a odvození, které následují.

## Vstup do režimu úprav a odchod z něj

Vyberte návrh a na liště stiskněte **Upravit návrh**. Ve 3D pohledu se objeví úchyty PI a Inspector ukáže
hodnoty vybraného PI.

Stisknutím **Upravit návrh** znovu, nebo klávesou Esc režim opustíte. Taháte-li PI, když stisknete Esc, tažení
se nejprve zruší a nic se neodešle; druhý Esc režim opustí.

## Tažení PI

- Každý vnitřní PI má žlutou kouli; dva koncové PI mají zelené krabičky. Tečny mezi PI jsou čárkované a malé
  značky na oblouku ukazují, kde začínají a končí přechodnice a kruhový oblouk.
- Stiskněte úchyt a pohybujte ukazatelem. PI sleduje ukazatel a **duch čáry** ukazuje trať, kterou by návrh
  měl. Karta s údaji vedle ukazatele ukáže novou délku, změnu délky, poloměr, parametr klotoidy A
  a úhel lomu.
- Podržte **Shift**, aby se PI pohyboval jen po vstupní tečně, nebo **Ctrl**, aby se pohyboval jen po
  výstupní tečně.
- Uvolněním tlačítka se úprava odešle. Trať se překreslí, až ji backend uloží.

Duch čáry je oranžový, když je úprava odmítnuta. Karta pak uvede důvod jednou větou a návrh se nezmění.
Stejná věta se objeví ve stavovém řádku.

## Přidání a odebrání PI

- **Ctrl+klik** na čárkovanou tečnu vloží nový PI v tom místě. Jeho poloměr a přechodnice nastavíte
  v Inspectoru.
- Vyberte vnitřní PI a stiskněte **Delete**, čímž ho odeberete. Dva koncové PI trasy odebrat nelze; jejich
  tlačítko Delete je zakázáno a vysvětlí proč.

## Hodnoty v Inspectoru

Je-li vybrán návrh, Inspector ukazuje jeho čísla. Zapište hodnotu a stiskněte Enter, nebo opusťte pole: úprava
se odešle až tehdy a nezměněná hodnota nic neodešle. Odmítnutá hodnota ukáže důvod pod polem a pole se vrátí
k hodnotě, kterou má backend.

U PI nastavíte:

- **E** a **N**, polohu PI v souřadnicích projektu;
- **Poloměr**, poloměr kruhového oblouku (prázdné pro přímou);
- přechodnice **Vstup** a **Výstup**: jejich druh (žádná, klotoida, kubická parabola nebo bloss) a délku;
- **Převýšení** oblouku v milimetrech, s délkou a tvarem náběhu dovnitř a ven.

U VPI nastavíte jeho staničení, výšku a vertikální poloměr.

## Zachovat staničení

Volba **Zachovat staničení** určuje, co se stane se staničením za úpravou, která mění délku trati. Je-li
zapnutá, na konci upraveného úseku se vytvoří zlom staničení, takže staničení za ním si zachují hodnoty, které
ukazovala před úpravou, a změna délky se projeví právě tímto zlomem. Je-li vypnutá, každé staničení za úpravou
se posune o změnu délky. Stávající návrh začíná se zapnutou volbou, nový návrh s vypnutou. Přepínač je na
kartě s údaji i v Inspectoru a oba ukazují totéž nastavení.

## Zpět a znovu

Každá úprava je jeden krok v historii projektu. Zpět a znovu vrátí návrh i jeho trať přesně do předchozího
stavu, takže můžete úpravu zkusit a vrátit se k předchozímu půdorysu. Použijte příkazy zpět a znovu
aplikace.

## Omezení tohoto sestavení

- Úprava se týká půdorysu a převýšení návrhu. Terén a letecké snímky se nemění.
- Nezmění-li úprava délku, překreslí se jen ty části trati, kterých se dotkla. Změní-li délku, překreslí se
  trať od úpravy dál.
- Návrh je uložen v projektu. Zpět do LandXML jej zapíše příkazový řádek
  ([kapitola 8](08-command-line-tools.md#export--exporty-uloženého-projektu)); okno pro to příkaz nemá.

---

Předchozí: [Klávesnice](11-keyboard.md) · [Obsah](index.md) · Další: [Začátek návrhu](13-starting-a-design.md)
