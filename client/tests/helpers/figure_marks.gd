class_name FigureMarks
extends RefCounted
## The figures with their longest words (T-328), for the tests of what fits the desktop's card and the panel in VR.


## A figure of every kind that carries a mark, and the title of a stale run.
static func marked(state: String) -> FigureSet:
	var figures := FigureSet.new()
	figures.of_train = true
	figures.run_is_old = true
	figures.alignment_id = "a"
	figures.cant_mm = 150.0
	figures.deficiency_mm = -235.0 if state == "excess" else 235.0
	figures.cant_tier = "" if state == "without" else "I150"
	figures.without_cant = state == "without"
	return figures


## The words of `label` fit it without being cut.
static func fits(label: Label) -> bool:
	if label.autowrap_mode != TextServer.AUTOWRAP_OFF:
		return label.get_visible_line_count() == label.get_line_count()
	return label.get_theme_font(&"font").get_string_size(label.text, HORIZONTAL_ALIGNMENT_LEFT, -1, label.get_theme_font_size(&"font_size")).x <= label.size.x + 0.5
