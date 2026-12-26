class_name DataText
extends RefCounted
## Shows text that comes from the project's data: the name of an alignment, a variant, a source or a rule, as the user wrote it.
##
## The engine translates the text of every control by the catalogue, so an alignment named "Track" would read "Kolej" in Czech. Such a
## name goes to its control through this class, which turns that translation off for it (T-315). A text of the app itself goes through
## `tr()`. `tests/unit/test_data_text.gd` finds a name that is shown without this class.


## Sets the text of a label or a button to `text`, which stays as it is in every language.
static func show(control: Control, text: String) -> void:
	control.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	control.set(&"text", text)


## Adds an item named `text` to an [OptionButton] or a [PopupMenu]. The control's other items must be translated already, as every text
## that went through `tr()` is.
static func add_item(picker: Node, text: String, id: int = -1) -> void:
	picker.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	picker.call(&"add_item", text, id)


## Sets the text of one cell of a [Tree] row.
static func set_cell(item: TreeItem, column: int, text: String) -> void:
	item.set_auto_translate_mode(column, Node.AUTO_TRANSLATE_MODE_DISABLED)
	item.set_text(column, text)


## A billboard label of the 3D view.
static func show_3d(label: Label3D, text: String) -> void:
	label.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	label.text = text
