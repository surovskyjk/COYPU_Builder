class_name CaptureLocale
extends RefCounted
## The pseudolocale of a capture (T-184 B, ADR 0019). A scenario with `"locale": "pseudo"` installs this catalogue and sets the
## locale before the scene is built, so each keyed backend sentence the catalogue holds shows through its key: its template
## pseudolocalised (accented letters, bracketed, padded so an expansion shows) and its named fields kept, so the client fills
## them through Fmt. A key the catalogue does not hold shows its backend English, as it does in the app. The templates are
## generated from the backend's message tables (io-gis, design) by the same transform, with the format specs dropped: the
## client formats the numbers.

const LOCALE := "pseudo"
## The keys of the captured sentences (the import warning and the refused vertical edit, among the others of the tables),
## each with its pseudolocalised template.
const CATALOGUE := {
	"import.no_crs": "[ţhé šôûrçé déçlàréš ñô çôôrdîñàţé référéñçé šýšţém; çhôôšé ôñé îñ ţhé împôrţ šéţţîñgš, îţ wîll ñôţ bé gûéššéd ~~~~~~~~~~~~~~~~~~~~~~~~~~~]",
	"import.no_crs_files": "[ţhé šôûrçé déçlàréš ñô çôôrdîñàţé référéñçé šýšţém; çhôôšé ôñé îñ ţhé împôrţ šéţţîñgš, îţ wîll ñôţ bé gûéššéd [{files}] ~~~~~~~~~~~~~~~~~~~~~~~~~~~~]",
	"import.crs_differs": "[ţhé fîléš déçlàré dîfféréñţ çôôrdîñàţé référéñçé šýšţémš ({listing}); ñôñé îš àššûméd ~~~~~~~~~~~~~~~~~~~]",
	"design.curve_ends_fixed": "[ţhé fîršţ àñd làšţ VPÎ çàññôţ çàrrý à çûrvé ~~~~~~~~~~]",
	"design.overlap_between": "[ţhé vérţîçàl çûrvéš àţ VPÎ {index} àñd VPÎ {next} ôvérlàp bý {over} m (ţhéîr hàlf léñgţhš ţôţàl {half} m àçrôšš à {span} m gàp); rédûçé à ràdîûš ôr môvé ţhé VPÎš {over} m àpàrţ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~]",
	"design.overlap_end": "[ţhé vérţîçàl çûrvé àţ VPÎ {index} rûñš {over} m pàšţ ţhé éñd VPÎ (ţhéîr hàlf léñgţhš ţôţàl {half} m àçrôšš à {span} m gàp); rédûçé à ràdîûš ôr môvé ţhé VPÎš {over} m àpàrţ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~]",
	"design.overlap_start": "[ţhé vérţîçàl çûrvé àţ VPÎ 1 rûñš {over} m pàšţ ţhé šţàrţ VPÎ (ţhéîr hàlf léñgţhš ţôţàl {half} m àçrôšš à {span} m gàp); rédûçé à ràdîûš ôr môvé ţhé VPÎš {over} m àpàrţ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~]",
	"design.too_few_vpis": "[à déšîgñ ñéédš à šţàrţ VPÎ àñd àñ éñd VPÎ ~~~~~~~~~~]",
	"design.vpi_not_after": "[VPÎ {index} àţ šţàţîôñ {station} m îš ñôţ àfţér VPÎ {previous} ~~~~~~~~~]",
	"design.vpi_not_finite": "[VPÎ {index} hàš à ñôñ-fîñîţé šţàţîôñ ôr héîghţ ~~~~~~~~~]",
	"design.vpi_outside": "[VPÎ {index} àţ šţàţîôñ {station} m lîéš ôûţšîdé ţhé àlîgñméñţ ~~~~~~~~~~~]",
	"design.vpi_radius_not_positive": "[VPÎ {index} hàš ràdîûš {radius} m, whîçh îš ñôţ à pôšîţîvé ràdîûš ~~~~~~~~~~~~]",
}


## Installs the catalogue as the translation of [constant LOCALE] and sets that locale. Returns the translation, so a test
## can remove it.
static func install() -> Translation:
	var translation := Translation.new()
	translation.locale = LOCALE
	for key: String in CATALOGUE:
		translation.add_message(key, CATALOGUE[key])
	TranslationServer.add_translation(translation)
	TranslationServer.set_locale(LOCALE)
	return translation
