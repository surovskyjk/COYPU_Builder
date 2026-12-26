extends GdUnitTestSuite
## Names from the project's data are never translated (T-315): the class [DataText], and a search of the client for a name that is
## shown without it.

const ROOTS: Array[String] = ["res://addons", "res://scene"]
## A line that shows a text: the property or the call, and what it is given.
const SHOWS := "(\\.text = |(?<!DataText)\\.add_item\\(|\\.set_text\\(|\\.set_item_text\\()(.*)$"
## The text itself is a name of the data: `String(x.get("name", …))` or `String(x["name"])` stands first, with no text of the app
## around it.
const NAMES := "^(\\w+, )?(String\\()?[\\w.()\"\\[\\] ]*?(\\.get\\(\"(name|title)\"|\\[\"(name|title)\"\\])"

## A name the app itself gives: `file:reason`. The text of a [LineEdit] is never translated, so those are found by their field.
const ALLOWED := {
	"coypu_shell/ui/layers_panel/layers_panel.gd": "the layers of the app, whose names are its own words",
	"coypu_sheets/table_options_panel.gd": "the columns of a table, whose words are the app's own",
	"coypu_labels/label_store.gd": "a [LabelItem], which is no control: the view draws its text itself",
}


func after_test() -> void:
	TranslationServer.set_locale("en")


func test_a_name_that_is_a_word_of_the_catalogue_stays_in_czech() -> void:
	TranslationServer.set_locale("cs")
	assert_str(TranslationServer.translate("Track")).is_equal("Kolej")
	var plain: Label = auto_free(Label.new())
	plain.text = "Track"
	assert_str(plain.atr(plain.text)).is_equal("Kolej")
	var label: Label = auto_free(Label.new())
	DataText.show(label, "Track")
	assert_str(label.text).is_equal("Track")
	assert_str(label.atr(label.text)).is_equal("Track")


func test_a_picker_and_a_row_keep_the_name() -> void:
	TranslationServer.set_locale("cs")
	var picker: OptionButton = auto_free(OptionButton.new())
	DataText.add_item(picker, "Track", 7)
	assert_str(picker.get_item_text(0)).is_equal("Track")
	assert_int(picker.get_item_id(0)).is_equal(7)
	assert_bool(picker.can_auto_translate()).is_false()
	assert_bool(picker.get_popup().can_auto_translate()).is_false()
	var tree: Tree = auto_free(Tree.new())
	var row := tree.create_item()
	DataText.set_cell(row, 0, "Track")
	assert_str(row.get_text(0)).is_equal("Track")
	assert_int(row.get_auto_translate_mode(0)).is_equal(Node.AUTO_TRANSLATE_MODE_DISABLED)
	var sign: Label3D = auto_free(Label3D.new())
	DataText.show_3d(sign, "Track")
	assert_bool(sign.can_auto_translate()).is_false()


func test_every_name_of_the_data_is_shown_through_data_text() -> void:
	var found := PackedStringArray()
	var files := PackedStringArray()
	for root: String in ROOTS:
		_collect(root, files)
	assert_int(files.size()).is_greater(300)
	for path: String in files:
		found.append_array(names_shown_plainly(path, FileAccess.get_file_as_string(path)))
	assert_str("\n".join(found)).is_empty()


## The search itself: it finds each of the three ways, and lets a line edit, a text of `tr()` and [DataText] pass.
func test_the_search_finds_a_plain_name() -> void:
	var source := "\n".join([
		"var _name := LineEdit.new()",
		"\t_label.text = String(entry.get(\"name\", \"\"))",
		"\t_pick.add_item(String(variant[\"name\"]), 3)",
		"\titem.set_text(COL_NAME, String(stage.get(\"name\", \"\")))",
		"\t_name.text = String(entry.get(\"name\", \"\"))",
		"\t_label.text = tr(\"Path: %s\") % String(entry.get(\"name\", \"\"))",
		"\tDataText.show(_label, String(entry.get(\"name\", \"\")))",
	])
	assert_int(names_shown_plainly("res://addons/coypu_x/x.gd", source).size()).is_equal(3)


static func names_shown_plainly(path: String, source: String) -> PackedStringArray:
	var out := PackedStringArray()
	for allowed: String in ALLOWED:
		if path.ends_with(allowed):
			return out
	var shows := RegEx.create_from_string(SHOWS)
	var names := RegEx.create_from_string(NAMES)
	var lines := source.split("\n")
	for index: int in lines.size():
		var line := lines[index].strip_edges()
		var shown := shows.search(line)
		if line.begins_with("#") or shown == null or names.search(shown.get_string(2)) == null:
			continue
		var field := line.get_slice(".text", 0)
		if line.begins_with(field + ".text") and _is_line_edit(source, field):
			continue
		out.append("%s:%d: %s: show a name of the data through DataText" % [path, index + 1, line])
	return out


static func _is_line_edit(source: String, field: String) -> bool:
	return RegEx.create_from_string("\\b%s\\b(: LineEdit| :?= (LineEdit|TextEdit)\\.new)" % field).search(source) != null


static func _collect(folder: String, into: PackedStringArray) -> void:
	for name: String in DirAccess.get_directories_at(folder):
		if folder != "res://addons" or name.begins_with("coypu_"):
			_collect(folder.path_join(name), into)
	for name: String in DirAccess.get_files_at(folder):
		if name.ends_with(".gd"):
			into.append(folder.path_join(name))
