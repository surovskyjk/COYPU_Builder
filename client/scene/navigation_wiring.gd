class_name NavigationWiring
extends Node
## The composition root's part of the map and the figures (T-328): what they show, the card in the 3D view, its key N, and where a click on the map
## takes the view.

## The height of the plan view's compass and its buttons, at the top right.
const PLAN_FURNITURE_PX := 110.0
## The part of the view's width on each side of its middle half, and how far over the desk the card ends.
const SIDE_SHARE := 0.25
const OVER_DESK_PX := 8.0
## The room over the desk is told in steps, so that looking round does not place the card in every frame.
const ROOM_STEP_PX := 8.0

var _main: Node
var _shell: UiShell
var _navigation := Navigation.new()
var _card := NavigationCard.new()
var _tool_works := Callable()
## In VR, the user's place there; else null.
var _view_in_vr := Callable()
var _pill_shown := false


func setup(main: Node, shell: UiShell, terrain: TerrainField, structures: Callable) -> void:
	name = "NavigationWiring"
	_main = main
	_shell = shell
	add_child(_navigation)
	_navigation.setup(shell.settings(), terrain, {"lines": _lines, "structures": structures, "playback": main.playback, "view": _place})
	_card.setup(_navigation, shell, func() -> float:
		if _is_in_cab():
			var pill := _tour_pill()
			return pill.size.y + GuidedTour.PILL_EDGE_PX if pill != null else 0.0
		return maxf(0.0, PLAN_FURNITURE_PX - shell.view_bar_px()) if main.camera_manager().mode() == CameraManager.Mode.PLAN else 0.0)
	main.camera_manager().mode_changed.connect(func(_mode: CameraManager.Mode) -> void: shell.place_corner_card())
	_card.place_chosen.connect(go_to)
	shell.set_corner_card(_card)
	var xr: XrSession = main.xr_session()
	xr.rig().set_navigation(_navigation)
	_view_in_vr = func() -> NavPlace: return xr.rig().nav_place() if xr.is_in_vr() else null


func navigation() -> Navigation:
	return _navigation


func card() -> NavigationCard:
	return _card


## A tool that takes the pointer in the 3D view has the whole view: the card folds to its button until the tool has ended. So it does while the tutorial's
## card has no other place than over it. In the cab the card keeps off the desk.
func _process(_delta: float) -> void:
	_card.set_in_cab(_is_in_cab(), _cab_room() if _is_in_cab() else Vector2.INF)
	if _pill_shown != (_tour_pill() != null):
		_pill_shown = not _pill_shown
		_shell.place_corner_card()
	_card.set_aside(_tool_works.is_valid() and _tool_works.call() or _is_under_the_tour())


func _is_in_cab() -> bool:
	return _main.camera_manager().mode() == CameraManager.Mode.CAB and not _main.xr_session().is_in_vr()


## What the upper right corner has in the cab: the width beside the middle half of the view, and the height over the desk there.
func _cab_room() -> Vector2:
	var view := _shell.view_rect().size
	var free := _shell.corner_room()
	var from := view.x * (1.0 - SIDE_SHARE)
	var ride: CabRide = _main.cab_ride()
	var desk := ride.desk_top(1.0 - SIDE_SHARE, free.end.x / maxf(view.x, 1.0)) * view.y
	return Vector2(free.end.x - from, floorf((desk - OVER_DESK_PX - free.position.y) / ROOM_STEP_PX) * ROOM_STEP_PX)


## The tutorial's small button while it shows: it stands in the same corner as the card in the cab.
func _tour_pill() -> Button:
	var wiring: TourWiring = _main.tour()
	return wiring.tour().pill() if wiring != null and wiring.tour().pill().visible else null


func _is_under_the_tour() -> bool:
	var wiring: TourWiring = _main.tour()
	if wiring == null or not wiring.tour().card().is_visible_in_tree():
		return false
	return wiring.tour().card().get_global_rect().intersects(_card.claimed_rect())


func set_tool_check(works: Callable) -> void:
	_tool_works = works


func _place() -> NavPlace:
	var in_vr: NavPlace = _view_in_vr.call() if _view_in_vr.is_valid() else null
	if in_vr != null:
		return in_vr
	var driven: PlaybackController = _main.playback()
	return NavPlace.of_desktop(_main.camera_manager(), driven != null and driven.is_bound())


## The tracks and roads as the 3D view draws them: the one edited has its own table.
func _lines() -> Array:
	var out := []
	var edited: String = _main.annotated_alignment_id()
	var driven: PlaybackController = _main.playback()
	var ridden := driven.alignment_id() if driven != null and driven.is_bound() else ""
	for entry: Dictionary in Session.alignments():
		var id := String(entry.get("alignment_id", ""))
		var table: AlignmentTable = _main.annotated_table() if id == edited else null
		if table == null:
			table = _main.drawn_table(id)
		if table == null and id == ridden:
			table = LiveFigures.bound_table(driven)
		if table != null and table.row_count() > 1:
			out.append({"id": id, "name": String(entry.get("name", "")), "road": RoadStrips.is_road_mode(String(entry.get("mode", ""))), "table": table})
	return out


## Moves the view to the plan's point `at`. A point on a line within `reach_m` is the place on that line. The views that ride
## with the train, the cab and the one in front, go along its own track; from anywhere else, and off that track, the view that can look at any
## place goes there at the distance it has, within the bounds it keeps for a place.
func go_to(at: Vector2, reach_m: float) -> void:
	var cameras: CameraManager = _main.camera_manager()
	var driven: PlaybackController = _main.playback()
	var bound := driven != null and driven.is_bound()
	var place := _navigation.model.place_at(at, reach_m, driven.alignment_id() if bound else "")
	var track: NavTrack = place["track"]
	if cameras.mode() in [CameraManager.Mode.CAB, CameraManager.Mode.FRONT] and bound and track != null and track.id == driven.alignment_id():
		driven.seek_station(place["station"])
		return
	if cameras.mode() == CameraManager.Mode.PLAN:
		var plan := cameras.camera_for(CameraManager.Mode.PLAN).get_parent() as PlanViewMode
		if plan != null:
			plan.frame_point(place["at"], plan.view_size())
			return
	_shell.frame_point(place["at"])


func _unhandled_key_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key == null or not key.pressed or key.echo or key.keycode != KEY_N or key.get_modifiers_mask() != 0:
		return
	var region := _shell.focus_regions().current()
	if (region != UiShell.REGION_VIEW and region != UiShell.REGION_CORNER) or not _shell.shortcuts_allowed() \
			or _shell.shown_view_page() != UiShell.WORLD_PAGE or _navigation.model.tracks.is_empty():
		return
	if _card.is_aside():
		_card.open()
	elif _card.lacks_room():
		_shell.show_message(NavigationCard.no_room_text())
	else:
		_navigation.set_shown(not _navigation.is_shown())
	get_viewport().set_input_as_handled()
