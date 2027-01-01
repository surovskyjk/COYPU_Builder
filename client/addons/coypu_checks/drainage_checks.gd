class_name DrainageChecks
extends RefCounted
## The names and the sentences of the drainage's checks in the check run (T-330, contract 7). [ChecksSession] reads them beside its own,
## as [CableChecks]'s, so an issue of the drainage shows in the issue list and in the report as any other does. Every value is the
## backend's; `name` is the name of the pipe, the ditch or the manhole.

const KEY_PREFIX := "check."
const IDS: Array[String] = [
	"drainage.no_outlet", "drainage.loop", "drainage.runs_back", "drainage.low_point", "drainage.above_ground", "drainage.cut_by_structure",
	"drainage.lost_track", "drainage.no_corridor", "drainage.no_ditch",
]
## The checks that measure something; the others have no value to show.
const WITH_VALUE: Array[String] = ["drainage.runs_back", "drainage.low_point", "drainage.above_ground"]


## Whether `check` (a check's id, or an issue's key) is one of the network's. `drainage.gradient`, the ditch of a section, is not.
static func is_drainage(check: String) -> bool:
	return IDS.has(check.trim_prefix(KEY_PREFIX))


static func has_no_value(check: String) -> bool:
	return is_drainage(check) and not WITH_VALUE.has(check)


## The sentence template of a check's key, or "" for a check that is not one of these.
static func template_of(key: String) -> String:
	match key.trim_prefix(KEY_PREFIX):
		"drainage.no_outlet":
			return TranslationServer.translate("The water of {name} has no way out")
		"drainage.loop":
			return TranslationServer.translate("The water of {name} runs round in a circle")
		"drainage.runs_back":
			return TranslationServer.translate("{name} rises in the direction of flow")
		"drainage.low_point":
			return TranslationServer.translate("Water stands at {name}")
		"drainage.above_ground":
			return TranslationServer.translate("{name} comes out of the ground")
		"drainage.cut_by_structure":
			return TranslationServer.translate("{name} is cut by {structure}")
		"drainage.lost_track":
			return TranslationServer.translate("{name} has lost its track, its station or its structure")
		"drainage.no_corridor":
			return TranslationServer.translate("The levels of the ditches of {track} are not known, since its corridor is not built")
		"drainage.no_ditch":
			return TranslationServer.translate("The section has no ditch at {name}")
	return ""


## The name of a check, or the check's id when it is not one of these.
static func title(check: String) -> String:
	match check:
		"drainage.no_outlet":
			return TranslationServer.translate("Drainage without an outlet")
		"drainage.loop":
			return TranslationServer.translate("Drainage that runs in a circle")
		"drainage.runs_back":
			return TranslationServer.translate("Drainage that rises in the direction of flow")
		"drainage.low_point":
			return TranslationServer.translate("Low points where water stands")
		"drainage.above_ground":
			return TranslationServer.translate("Pipes and manholes out of the ground")
		"drainage.cut_by_structure":
			return TranslationServer.translate("Drainage cut by a structure")
		"drainage.lost_track":
			return TranslationServer.translate("Drainage that lost its track")
		"drainage.no_corridor":
			return TranslationServer.translate("Ditches without a built corridor")
		"drainage.no_ditch":
			return TranslationServer.translate("Drainage where the section has no ditch")
	return check
