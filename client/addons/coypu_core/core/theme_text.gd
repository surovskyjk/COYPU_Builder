class_name ThemeText
extends RefCounted
## The colours of hint, error, warning, success and muted text (T-301). They live in the two interface themes, as `Label` type
## variations with at least 4.5 : 1 on every panel. A label takes one with [member Control.theme_type_variation], so it follows its theme
## by itself; a tree's or a list's item reads one with [method colour], again at each `NOTIFICATION_THEME_CHANGED`.
## Read it from the control that takes that notification: its children still give the last theme's colours then.

const MUTED := &"MutedLabel"
const HINT := &"HintLabel"
const ERROR := &"ErrorLabel"
const WARNING := &"WarningLabel"
const SUCCESS := &"SuccessLabel"
const KINDS: Array[StringName] = [MUTED, HINT, ERROR, WARNING, SUCCESS]

## For the small cards over the 3D view, which stay dark in both styles and have no theme of the app's.
static var ON_DARK_ERROR := CoypuLook.dark(&"error")
static var ON_DARK_WARNING := CoypuLook.dark(&"warning")


## The colour of text of `kind` in the theme `control` has now, or that theme's plain text where it names none.
static func colour(control: Control, kind: StringName) -> Color:
	return control.get_theme_color(&"font_color", kind if control.has_theme_color(&"font_color", kind) else &"Label")


## Writes `text` on a label that says an error, a warning or a success, and hides it without one, because the sign these labels carry
## never stands without words (T-354).
static func say(label: Label, text: String) -> void:
	label.text = text
	label.visible = not text.is_empty()
