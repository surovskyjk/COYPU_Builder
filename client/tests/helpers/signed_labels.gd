class_name SignedLabels
extends RefCounted
## The labels with a sign of a state under a node (T-354), for the rule that a sign never stands without words.


## The paths of the labels that would draw a sign and have no words, those in closed windows and panels too.
static func without_words(root: Node) -> PackedStringArray:
	var found := PackedStringArray()
	for node: Node in root.find_children("*", "Label", true, false):
		var label := node as Label
		if label.visible and label.text.is_empty() and [ThemeText.ERROR, ThemeText.WARNING, ThemeText.SUCCESS].has(label.theme_type_variation):
			found.append(str(root.get_path_to(label)))
	return found
