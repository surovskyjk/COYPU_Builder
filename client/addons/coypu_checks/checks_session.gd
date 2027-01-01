class_name ChecksSession
extends Node
## The client's copy of the checks (T-190, ADR 0021 §4): the newest full run's issues, the live issues of each design command's reply
## merged over them, the rule packs and the active pack of each mode, and the full run as a job. It evaluates no rule: every issue,
## station, value, limit and severity it holds is the backend's, and what it adds is bookkeeping.
##
## - **The full result** is `checks.issues`, read again on `checks.updated` (sent when a run finishes) and after each run this client
##   starts. It names its revision; it is stale until a run of the current document revision finishes.
## - **Live results.** A design command's reply carries `checks.issues_in_span`, the issues that meet the command's span after its
##   change. The span is the reply's `spans` (an edit) or the whole design the command named (a create, a detach, a line speed). A
##   placement, generator or structure command's reply carries them too (T-203), with the station ranges it checked in `checks.ranges`
##   (the objects it touched, before and after, on every design they come near). Each such reply is kept as a patch, with its
##   revision: the issues of the full result that meet the patch's span go, and the patch's issues come in. A full result of a later
##   revision makes the patches before it unneeded, and they are dropped.
## - **The full run** is started by "Run checks", and by itself a moment after the revision moves while a pack is active (ADR 0021
##   §4: "whenever the revision moves"). One run at a time: a move during a run starts another when it ends. A cancel keeps the
##   previous result.
##
## Every reply to a request of the app passes [signal Backend.reply_received], so the live results arrive whichever panel sent the
## command. A test hands replies to [method apply_reply] and fakes the requests through [method set_request_override].

## The issues, the not-checked items or the staleness changed.
signal changed()
## The rule packs or the active packs changed.
signal packs_changed()
## A run started or ended, or its progress moved.
signal run_changed()
## An issue was chosen (Enter on a row of the list, or "Go to"): the composition root selects its object, moves the station cursor
## and frames the range; an object check's issue (T-203) selects and frames its object.
signal go_requested(issue: Dictionary)

const ERROR := "error"
const MAX_FINDING_LINES := 5
const WARNING := "warning"
const INFO := "info"
const SEVERITIES: Array[String] = [ERROR, WARNING, INFO]
const FAMILIES: Array[String] = ["alignment", "clearance", "clashes", "earthworks", "cables", "drainage"]
const BUILTIN := "builtin"
## The source of a rule pack shipped in a catalogue pack, with the sources of its values (T-285).
const BUNDLED := "bundled"
const DEFAULT_MODE := "heavy_rail"
const MODES: Array[String] = ["heavy_rail", "light_rail_tram", "trolleybus", "road_service"]
## The source the go-to names on [signal EventBus.station_hovered]: the profile and the plan view show it as a remote cursor.
const CURSOR_SOURCE := &"checks"
const HASH_DIGITS := 8
const AUTO_RUN_DELAY_S := 0.8
const RUN_TIMEOUT_SEC := 300.0
## How often a finished run reads its result: a read that a newer read overtook, or that the backend answered before the run's
## result was stored, is followed by one more (F125).
const RUN_FETCH_TRIES := 3
const OVERLAP_EPS_M := 1e-6
## The command families whose replies carry live checks: design commands (T-189), and placement, generator and structure commands
## (T-203).
const LIVE_PREFIXES: Array[String] = ["design.", "object.", "generator.", "structure.", "junction."]
## The checks of objects (T-203), and the arguments that name their objects.
const GAUGE_CHECK := "clearance.gauge"
const CLASH_CHECK := "clash.objects"
const OBJECT_ARGS: Array[String] = ["object", "a", "b"]
## The colours of the severities. Red and amber are T-144's diagnostics colours (over the limit, near it); info is blue.
static var SEVERITY_COLOURS := {
	ERROR: TrackDiagnostics.OVER_COLOUR,
	WARNING: TrackDiagnostics.AMBER_COLOUR,
	INFO: CoypuLook.anywhere(),
}

var _request := Callable()
var _base: Array[Dictionary] = []
var _base_revision := -1
var _has_base := false
var _fetched_stale := true
var _not_checked: Array[Dictionary] = []
var _run_packs: Array[Dictionary] = []
var _patches: Array[Dictionary] = []
var _applied: Array[Dictionary] = []
var _redone: Array[Dictionary] = []
var _reply_revision := -1
var _merged: Array[Dictionary] = []
var _known_revision := -1
var _rule_packs: Array[Dictionary] = []
var _active: Array[Dictionary] = []
var _job_id := ""
var _progress := Vector2i(0, -1)
var _last_error := ""
var _auto_delay := AUTO_RUN_DELAY_S
var _timer: Timer
var _rerun := false
var _fetch_generation := 0
var _packs_generation := 0
var _rules_date := ""  # T-289: the project's `rules.date`, "" when the checks read today's date
var _live_merges := 0
var _fetches := 0
## `(object_id) -> String`: an object's name as the client shows it (the composition root reads its object layer), "" when unknown.
static var _object_labels := Callable()


func _init() -> void:
	name = "ChecksSession"
	_timer = Timer.new()
	_timer.name = "AutoRun"
	_timer.one_shot = true
	_timer.timeout.connect(_on_auto_run_due)
	add_child(_timer)


func _ready() -> void:
	Backend.reply_received.connect(_on_reply_received)
	Backend.event_received.connect(_on_event)
	Backend.document_changed.connect(_on_document_changed)
	Backend.job_progress.connect(_on_job_progress)
	EventBus.project_changed.connect(_on_project_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` the session's own requests go through. Empty restores `Backend.request`.
func set_request_override(override: Callable) -> void:
	_request = override


## How long after the revision moves the full run starts by itself; a negative delay turns that off (a test, a capture).
func set_auto_run_delay(seconds: float) -> void:
	_auto_delay = seconds
	if seconds < 0.0:
		_timer.stop()


func auto_run_delay() -> float:
	return _auto_delay


# --- what it holds --------------------------------------------------------------------------------------------------

## The issues shown: the full result with the live patches merged, in the list's order (severity, object, station; accepted last).
func issues() -> Array[Dictionary]:
	return _merged


## The issue with `issue_id`, or an empty dictionary.
func issue(issue_id: String) -> Dictionary:
	for item: Dictionary in _merged:
		if String(item.get("id", "")) == issue_id:
			return item
	return {}


## Whether a full result has been read: before the first run there is none, and only the live patches show.
func has_result() -> bool:
	return _has_base


## The revision the full result checked, or -1 before the first.
func revision() -> int:
	return _base_revision


## The newest document revision the session has seen.
func known_revision() -> int:
	return _known_revision


## True until a full run of the current document revision has finished (contract item 1: the header says "stale").
func is_stale() -> bool:
	return not _has_base or _fetched_stale or _base_revision < _known_revision


## The checks that did not run because the pack lacks a limit, as `{check, limit}`: never a pass.
func not_checked() -> Array[Dictionary]:
	if _has_base or _patches.is_empty():
		return _not_checked
	var typed: Array[Dictionary] = []
	for item: Variant in (_patches[-1]["not_checked"] as Array):
		if item is Dictionary:
			typed.append(item)
	return typed


## How many issues of each severity are open: an accepted issue is not counted (contract item 1, mutant "accepted counted as open").
func open_counts() -> Dictionary:
	var counts := {ERROR: 0, WARNING: 0, INFO: 0}
	for item: Dictionary in _merged:
		if bool(item.get("accepted", false)):
			continue
		var severity := String(item.get("severity", ERROR))
		counts[severity] = int(counts.get(severity, 0)) + 1
	return counts


## What the open errors and warnings say, by the id of each object they name: one sentence a line (T-349).
func findings() -> Dictionary:
	var out := {}
	for item: Dictionary in _merged:
		if bool(item.get("accepted", false)) or String(item.get("severity", ERROR)) == INFO:
			continue
		for id: Variant in item.get("objects", []):
			var lines: PackedStringArray = out.get_or_add(String(id), PackedStringArray())
			lines.append(sentence(item))
			out[String(id)] = lines
	for id: String in out:
		var lines: PackedStringArray = out[id]
		var more := lines.size() - MAX_FINDING_LINES
		out[id] = "\n".join(lines.slice(0, MAX_FINDING_LINES))
		if more > 0:
			out[id] += "\n" + TranslationServer.translate_plural("and %s more", "and %s more", more) % Fmt.count(more)
	return out


## The counts of [method open_counts] in words, each noun in the form its count takes: "1 error, 2 warnings, 3 info".
static func counts_text(counts: Dictionary) -> String:
	var errors := int(counts.get(ERROR, 0))
	var warnings := int(counts.get(WARNING, 0))
	return ", ".join(PackedStringArray([
		TranslationServer.translate_plural("%s error", "%s errors", errors) % Fmt.count(errors),
		TranslationServer.translate_plural("%s warning", "%s warnings", warnings) % Fmt.count(warnings),
		TranslationServer.translate("%s info") % Fmt.count(int(counts.get(INFO, 0))),
	]))


func open_count() -> int:
	var total := 0
	for value: Variant in open_counts().values():
		total += int(value)
	return total


## The packs the shown result was checked against, as `{mode, hash, name}`; before the first run, the active packs.
func pack_summary() -> Array[Dictionary]:
	return _run_packs if _has_base else _active


## How many live replies were merged: a test waits for it to move.
func live_merges() -> int:
	return _live_merges


## How many full results were read.
func fetches() -> int:
	return _fetches


func is_running() -> bool:
	return not _job_id.is_empty()


func job_id() -> String:
	return _job_id


## The run's progress as (done, total); total is -1 while it is not known.
func progress() -> Vector2i:
	return _progress


## The code of the last run that failed (`E_CANCELLED` after a cancel), or "".
func last_error() -> String:
	return _last_error


## The packs of `rules.list`: the example packs, then the project's own, each with `active_for`.
func rule_packs() -> Array[Dictionary]:
	return _rule_packs


## The active pack of each mode, as `{mode, hash, name}`.
func active_packs() -> Array[Dictionary]:
	return _active


func has_active_pack() -> bool:
	return not _active.is_empty()


## The hash of the active pack of `mode`, or "".
func active_hash(mode: String) -> String:
	for entry: Dictionary in _active:
		if String(entry.get("mode", "")) == mode:
			return String(entry.get("hash", ""))
	return ""


func active_name(mode: String) -> String:
	for entry: Dictionary in _active:
		if String(entry.get("mode", "")) == mode:
			return String(entry.get("name", ""))
	return ""


## The packs that cover `mode` and loaded.
func packs_for(mode: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for pack: Dictionary in _rule_packs:
		if pack.get("error") == null and (pack.get("modes", []) as Array).has(mode):
			found.append(pack)
	return found


## The modes of the project's designs that no active pack serves (T-301), in [constant MODES]' order: nothing of theirs is checked.
func unserved_modes() -> Array[String]:
	var used := design_modes().values()
	var found: Array[String] = []
	for mode in MODES:
		if used.has(mode) and active_hash(mode).is_empty():
			found.append(mode)
	return found


## The packs shipped with their values' sources that serve `mode`.
func bundled_packs(mode: String) -> Array[Dictionary]:
	return packs_for(mode).filter(func(pack: Dictionary) -> bool: return String(pack.get("source", "")) == BUNDLED)


## The example packs shipped with the app (they carry made-up round values; the project's own pack governs).
func example_packs() -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for pack: Dictionary in _rule_packs:
		if String(pack.get("source", "")) == BUILTIN and pack.get("error") == null:
			found.append(pack)
	return found


## The mode the Checks group acts on: the selected design's, else the first alignment's, else heavy rail.
static func selected_mode() -> String:
	var selected := Session.selection().id() if Session.selection().kind() == SelectionState.KIND_ALIGNMENT else ""
	var first := ""
	for alignment: Dictionary in Session.alignments():
		var mode := String(alignment.get("mode", ""))
		if first.is_empty():
			first = mode
		if not selected.is_empty() and String(alignment.get("alignment_id", "")) == selected and not mode.is_empty():
			return mode
	return first if not first.is_empty() else DEFAULT_MODE


# --- the merge ------------------------------------------------------------------------------------------------------

## Takes the reply of a request (`result` of a `res` envelope). A design command's live checks become a patch; anything else only
## moves the known revision. Returns true when a patch was merged.
##
## Undo and redo follow the commands this client sent: each change it made is kept in order, with its patch when it had one. Undo takes
## the newest one back, so its live issues go with it, and redo brings them back; the next full run settles both.
func apply_reply(method: String, result: Dictionary) -> bool:
	var revision_value: Variant = result.get("revision")
	var reply_revision := int(revision_value) if revision_value is int or revision_value is float else -1
	var mutated := reply_revision > _reply_revision
	_reply_revision = maxi(_reply_revision, reply_revision)
	if method == "history.undo" or method == "history.redo":
		_known_revision = maxi(_known_revision, reply_revision)
		if mutated:
			_step_history(method == "history.undo", reply_revision)
		changed.emit()
		return false
	if not carries_checks(method):
		if mutated:
			_mark({})
		if reply_revision > _known_revision:
			_known_revision = reply_revision
			changed.emit()
		return false
	var checks: Variant = result.get("checks")
	_known_revision = maxi(_known_revision, reply_revision)
	if not (checks is Dictionary) or reply_revision < 0 or reply_revision <= _base_revision or _has_patch(reply_revision):
		if mutated:
			_mark({})
		return false
	var patch := patch_of(method, result)
	_mark(patch)
	if patch.is_empty():
		return false
	_patches.append(patch)
	_live_merges += 1
	_remerge()
	_schedule_run()
	return true


func _mark(patch: Dictionary) -> void:
	_applied.append(patch)
	_redone.clear()


## Undo takes the newest change of this client back, with its live issues; redo brings the change undone last back.
func _step_history(undo: bool, at_revision: int) -> void:
	if undo:
		if _applied.is_empty():
			return
		var patch: Dictionary = _applied.pop_back()
		_redone.append(patch)
		if not patch.is_empty():
			_patches.erase(patch)
			_remerge()
	else:
		if _redone.is_empty():
			return
		var patch: Dictionary = _redone.pop_back()
		_applied.append(patch)
		if not patch.is_empty() and at_revision > _base_revision:
			patch["revision"] = at_revision
			_patches.append(patch)
			_remerge()


func _has_patch(at_revision: int) -> bool:
	for patch: Dictionary in _patches:
		if int(patch["revision"]) == at_revision:
			return true
	return false


## Whether a reply of `method` may carry live checks: a design, placement, generator or structure command's.
static func carries_checks(method: String) -> bool:
	for prefix: String in LIVE_PREFIXES:
		if method.begins_with(prefix):
			return true
	return false


## The patch of one command's reply: its revision, the station ranges it checked (`[design, from, to]`: a design command's `spans`,
## and the `checks.ranges` of any command), the designs it checked whole, the designs it removed, and its issues and not-checked items.
## Empty when the reply checked nothing.
static func patch_of(method: String, result: Dictionary) -> Dictionary:
	var checks: Dictionary = result.get("checks", {})
	var ranges: Array = []
	for span: Variant in result.get("spans", []):
		if span is Dictionary:
			ranges.append([String(span.get("alignment_id", "")), float(span.get("after_start", 0.0)), float(span.get("after_end", 0.0))])
	var design_command := method.begins_with("design.")
	var whole: Array = []
	var removed: Array = []
	var design_id := String(result.get("design_id", "")) if result.get("design_id") is String else ""
	if method == "design.delete":
		removed.append(design_id)
	elif design_command and ranges.is_empty() and not design_id.is_empty() and method != "design.edit" and method != "design.set_spacing_rule":
		whole.append(design_id)
	for checked: Variant in checks.get("ranges", []):
		if checked is Dictionary:
			ranges.append([String(checked.get("design_id", "")), float(checked.get("s_from", 0.0)), float(checked.get("s_to", 0.0))])
	if ranges.is_empty() and whole.is_empty() and removed.is_empty():
		return {}
	var found: Array[Dictionary] = []
	for item: Variant in checks.get("issues_in_span", []):
		if item is Dictionary:
			found.append(item)
	return {
		"revision": int(result.get("revision", -1)), "ranges": ranges, "whole": whole, "removed": removed, "issues": found,
		"not_checked": checks.get("not_checked", []),
	}


## The full result with `patches` merged in order (pure: the unit tests drive it with fake results).
static func merge(base: Array, patches: Array) -> Array[Dictionary]:
	var by_id := {}
	for item: Variant in base:
		if item is Dictionary:
			by_id[String(item.get("id", ""))] = item
	for patch: Dictionary in patches:
		for id: Variant in by_id.keys():
			if replaced_by(by_id[id], patch):
				by_id.erase(id)
		for item: Dictionary in patch.get("issues", []):
			by_id[String(item.get("id", ""))] = item
	var out: Array[Dictionary] = []
	for item: Variant in by_id.values():
		out.append(item)
	return sort_issues(out)


## Whether `patch` replaces `item`: it names a design the patch removed; its station basis is a design the patch checked whole, or
## one whose checked range it meets; or it involves a design the patch checked and the patch holds the same check of the same objects.
static func replaced_by(item: Dictionary, patch: Dictionary) -> bool:
	var objects: Array = item.get("objects", [])
	for removed: Variant in patch.get("removed", []):
		if objects.has(removed):
			return true
	var basis := issue_design(item)
	if (patch.get("whole", []) as Array).has(basis):
		return true
	var touched := {}
	for design: Variant in patch.get("whole", []):
		touched[String(design)] = true
	for entry: Variant in patch.get("ranges", []):
		var range_of: Array = entry
		touched[String(range_of[0])] = true
		if String(range_of[0]) == basis and meets(item, float(range_of[1]), float(range_of[2])):
			return true
	for object: Variant in objects:
		if String(object) != basis and touched.has(String(object)):
			for other: Dictionary in patch.get("issues", []):
				if String(other.get("check", "")) == String(item.get("check", "")) and _same_objects(other, item):
					return true
	return false


## Whether the issue's station range meets [`from`, `to`]: an issue without a range meets any.
static func meets(item: Dictionary, from: float, to: float) -> bool:
	if item.get("s_from") == null or item.get("s_to") == null:
		return true
	return float(item["s_from"]) <= to + OVERLAP_EPS_M and float(item["s_to"]) >= from - OVERLAP_EPS_M


static func _same_objects(a: Dictionary, b: Dictionary) -> bool:
	var left: Array = (a.get("objects", []) as Array).duplicate()
	var right: Array = (b.get("objects", []) as Array).duplicate()
	left.sort()
	right.sort()
	return left == right


## The design whose stations an issue's range is on (`args.design`), else its first object.
static func issue_design(item: Dictionary) -> String:
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	if args.has("design"):
		return String(args["design"])
	var objects: Array = item.get("objects", [])
	return String(objects[0]) if not objects.is_empty() else ""


## Takes the result of `checks.issues` (the newest full run), and drops the patches it makes unneeded.
func apply_issues(result: Dictionary) -> void:
	var revision_value: Variant = result.get("revision")
	_has_base = revision_value != null
	_base_revision = int(revision_value) if _has_base else -1
	_fetched_stale = bool(result.get("stale", true))
	_base = _dictionaries(result.get("issues", []))
	_not_checked = _dictionaries(result.get("not_checked", []))
	_run_packs = _dictionaries(result.get("packs", []))
	if _has_base:
		_known_revision = maxi(_known_revision, _base_revision)
		_patches = _patches.filter(func(patch: Dictionary) -> bool: return int(patch["revision"]) > _base_revision)
	_fetches += 1
	_remerge()


## Forgets every result and patch (a project switch).
func reset() -> void:
	_base.clear()
	_patches.clear()
	_applied.clear()
	_redone.clear()
	_reply_revision = -1
	_merged.clear()
	_not_checked.clear()
	_run_packs.clear()
	_has_base = false
	_base_revision = -1
	_fetched_stale = true
	_known_revision = -1
	_fetch_generation += 1
	_timer.stop()
	changed.emit()


func _remerge() -> void:
	_merged = merge(_base, _patches)
	changed.emit()


static func _dictionaries(values: Variant) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if values is Array:
		for item: Variant in values:
			if item is Dictionary:
				out.append(item)
	return out


# --- order, filters and text ------------------------------------------------------------------------------------------

static func severity_rank(severity: String) -> int:
	var index := SEVERITIES.find(severity)
	return index if index >= 0 else SEVERITIES.size()


static func severity_colour(severity: String) -> Color:
	return SEVERITY_COLOURS.get(severity, SEVERITY_COLOURS[ERROR])


static func severity_title(severity: String) -> String:
	match severity:
		WARNING:
			return TranslationServer.translate("Warning")
		INFO:
			return TranslationServer.translate("Info")
	return TranslationServer.translate("Error")


static func family_title(family: String) -> String:
	match family:
		"alignment":
			return TranslationServer.translate("Alignment and speed")
		"clearance":
			return TranslationServer.translate("Clearance and spacing")
		"clashes":
			return TranslationServer.translate("Clashes")
		"earthworks":
			return TranslationServer.translate("Earthworks and drainage")
		"cables":
			return TranslationServer.translate("Cables")
		"drainage":
			return TranslationServer.translate("Drainage network")
	return family


static func mode_title(mode: String) -> String:
	match mode:
		"heavy_rail":
			return TranslationServer.translate("Heavy rail")
		"light_rail_tram":
			return TranslationServer.translate("Tram")
		"trolleybus":
			return TranslationServer.translate("Trolleybus")
		"road_service":
			return TranslationServer.translate("Service road")
	return mode


## The list's order: open before accepted, then by severity, by the object's name, and by station.
static func sort_issues(list: Array[Dictionary]) -> Array[Dictionary]:
	var names := object_names()
	list.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return issue_before(a, b, names))
	return list


static func issue_before(a: Dictionary, b: Dictionary, names: Dictionary) -> bool:
	var accepted_a := bool(a.get("accepted", false))
	var accepted_b := bool(b.get("accepted", false))
	if accepted_a != accepted_b:
		return not accepted_a
	var rank_a := severity_rank(String(a.get("severity", ERROR)))
	var rank_b := severity_rank(String(b.get("severity", ERROR)))
	if rank_a != rank_b:
		return rank_a < rank_b
	var name_a := String(names.get(issue_design(a), issue_design(a)))
	var name_b := String(names.get(issue_design(b), issue_design(b)))
	var by_name := name_a.naturalnocasecmp_to(name_b)
	if by_name != 0:
		return by_name < 0
	var station_a: float = float(a["s_from"]) if a.get("s_from") != null else INF
	var station_b: float = float(b["s_from"]) if b.get("s_from") != null else INF
	if station_a != station_b:
		return station_a < station_b
	return String(a.get("id", "")) < String(b.get("id", ""))


## The issues of `list` that pass `filters`: `mode`, `family`, `severity` and `object` (each "" for any).
static func filter_issues(list: Array[Dictionary], filters: Dictionary) -> Array[Dictionary]:
	var modes := design_modes()
	var out: Array[Dictionary] = []
	for item: Dictionary in list:
		var mode := String(filters.get("mode", ""))
		if not mode.is_empty() and String(modes.get(issue_design(item), "")) != mode:
			continue
		var family := String(filters.get("family", ""))
		if not family.is_empty() and String(item.get("family", "")) != family:
			continue
		var severity := String(filters.get("severity", ""))
		if not severity.is_empty() and String(item.get("severity", "")) != severity:
			continue
		var object := String(filters.get("object", ""))
		if not object.is_empty() and not (item.get("objects", []) as Array).has(object):
			continue
		out.append(item)
	return out


## The names of the project's alignments and designs, by id.
static func object_names() -> Dictionary:
	var names := {}
	for alignment: Dictionary in Session.alignments():
		names[String(alignment.get("alignment_id", ""))] = String(alignment.get("name", ""))
	return names


## The mode of each alignment and design, by id.
static func design_modes() -> Dictionary:
	var modes := {}
	for alignment: Dictionary in Session.alignments():
		modes[String(alignment.get("alignment_id", ""))] = String(alignment.get("mode", ""))
	return modes


static func object_name(object_id: String) -> String:
	var name := String(object_names().get(object_id, ""))
	if name.is_empty() and _object_labels.is_valid():
		name = String(_object_labels.call(object_id))
	return name if not name.is_empty() else object_id.left(HASH_DIGITS)


## Where [method object_name] reads a placed object's name (`(object_id) -> String`, "" when unknown); the composition root sets it from
## its object layer. Empty forgets it.
static func set_object_labels(source: Callable) -> void:
	_object_labels = source


## The objects an object check's issue names (T-203): a gauge infringement's object, a clash's two; empty for any other issue.
static func issue_objects(item: Dictionary) -> Array[String]:
	var out: Array[String] = []
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	for name: String in OBJECT_ARGS:
		var value := String(args.get(name, ""))
		if not value.is_empty() and not out.has(value):
			out.append(value)
	return out


## The name of the element of the drainage or of the cable an issue is about, as its arguments give it; "" for any other issue.
static func element_name(item: Dictionary) -> String:
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	var check := String(item.get("check", ""))
	if DrainageChecks.is_drainage(check):
		return String(args.get("name", ""))
	return String(args.get("cable", args.get("route", ""))) if CableChecks.is_cable(check) else ""


## The sentence of an issue, from its key and its arguments (ADR 0019): the client's own translatable template of each check key,
## filled through Fmt. A key the client does not know shows the backend's English. No English is ever parsed.
static func sentence(item: Dictionary) -> String:
	var key := String(item.get("key", ""))
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	var template := template_of(key, String(args.get("bound", "")))
	if key == "checks.gauge_infringement" and args.has("widened") and int(args["widened"]) == 0:
		template = TranslationServer.translate("{object} comes too close to the gauge of {design} at {at}; the pack gives no widening, so the outline is not widened")
	if template.is_empty():
		return Messages.text(key, display_args(item), String(item.get("message", key)))
	return Messages.fill(template, display_args(item))


static func template_of(key: String, bound := "") -> String:
	match key:
		"check.radius.min":
			return TranslationServer.translate("The radius at PI {pi} is below the minimum")
		"check.cant.max":
			return TranslationServer.translate("The cant at PI {pi} is above the maximum")
		"check.cant_deficiency.max":
			return TranslationServer.translate("The cant deficiency at PI {pi} at {speed_kmh} is above the maximum")
		"check.cant_excess.max":
			return TranslationServer.translate("The cant excess at PI {pi} at {speed_kmh} is above the maximum")
		"check.cant_ramp.max_gradient":
			return TranslationServer.translate("The {ramp} cant ramp of PI {pi} is too steep")
		"check.gradient.max":
			return TranslationServer.translate("The grade from VPI {vpi} to VPI {vpi_next} is above the maximum")
		"check.vertical_radius.min":
			return TranslationServer.translate("The vertical radius at VPI {vpi} is below the minimum")
		"check.element_length.min_curve":
			return TranslationServer.translate("The arc of PI {pi} is shorter than the minimum")
		"check.element_length.min_straight":
			return TranslationServer.translate("The straight from PI {pi} to PI {pi_next} is shorter than the minimum")
		"check.track_spacing.min":
			return TranslationServer.translate("The spacing to {other} is below the minimum")
		"checks.gauge_infringement":
			return TranslationServer.translate("{object} comes too close to the gauge of {design} at {at}")
		"checks.clash":
			return TranslationServer.translate("{a} and {b} overlap")
		"check.earthworks.cut_slope":
			return TranslationServer.translate("The cut slope is steeper than the maximum")
		"check.earthworks.fill_slope":
			return TranslationServer.translate("The fill slope is steeper than the maximum")
		"check.earthworks.formation":
			return TranslationServer.translate("The formation is narrower than the minimum")
		"check.drainage.gradient":
			return TranslationServer.translate("The formation or side drain is flat for longer than the maximum")
		"check.earthworks.double_track":
			return TranslationServer.translate("The other track is not where the section's spacing puts it")
		"check.earthworks.target_missing":
			return TranslationServer.translate("The section line misses the target {target} of region {region} here")
		"check.junction.spacing":
			return TranslationServer.translate("Two junctions on one track are closer than the minimum")
		"check.junction.in_transition":
			return TranslationServer.translate("A junction lies in a transition")
		"check.junction.street_crossing_overlap":
			return TranslationServer.translate("A street crossing overlaps another junction")
		"check.alignment.heading_kink":
			return TranslationServer.translate("The heading of {design} jumps at {at} between two imported elements")
	if CableChecks.is_cable(key):
		return CableChecks.template_of(key)
	if DrainageChecks.is_drainage(key):
		return DrainageChecks.template_of(key)
	return BuildingChecks.template_of(key, bound)


## The name of a check (the footer's "Not checked" lists them by it); a check the client does not know shows its id.
static func check_title(check: String) -> String:
	match check:
		"radius.min":
			return TranslationServer.translate("Minimum radius")
		"cant.max":
			return TranslationServer.translate("Maximum cant")
		"cant_deficiency.max":
			return TranslationServer.translate("Maximum cant deficiency")
		"cant_excess.max":
			return TranslationServer.translate("Maximum cant excess")
		"cant_ramp.max_gradient":
			return TranslationServer.translate("Maximum cant ramp gradient")
		"gradient.max":
			return TranslationServer.translate("Maximum grade")
		"vertical_radius.min":
			return TranslationServer.translate("Minimum vertical radius")
		"element_length.min_curve":
			return TranslationServer.translate("Minimum arc length")
		"element_length.min_straight":
			return TranslationServer.translate("Minimum straight length")
		"track_spacing.min":
			return TranslationServer.translate("Minimum track spacing")
		GAUGE_CHECK:
			return TranslationServer.translate("Gauge clearance")
		CLASH_CHECK:
			return TranslationServer.translate("Object clashes")
		"earthworks.cut_slope":
			return TranslationServer.translate("Maximum cut slope")
		"earthworks.fill_slope":
			return TranslationServer.translate("Maximum fill slope")
		"earthworks.formation":
			return TranslationServer.translate("Minimum formation width")
		"drainage.gradient":
			return TranslationServer.translate("Drainage gradient")
		"earthworks.double_track":
			return TranslationServer.translate("Double-track spacing")
		"earthworks.target_missing":
			return TranslationServer.translate("Unmet section targets")
		"junction.spacing":
			return TranslationServer.translate("Junction spacing")
		"junction.in_transition":
			return TranslationServer.translate("Junction in a transition")
		"junction.street_crossing_overlap":
			return TranslationServer.translate("Street crossings over junctions")
		"alignment.heading_kink":
			return TranslationServer.translate("Heading kinks of an import")
	if DrainageChecks.is_drainage(check):
		return DrainageChecks.title(check)
	return CableChecks.title(check) if CableChecks.is_cable(check) else BuildingChecks.title(check)


## The arguments of an issue as its sentence shows them: indices as counts, a speed in km/h, the other track by its name, a ramp's side
## in words.
static func display_args(item: Dictionary) -> Dictionary:
	var args: Dictionary = item.get("args", {}) if item.get("args") is Dictionary else {}
	var shown := BuildingChecks.track_words(args) if args.has("own_sleeper") else {}
	for name: Variant in args.keys():
		var value: Variant = args[name]
		match String(name):
			"speed_kmh":
				shown[name] = TranslationServer.translate("%s km/h") % Fmt.number(float(value), 0)
			"other", "design", "object", "a", "b", "road":
				shown[name] = object_name(String(value))
			"at":
				shown[name] = Fmt.station(float(value))
			"ramp":
				shown[name] = TranslationServer.translate("entry") if String(value) == "in" else TranslationServer.translate("exit")
			_:
				shown[name] = int(value) if value is float and is_equal_approx(float(value), roundf(float(value))) and absf(float(value)) < 1e6 else value
	return shown


## The value against the limit, with units: "200.0 m, limit 250 m". An unbounded value (a ramp of no length) says so.
static func value_text(item: Dictionary) -> String:
	if String(item.get("check", "")) == BuildingChecks.TRACK_END or CableChecks.has_no_value(String(item.get("check", ""))) \
			or DrainageChecks.has_no_value(String(item.get("check", ""))):
		return ""
	var unit := String(item.get("unit", ""))
	var decimals := value_decimals(String(item.get("check", "")), unit)
	var limit_text := "" if item.get("limit") == null else _with_unit(Fmt.number(float(item["limit"]), -1), unit)
	var value_shown := TranslationServer.translate("unbounded") if item.get("value") == null else _with_unit(Fmt.number(float(item["value"]), decimals), unit)
	if limit_text.is_empty():
		return value_shown
	return TranslationServer.translate("%s, limit %s") % [value_shown, limit_text]


static func value_decimals(check: String, unit: String) -> int:
	if CableChecks.is_cable(check) or DrainageChecks.is_drainage(check) or check == "track_spacing.min" or check == GAUGE_CHECK or check == CLASH_CHECK:
		return 3
	var building := BuildingChecks.decimals(check, unit)
	if building >= 0:
		return building
	match unit:
		"mm":
			return 0
		"‰":
			return 2
	return 1


static func _with_unit(number: String, unit: String) -> String:
	return number + unit if unit.is_empty() or unit == BuildingChecks.ANGLE_UNIT else "%s %s" % [number, unit]


## The station range in km: "km 3.530 – km 3.740", one station when it has no length, "" when the issue has none.
static func range_text(item: Dictionary) -> String:
	if item.get("s_from") == null:
		return ""
	var from := float(item["s_from"])
	var to := float(item["s_to"]) if item.get("s_to") != null else from
	if absf(to - from) < 0.0005:
		return Fmt.station(from)
	return "%s – %s" % [Fmt.station(from), Fmt.station(to)]


## The first hex digits of a pack's hash, as the header names it.
static func short_hash(digest: String) -> String:
	return digest.left(HASH_DIGITS)


# --- requests ----------------------------------------------------------------------------------------------------------

## Coroutine. Reads the packs and the newest full result.
func refresh() -> void:
	await refresh_packs()
	await fetch_issues()


## Coroutine. `rules.list`: the packs and the active pack of each mode.
func refresh_packs() -> void:
	_packs_generation += 1
	var generation := _packs_generation
	var envelope := await _call("rules.list", {})
	if generation != _packs_generation or envelope == null or envelope.type != "res":
		return
	_rule_packs = _dictionaries(envelope.result.get("packs", []))
	_active = _dictionaries(envelope.result.get("active", []))
	var day: Variant = envelope.result.get("rules_date")
	_rules_date = String(day) if day is String else ""
	packs_changed.emit()


## Coroutine. `checks.issues`: the newest full result, unfiltered (the list filters it). A reply older than one asked for since is
## dropped.
func fetch_issues() -> void:
	_fetch_generation += 1
	var generation := _fetch_generation
	var envelope := await _call("checks.issues", {})
	if generation != _fetch_generation or envelope == null or envelope.type != "res":
		return
	apply_issues(envelope.result)


## Coroutine. "Run checks": the full run as a job (`checks.run` with a `job_id`), with its progress. A run already going is not
## started twice: one more follows it. A cancel or a failure keeps the previous result and names its code in [method last_error].
func run_checks() -> IpcEnvelope:
	if is_running():
		_rerun = true
		return null
	_timer.stop()
	_job_id = Backend.new_job_id()
	_progress = Vector2i(0, -1)
	_last_error = ""
	run_changed.emit()
	var envelope := await _call("checks.run", {"job_id": _job_id}, RUN_TIMEOUT_SEC)
	_job_id = ""
	if envelope != null and envelope.type == "res":
		var run_revision := int(envelope.result.get("revision", -1))
		await fetch_issues()
		var tries := 1
		while tries < RUN_FETCH_TRIES and (not _has_base or _base_revision < run_revision):
			tries += 1
			await fetch_issues()
	else:
		_last_error = String(envelope.error.get("code", "E_INTERNAL")) if envelope != null else "E_INTERNAL"
	run_changed.emit()
	if _rerun or (_has_base and is_stale() and _last_error.is_empty()):
		_rerun = false
		_schedule_run()
	return envelope


## Coroutine. "Run checks" as a button does it: a run that could not be made says why in the status bar.
func run_and_tell() -> void:
	var envelope := await run_checks()
	if envelope != null and envelope.type != "res" and not Backend.is_cancelled(envelope):
		EventBus.status_message.emit(Messages.of_error(envelope.error))


## Coroutine. Cancels the run going (the progress control's Cancel): it ends with `E_CANCELLED`, and the previous result stays.
func cancel_run() -> void:
	if not is_running():
		return
	_rerun = false
	if _request.is_valid():
		await _request.call("job.cancel", {"job_id": _job_id})
	else:
		await Backend.cancel_job(_job_id)


## Coroutine. `rules.set_active`: makes `digest` the active pack of `mode` (one undoable command), or leaves the mode with none when
## `digest` is empty. The packs are read again; the reply is returned, so a refusal is shown where the user acted.
func set_active_pack(mode: String, digest: String) -> IpcEnvelope:
	var envelope := await _call("rules.set_active", {"mode": mode, "hash": null if digest.is_empty() else digest})
	if envelope != null and envelope.type == "res":
		await refresh_packs()
		_schedule_run()
	return envelope


## The date the project's checks read the rule packs at (T-289), as `YYYY-MM-DD`, or "" when they read today's.
func rules_date() -> String:
	return _rules_date


## Coroutine. Keeps `day` (`YYYY-MM-DD`, or "" for today's date) as the project's `rules.date` (one undoable command) and checks again. The
## reply is returned, so a refusal is shown where the user typed.
func set_rules_date(day: String) -> IpcEnvelope:
	var value: Variant = null if day.is_empty() else day
	var envelope := await _call("project.set_setting", {"key": "rules.date", "value": value})
	if envelope != null and envelope.type == "res":
		await refresh_packs()
		_schedule_run()
	return envelope


## Coroutine. `rules.import` of a pack's text; then, when the pack covers `mode`, it becomes that mode's active pack. Returns the
## import's reply (its refusal names the line and column).
func import_pack(text: String, mode: String) -> IpcEnvelope:
	var envelope := await _call("rules.import", {"text": text})
	if envelope == null or envelope.type != "res":
		return envelope
	if (envelope.result.get("modes", []) as Array).has(mode):
		await set_active_pack(mode, String(envelope.result.get("hash", "")))
	else:
		await refresh_packs()
	return envelope


## Coroutine. `rules.import_gauge` (T-264): the outline of a DXF or a CSV at `path` written into the pack `pack_hash` as the gauge
## `gauge_name`, and with `make_default` the pack's `gauge.default`; `layer` names the DXF layer ("" for the drawing's only closed
## polyline). The packs are read again, so the pack's project copy takes the old pack's place in the lists.
func import_gauge(pack_hash: String, gauge_name: String, path: String, layer: String, make_default: bool) -> IpcEnvelope:
	var params := {"pack": pack_hash, "name": gauge_name, "path": path, "default": make_default}
	if not layer.strip_edges().is_empty():
		params["layer"] = layer.strip_edges()
	var envelope := await _call("rules.import_gauge", params)
	if envelope != null and envelope.type == "res":
		await refresh_packs()
	return envelope


## Coroutine. `rules.details` (T-266): the pack `pack_hash`'s limits (each with its key, value as written, value, unit and source) and its
## gauge outlines by name with their sources, for "Pack details…". A read: nothing changes.
func pack_details(pack_hash: String) -> IpcEnvelope:
	return await _call("rules.details", {"hash": pack_hash})


## Coroutine. `checks.note`: the user's note on an issue and whether it is accepted (one undoable command). The issue's row takes the
## note from the reply.
func note(issue_id: String, text: String, accepted: bool) -> IpcEnvelope:
	var envelope := await _call("checks.note", {"issue_id": issue_id, "text": text, "accepted": accepted})
	if envelope == null or envelope.type != "res":
		return envelope
	var removed := bool(envelope.result.get("removed", false))
	var shown_text := "" if removed else text
	var shown_accepted := false if removed else accepted
	for list: Array in [_base] + _patches.map(func(patch: Dictionary) -> Array: return patch["issues"]):
		for item: Dictionary in list:
			if String(item.get("id", "")) == issue_id:
				item["note"] = shown_text
				item["accepted"] = shown_accepted
	_remerge()
	return envelope


## Asks the composition root to go to `item` (contract item 2).
func request_go(item: Dictionary) -> void:
	if not item.is_empty():
		go_requested.emit(item)


func _call(method: String, params: Dictionary, timeout_sec: float = Backend.REQUEST_TIMEOUT_SEC) -> IpcEnvelope:
	if _request.is_valid():
		var replaced: Variant = await _request.call(method, params)
		if replaced is IpcEnvelope:
			if (replaced as IpcEnvelope).type == "res":
				apply_reply(method, (replaced as IpcEnvelope).result)
			return replaced
		return null
	return await Backend.request(method, params, timeout_sec)


# --- events ----------------------------------------------------------------------------------------------------------

func _on_reply_received(method: String, envelope: IpcEnvelope) -> void:
	if _request.is_valid() or envelope == null or envelope.type != "res":
		return
	apply_reply(method, envelope.result)


func _on_event(envelope: IpcEnvelope) -> void:
	if envelope.method == "checks.updated":
		_known_revision = maxi(_known_revision, int(envelope.result.get("revision", -1)))
		fetch_issues()


func _on_document_changed(change: Dictionary) -> void:
	_known_revision = maxi(_known_revision, int(change.get("revision", _known_revision)))
	changed.emit()
	_schedule_run()


func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id != _job_id or job_id.is_empty():
		return
	var total: Variant = progress.get("total")
	_progress = Vector2i(int(progress.get("done", 0)), int(total) if total != null else -1)
	run_changed.emit()


func _on_project_changed() -> void:
	reset()
	refresh()


## Starts the full run a moment after the revision moved, while a pack is active and the result is stale.
func _schedule_run() -> void:
	if _auto_delay < 0.0 or not has_active_pack() or not is_inside_tree():
		return
	if is_running():
		_rerun = true
		return
	_timer.start(maxf(_auto_delay, 0.01))


func _on_auto_run_due() -> void:
	if is_stale() and has_active_pack():
		run_checks()
