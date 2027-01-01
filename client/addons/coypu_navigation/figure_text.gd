class_name FigureText
extends RefCounted
## The names and the words of the figures (T-328), in the user's language and number format. A value that does not exist is [constant DASH].

const CHAINAGE := &"chainage"
const SPEED := &"speed"
const PERMITTED := &"permitted"
const ACCELERATION := &"acceleration"
const GRADIENT := &"gradient"
const RADIUS := &"radius"
const CANT := &"cant"
const DEFICIENCY := &"deficiency"
const NEXT_STOP := &"next_stop"
const HEIGHT := &"height"
const COORDINATES := &"coordinates"
## Every figure, in the order it is shown in.
const ALL: Array[StringName] = [CHAINAGE, SPEED, PERMITTED, ACCELERATION, GRADIENT, RADIUS, CANT, DEFICIENCY, NEXT_STOP, HEIGHT, COORDINATES]
## The figures shown until the user chooses.
const DEFAULT: Array[StringName] = [CHAINAGE, SPEED, PERMITTED, GRADIENT, RADIUS, CANT, DEFICIENCY, NEXT_STOP]
## Figures whose value needs a whole line.
const WIDE: Array[StringName] = [NEXT_STOP, COORDINATES]
const DASH := "–"


## The name of a figure for the choice of figures.
static func name_of(id: StringName) -> String:
	match id:
		CHAINAGE:
			return TranslationServer.translate("Chainage")
		SPEED:
			return TranslationServer.translate("Speed")
		PERMITTED:
			return TranslationServer.translate("Track's permitted speed")
		ACCELERATION:
			return TranslationServer.translate("Acceleration")
		GRADIENT:
			return TranslationServer.translate("Gradient")
		RADIUS:
			return TranslationServer.translate("Curve")
		CANT:
			return TranslationServer.translate("Cant")
		DEFICIENCY:
			return TranslationServer.translate("Cant deficiency or excess")
		NEXT_STOP:
			return TranslationServer.translate("Next stop")
		HEIGHT:
			return TranslationServer.translate("Height")
		COORDINATES:
			return TranslationServer.translate("Coordinates")
	return ""


## The caption over the value: as [method name_of], but a balance of the cant is called what it is, a cant that the track does not have is
## called designed, the next stop has its name, and the track's permitted speed is named shortly.
static func caption(id: StringName, figures: FigureSet) -> String:
	if id == CANT and not figures.cant_tier.is_empty():
		return TranslationServer.translate("Designed cant")
	if id == DEFICIENCY:
		var excess := figures.deficiency_mm < 0.0
		if not figures.cant_tier.is_empty():
			return (TranslationServer.translate("Cant excess (designed, %s)") if excess
				else TranslationServer.translate("Cant deficiency (designed, %s)")) % figures.cant_tier
		if figures.without_cant:
			return TranslationServer.translate("Cant deficiency (without cant)")
		return TranslationServer.translate("Cant excess") if excess else TranslationServer.translate("Cant deficiency")
	if id == PERMITTED:
		return TranslationServer.translate("Permitted speed")
	if id == NEXT_STOP and figures.has_next_stop and not figures.next_stop.is_empty():
		return (TranslationServer.translate("Standing at %s") if figures.at_stop else TranslationServer.translate("Next stop: %s")) % figures.next_stop
	return name_of(id)


## The caption before the value in the desktop's narrow lines (T-348).
static func short_caption(id: StringName, figures: FigureSet) -> String:
	match id:
		PERMITTED:
			return TranslationServer.translate("Permitted", "short figure")
		RADIUS:
			return TranslationServer.translate("Curve", "short figure")
		DEFICIENCY:
			return TranslationServer.translate("Excess", "short figure") if figures.deficiency_mm < 0.0 else TranslationServer.translate("Deficiency", "short figure")
	return name_of(id)


## The next stop as a sentence.
static func stop_sentence(figures: FigureSet) -> String:
	if figures.has_next_stop and figures.at_stop:
		if figures.next_stop.is_empty():
			return TranslationServer.translate("The train stands at a stop")
		return TranslationServer.translate("The train stands at %s") % figures.next_stop
	if figures.has_next_stop and not figures.next_stop.is_empty():
		return "%s: %s" % [TranslationServer.translate("Next stop %s") % figures.next_stop, _next_stop(figures)]
	return "%s: %s" % [name_of(NEXT_STOP), _next_stop(figures)]


static func value(id: StringName, figures: FigureSet) -> String:
	match id:
		CHAINAGE:
			return Fmt.station(figures.station_m) if is_finite(figures.station_m) else DASH
		SPEED:
			return _speed(figures.speed_ms * 3.6)
		PERMITTED:
			return _speed(figures.permitted_kmh)
		ACCELERATION:
			return _signed(figures.accel_ms2, 2, "m/s²")
		GRADIENT:
			return _signed(figures.gradient * 1000.0, 1, "‰")
		RADIUS:
			return _curve(figures)
		CANT:
			if not is_finite(figures.cant_mm):
				return DASH
			var cant := "%s mm" % Fmt.number(figures.cant_mm, 0)
			return cant if figures.cant_tier.is_empty() else "%s (%s)" % [cant, figures.cant_tier]
		DEFICIENCY:
			return "%s mm" % Fmt.number(absf(figures.deficiency_mm), 0) if is_finite(figures.deficiency_mm) else DASH
		NEXT_STOP:
			return _next_stop(figures)
		HEIGHT:
			return Fmt.length_m(figures.height_m) if is_finite(figures.height_m) else DASH
		COORDINATES:
			if not is_finite(figures.easting):
				return DASH
			return "E %s  N %s" % [Fmt.number(figures.easting, 1), Fmt.number(figures.northing, 1)]
	return DASH


## A distance as one reads it on the way: "850 m", from 1 km up "1.25 km".
static func distance(metres: float) -> String:
	return "%s m" % Fmt.number(metres, 0) if metres < 999.5 else "%s km" % Fmt.number(metres / 1000.0, 2)


static func _speed(kmh: float) -> String:
	return "%s km/h" % Fmt.number(kmh, 0) if is_finite(kmh) else DASH


static func _signed(amount: float, decimals: int, unit: String) -> String:
	if not is_finite(amount):
		return DASH
	var text := Fmt.number(amount, decimals)
	var nought := text == Fmt.number(0.0, decimals)
	return "%s%s %s" % ["" if nought or text.begins_with(Fmt.MINUS) else "+", text, unit]


static func _curve(figures: FigureSet) -> String:
	if is_nan(figures.radius_m):
		return DASH
	if figures.turn == 0:
		return TranslationServer.translate("straight")
	var radius := Fmt.number(figures.radius_m, 0)
	return (TranslationServer.translate("%s m left") if figures.turn > 0 else TranslationServer.translate("%s m right")) % radius


static func _next_stop(figures: FigureSet) -> String:
	if not figures.has_next_stop:
		return DASH
	var time := Fmt.duration(figures.next_stop_s, true) if is_finite(figures.next_stop_s) else DASH
	return "%s · %s" % [distance(figures.next_stop_m), time]


## Whose figures `figures` are, as the title over them: the train's, or a place's with the track's name and how far it lies.
static func title(figures: FigureSet) -> String:
	if figures.of_train:
		return TranslationServer.translate("The train (run out of date)") if figures.run_is_old else TranslationServer.translate("The train")
	if figures.is_empty():
		return TranslationServer.translate("No track here")
	if figures.offset_m >= 10.0:
		return TranslationServer.translate("Nearest track, %s away") % distance(figures.offset_m)
	return TranslationServer.translate("On the track")


## What the title's tooltip says: the track's name, and why a stale run is named so.
static func title_tip(figures: FigureSet) -> String:
	if not figures.run_is_old:
		return figures.track_name
	var why := String(TranslationServer.translate(
		"The project changed after this run was made. The curve, the cant, the gradient and the height are those of the track now; the speed, the acceleration and the stops are the run's."))
	return why if figures.track_name.is_empty() else "%s\n%s" % [figures.track_name, why]
