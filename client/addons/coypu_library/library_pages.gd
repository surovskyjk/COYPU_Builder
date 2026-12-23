class_name LibraryPages
extends TabContainer
## The Library's two pages (T-278): Items, which is the [LibraryPanel], and Materials, the [MaterialsPage].

const ITEMS := 0
const MATERIALS := 1


func _init(items: Control, materials: Control) -> void:
	name = "LibraryPages"
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_child(items)
	add_child(materials)
	set_tab_title(ITEMS, tr("Items"))
	set_tab_title(MATERIALS, tr("Materials"))


func show_page(index: int) -> void:
	current_tab = index
