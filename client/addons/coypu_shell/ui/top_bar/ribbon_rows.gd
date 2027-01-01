class_name RibbonRows
extends RefCounted
## Where every command stands in the ribbon (T-347): the tabs, the groups between hairlines, and what is in the menus. This is the one place
## of the arrangement; the commands themselves come from [method Ribbon.default_commands] and from the addons ([method Ribbon.add_group]).
## A command that is not there, because its addon is not loaded, is left out.
##
## An entry of a group is
## - an id: the command's own button,
## - `{"front": id, "more": [...]}`: the button and an arrow beside it, which opens the rest,
## - `{"menu": name, "of": [...]}`: a menu of [method menus],
## - `{"copy": id}`: a command that has its place on another tab and is shown here as well.
##
## A list of a menu holds ids, `{"heading": text}` and `{"options": id, "kinds": [...]}`, which lists the choices of an [OptionButton].

const LINE := {"heading": ""}


static func tabs() -> Dictionary:
	return {
		Ribbon.TAB_HOME: [
			[
				Ribbon.CMD_FILE_NEW,
				{"front": Ribbon.CMD_FILE_OPEN, "more": [Ribbon.CMD_FILE_RECENT, Ribbon.CMD_FILE_OPEN_RUN]},
				{"front": Ribbon.CMD_FILE_SAVE, "more": [Ribbon.CMD_FILE_SAVE_AS, Ribbon.CMD_FILE_PACK]},
			],
			[
				{"front": Ribbon.CMD_IMPORT_SOURCES, "more": [Ribbon.CMD_IMPORT_PACK, Ribbon.CMD_IFC_IMPORT_ALIGNMENTS]},
				Ribbon.CMD_REFERENCES,
				{"menu": &"export", "of": [
					Ribbon.CMD_EXPORT_ENVELOPE, LINE, Ribbon.CMD_IFC_EXPORT, Ribbon.CMD_GLTF_EXPORT, Ribbon.CMD_MODEL_DXF, LINE, Ribbon.CMD_SETTING_OUT,
					Ribbon.CMD_SHEETS_EXPORT, &"quantities.export", &"review.bcf_export",
				]},
			],
			[{"menu": &"variants", "of": [{"options": &"variant.choose"}, LINE, &"variant.manage", Ribbon.CMD_STAGES]}],
			[Ribbon.CMD_SETTINGS, &"app.help"],
		],
		Ribbon.TAB_CONSTRUCT: [
			[
				Ribbon.CMD_EDIT_DESIGN, Ribbon.CMD_DRAW_DESIGN, Ribbon.CMD_ADD_PARALLEL,
				{"menu": &"table", "of": [Ribbon.CMD_IMPORT_CSV, Ribbon.CMD_EXPORT_CSV]},
				Ribbon.CMD_CAMERA_PLAN,
			],
			[
				{"front": Ribbon.CMD_JUNCTION_TURNOUT, "more": [
					{"options": &"junction.family", "kinds": ["turnout", "symmetrical_turnout"]}, LINE, Ribbon.CMD_JUNCTION_IMPORT_FAMILY]},
				{"front": Ribbon.CMD_JUNCTION_CROSSOVER, "more": [
					Ribbon.CMD_JUNCTION_SCISSORS, {"options": &"junction.family", "kinds": ["crossover", "scissors"]}]},
				{"front": Ribbon.CMD_JUNCTION_DIAMOND, "more": [
					Ribbon.CMD_JUNCTION_SLIP, {"options": &"junction.family", "kinds": ["diamond", "single_slip", "double_slip"]}]},
				Ribbon.CMD_TOPOLOGY_VALIDATE,
			],
			[Ribbon.CMD_BUILD_CORRIDOR, Ribbon.CMD_CROSS_SECTION],
		],
		Ribbon.TAB_MODEL: [
			[Ribbon.CMD_SELECT, Ribbon.CMD_MEASURE],
			[
				Ribbon.CMD_LIBRARY,
				{"front": Ribbon.CMD_PLACE, "more": [Ribbon.CMD_ARRAY, Ribbon.CMD_SCATTER, LINE, Ribbon.CMD_IMPORT_MODEL]},
				Ribbon.CMD_ADD_LABEL,
				{"menu": &"snap", "of": [Ribbon.CMD_SNAP_TRACK, Ribbon.CMD_SNAP_ATTACH, LINE, Ribbon.CMD_SNAP_HEIGHT]},
			],
			[
				Ribbon.CMD_PLACE_STRUCTURE,
				{"front": &"system.platform", "more": [&"system.platform_furniture"]},
				{"front": &"system.signals", "more": [&"system.signs", &"system.posts"]},
				{"front": &"system.catenary", "more": [&"system.trolleybus"]},
				&"system.crossing",
				{"menu": &"cables", "of": [&"cables.route", &"cables.connect", LINE, &"cables.scheme", &"cables.table"]},
				{"menu": &"drainage", "of": [&"drainage.draw", &"drainage.sections", LINE, &"drainage.table"]},
				&"system.rerun",
			],
			[{"menu": &"ifc", "of": [Ribbon.CMD_IFC_EXPORT, Ribbon.CMD_GLTF_EXPORT, Ribbon.CMD_SETTING_OUT, LINE, Ribbon.CMD_IFC_IMPORT_ALIGNMENTS]}],
		],
		Ribbon.TAB_REVIEW: [
			[&"checks.run", {"menu": &"rules", "of": [{"options": &"checks.packs"}]}, &"checks.issues"],
			[{"menu": &"topics", "of": [&"review.topics", &"review.add_topic", LINE, &"review.bcf_import", &"review.bcf_export"]}],
			[
				{"menu": &"quantities", "of": [
					&"quantities.compute", &"quantities.table", LINE, &"quantities.rules", &"quantities.wbs", &"quantities.export"]},
				{"menu": &"prices", "of": [{"options": &"quantities.prices"}]},
			],
			[{"copy": Ribbon.CMD_MEASURE}],
		],
		Ribbon.TAB_ANIMATE: [
			[Ribbon.CMD_RUNS_COMPUTE, {"copy": Ribbon.CMD_FILE_OPEN_RUN}],
			[&"run.livery"],
			[Ribbon.CMD_OUTPUT],
		],
		Ribbon.TAB_DRAWINGS: [
			[Ribbon.CMD_SHEETS, Ribbon.CMD_SHEETS_GENERATE, Ribbon.CMD_SHEETS_NEW_SHEET],
			[Ribbon.CMD_SHEETS_EXPORT, Ribbon.CMD_MODEL_DXF],
			[Ribbon.CMD_SHEETS_IMPORT_TEMPLATE],
		],
	}


## The commands at the right end of every tab.
const END: Array[StringName] = [Ribbon.CMD_LOOK, &"vr.enter", &"vr.leave"]


## The menus that are no command themselves: `{name: {"title", "icon", "tip"}}`. Without an icon a menu has its first command's.
static func menus() -> Dictionary:
	return {
		&"export": _menu(TranslationServer.translate("Export", "ribbon menu"), "drawing_export",
			TranslationServer.translate("Write the project, its model, its drawings or its tables to files for other programs.")),
		&"variants": _menu(TranslationServer.translate("Variants"), "variants",
			TranslationServer.translate("Choose the variant you edit, or create, compare and delete variants and stages.")),
		&"table": _menu(TranslationServer.translate("Table", "ribbon menu"), "table",
			TranslationServer.translate("Read or write the points of a design as a CSV table.")),
		&"snap": _menu(TranslationServer.translate("Snap", "ribbon menu"), "snap_track",
			TranslationServer.translate("What the pointer snaps to, and the height an object is placed at.")),
		&"cables": _menu(TranslationServer.translate("Cables"), "",
			TranslationServer.translate("Draw cable routes, connect objects to a cabinet, and show the wiring scheme.")),
		&"drainage": _menu(TranslationServer.translate("Drainage"), "",
			TranslationServer.translate("Draw pipes, drains, ditches and manholes, or take the ditches of a corridor.")),
		&"ifc": _menu(TranslationServer.translate("IFC"), "ifc_export",
			TranslationServer.translate("Export the project as an IFC 4.3 or a glTF file, write a setting-out table, or import the alignments of an IFC file.")),
		&"rules": _menu(TranslationServer.translate("Rules", "ribbon menu"), "rules",
			TranslationServer.translate("The rule pack the designs are checked against.")),
		&"topics": _menu(TranslationServer.translate("Topics", "ribbon menu"), "radial_topic",
			TranslationServer.translate("Notes on the model with a view and a picture, and their exchange as BCF.")),
		&"quantities": _menu(TranslationServer.translate("Quantities"), "quantities",
			TranslationServer.translate("Measure the active variant, show its table and export it.")),
		&"prices": _menu(TranslationServer.translate("Price list", "ribbon menu"), "prices",
			TranslationServer.translate("The price list the estimate is priced with.")),
	}


## The tab where a command has its place, or &"". A copy and an entry of the menu Export ▾ do not count when another tab has the command.
static func tab_of(id: StringName) -> StringName:
	var also := &""
	var found := tabs()
	for tab: StringName in found:
		for group: Array in found[tab]:
			for entry: Variant in group:
				if ids_of(entry).has(id):
					if entry is Dictionary and (entry.has("copy") or entry.get("menu") == &"export"):
						also = tab
					else:
						return tab
	return also


## The ids an entry holds, those of its menu included.
static func ids_of(entry: Variant) -> Array[StringName]:
	var out: Array[StringName] = []
	if not entry is Dictionary:
		out.append(entry)
		return out
	for key: String in ["front", "copy", "options"]:
		if entry.has(key):
			out.append(entry[key])
	for inner: Variant in entry.get("more", entry.get("of", [])):
		out.append_array(ids_of(inner))
	return out


static func _menu(title: String, icon: String, tip: String) -> Dictionary:
	return {"title": title, "icon": icon, "tip": tip}
