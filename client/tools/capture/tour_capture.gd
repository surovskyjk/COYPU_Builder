class_name TourCapture
extends RefCounted
## The pictures of the tutorial (T-323, scenarios `tour_*`), driven by [CaptureDriver]: for each `{name, lesson, step}` it goes through the
## lesson as *Show me* does, and takes the picture once the step's card stands still. `start` is the name of a picture of the Start card
## before the first lesson.

const CHECK := "tour"
const STEP_WAIT_SEC := 150.0

var _driver: CaptureDriver


func _init(driver: CaptureDriver) -> void:
	_driver = driver


## Coroutine. The scene is made new as a lesson opens a project, so everything is asked of the scene of the moment.
func run(block: Dictionary) -> void:
	_main().shell().apply_preset(StringName(block.get("preset", "engineering")))
	_main().shell().set_chrome_visible(true)
	_main().set_first_look(true)
	await _driver._frames(40)
	if block.has("start"):
		await _driver._shot_png(String(block["start"]), CHECK)
	for picture: Dictionary in block["pictures"]:
		if not await _reach(String(picture["lesson"]), String(picture["step"])):
			_driver._errors.append("tour: %s was not reached: %s" % [picture, _tour().card().shown_model()])
			return
		await _driver._frames(90)
		_driver._record_check(CHECK, String(picture["name"]) + "_card", _tour().card().is_visible_in_tree(), {"text": _tour().card().shown_model().get("text", "")})
		await _driver._shot_png(String(picture["name"]), CHECK)


func _reach(lesson: String, step: String) -> bool:
	if GuidedTour.lesson_id() != lesson:
		_tour().start(lesson)
		await _driver._frames(10)
		var home: bool = TourLessons.lesson(lesson).get("works_in", "") == "practice" and lesson != "own_line"
		if home and not GuidedTour.is_practice(Session.project_id()):
			_tour().prepare()
			if not await _until(func() -> bool: return _scene_is_there() and _tour().is_at_home() and _tour().registry().holds("corridor.built")):
				return false
		elif home and not _tour().registry().holds("corridor.built"):
			await _tour().registry().run("take_section")
	while String(_tour().current_step().get("id", "")) != step:
		var at := GuidedTour.step_index()
		if GuidedTour.is_done() or at >= TourLessons.steps(lesson).size():
			return false
		var now: Dictionary = _tour().current_step()
		if now.has("show_me") and now.has("until"):
			_tour().show_me()
			if not await _until(func() -> bool: return _scene_is_there() and GuidedTour.step_index() != at):
				return false
			await _until(func() -> bool: return _scene_is_there() and not _tour().is_busy())
		else:
			_tour().next()
		await _driver._frames(20)
	return true


func _until(condition: Callable) -> bool:
	var deadline := Time.get_ticks_msec() + int(STEP_WAIT_SEC * 1000.0)
	while not bool(condition.call()):
		if Time.get_ticks_msec() > deadline:
			return false
		await _driver.get_tree().process_frame
	return true


func _scene_is_there() -> bool:
	var scene := _main()
	if scene != null and scene.is_node_ready():
		scene.shell().project_files().set_prompt_override(func(_name: String) -> StringName: return UnsavedChangesDialog.CHOICE_DISCARD)
	return scene != null and scene.is_node_ready() and scene.has_method("tour") and scene.tour() != null


func _main() -> Node:
	return _driver.get_tree().current_scene


func _tour() -> GuidedTour:
	return _main().tour().tour()
