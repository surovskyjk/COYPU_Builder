class_name PlanText
extends RefCounted
## The words of the service plans (T-295): a train's name, a run's line in a list and a mark's sentence.

const IDENTITY_SEPARATOR := " · "


## A run as the plan's dialog lists it: its name, else its vehicle's, with its tier, pattern and direction.
static func run_label(summary: Dictionary) -> String:
	var parts := PackedStringArray()
	var name := _text(summary, "name")
	if name.is_empty():
		var trainset: Variant = Session.trainset(_text(summary, "trainset_id"))
		name = String((trainset as Dictionary).get("name", "")) if trainset is Dictionary else ""
	parts.append(name if not name.is_empty() else TranslationServer.translate("Run"))
	var identity := TimelineBar.identity_text(summary)
	parts.append(identity if not identity.is_empty() else TimelineBar.direction_text(int(summary.get("direction", 1))))
	return IDENTITY_SEPARATOR.join(parts)


## A train's name: its service's, else "Service 2", and with several trains which one, as in "Local 3".
static func train_name(service: Dictionary, index: int, repeat: int) -> String:
	var name := service_name(service, index)
	if int(service.get("trains", 1)) < 2:
		return name
	return TranslationServer.translate("%s, train %s") % [name, Fmt.count(repeat + 1)]


static func service_name(service: Dictionary, index: int) -> String:
	var name := String(service.get("name", ""))
	return name if not name.is_empty() else TranslationServer.translate("Service %s") % Fmt.count(index + 1)


## What a mark is, without its time: the words beside the time's link.
static func mark_words(mark: Dictionary) -> String:
	if String(mark["kind"]) == PlanDiagram.MEET:
		return TranslationServer.translate("meet on one track")
	return TranslationServer.translate("only %s s apart") % Fmt.number(float(mark["gap_s"]), 0)


## The mark's whole sentence.
static func mark_tip(mark: Dictionary, trains: Array[PlanTrain]) -> String:
	var a := trains[int(mark["a"])].name
	var b := trains[int(mark["b"])].name
	var place := Fmt.station(float(mark["distance"]))
	if String(mark["kind"]) == PlanDiagram.MEET:
		return TranslationServer.translate("%s and %s meet at %s, where there is no second track.") % [a, b, place]
	return TranslationServer.translate("%s runs %s s behind %s at %s.") % [b, Fmt.number(float(mark["gap_s"]), 0), a, place]


static func _text(summary: Dictionary, key: String) -> String:
	var value: Variant = summary.get(key)
	return String(value).strip_edges() if value is String else ""
