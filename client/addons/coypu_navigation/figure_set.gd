class_name FigureSet
extends RefCounted
## The figures of one place, as [LiveFigures] gives them (T-328). NAN, or an empty text, is a value that does not exist; [FigureText] writes
## it as a dash. The desktop's card, the panel in VR and the cab's display show these and calculate none.

## Whether they are the train's, or those of the nearest place on a track.
var of_train := false
## The train's run was computed or attached before its track or the project changed: its speed, acceleration and stops are of before, while the
## figures of the track are of now.
var run_is_old := false
## The track, its name, and how far the asked place lies from it, in metres; an empty id when there is none.
var alignment_id := ""
var track_name := ""
var offset_m := NAN
var station_m := NAN
var speed_ms := NAN
var accel_ms2 := NAN
## The gradient as a ratio, positive for a climb. Along the travel for a train, along the chainage for a place.
var gradient := NAN
## INF on a straight.
var radius_m := NAN
## +1 for a curve to the left, -1 to the right, 0 on a straight; as [member gradient] along the travel or the chainage.
var turn := 0
var cant_mm := NAN
## The tier [member cant_mm] was designed for, where the track itself has no cant anywhere; "" for the track's own.
var cant_tier := ""
## Positive for a deficiency, negative for an excess.
var deficiency_mm := NAN
## [member deficiency_mm] is without any cant: neither the track nor a design has one.
var without_cant := false
var permitted_kmh := NAN
var has_next_stop := false
var next_stop := ""
var next_stop_m := NAN
var next_stop_s := NAN
## The train stands at [member next_stop].
var at_stop := false
## The height of the track.
var height_m := NAN
var easting := NAN
var northing := NAN


func is_empty() -> bool:
	return alignment_id.is_empty()
