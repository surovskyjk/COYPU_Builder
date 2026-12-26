class_name XrHeadsetAdvice
extends RefCounted
## What the facts mean (T-324, contract 3): one pure function, [method steps], turns the facts of [XrHeadsetFacts], the test's answer of
## [XrHeadsetProbe] and the running session into the five steps of the helper, each with its state, its sentences and what to do. It reads
## nothing itself, so a table of facts tests it.
##
## A step is `{id, title, state, lines}`. A line is `{key, state, text}`: the key names the sentence for the tests. The states: [constant DONE],
## [constant TODO], [constant FAULT], [constant UNKNOWN], and [constant NOTE] for a line that tells or teaches and does not count. A step
## has the gravest state of its lines.

const DONE := &"done"
const TODO := &"todo"
const FAULT := &"fault"
const UNKNOWN := &"unknown"
const NOTE := &"note"
const GRAVITY: Array[StringName] = [DONE, UNKNOWN, TODO, FAULT]

const SOFTWARE := &"software"
const CONNECTION := &"connection"
const HEADSET := &"headset"
const CONTROLLERS := &"controllers"
const COMPUTER := &"computer"

## The buttons [method next_of] can name.
const TEST := &"test"
const ENTER := &"enter"
const RESTART := &"restart"
const CHECK := &"check"

## The key of the lines that list what to press.
const HOW := "connection.how"

const CABLE := "cable"
const WIRELESS := "wireless"

## Below these the PC gets a word of advice. The VR look needs about 2 GB of graphics memory for a scene with terrain and context.
const GPU_FREE_MB := 2500
const MEMORY_FREE_MB := 6000
## An older answer of the test is dropped when the user presses *Check again*.
const ANSWER_LASTS_S := 300.0
const TARGET_HZ := XrSession.TARGET_REFRESH_HZ
const SOFTWARE_RENDERERS: Array[String] = ["llvmpipe", "swiftshader", "basic render"]


## The five steps. `choice` is `{headset, way}`: an id of [XrHeadsetNames] and [constant CABLE] or [constant WIRELESS]. `test` is the last answer,
## empty before the first. `live` is the app's own session ([method XrHeadsetHelper.live_facts]), empty in a normal start.
static func steps(facts: Dictionary, choice: Dictionary, test: Dictionary, live: Dictionary = {}) -> Array[Dictionary]:
	return [
		_step(SOFTWARE, TranslationServer.translate("The headset's software on this PC"), _software(facts, choice)),
		_step(CONNECTION, TranslationServer.translate("The connection"), _connection(facts, choice, test, live)),
		_step(HEADSET, TranslationServer.translate("The headset answers"), _headset(facts, test, live)),
		_step(CONTROLLERS, TranslationServer.translate("The controllers"), _controllers(test, live)),
		_step(COMPUTER, TranslationServer.translate("This PC"), _computer(facts)),
	]


## The one thing to do next: `{step, key, text, action}`. `action` is the button that does it: [constant TEST], [constant ENTER], [constant RESTART] or
## [constant CHECK]. What makes VR impossible comes first, then what the running session or a fresh answer of the test says, then the
## steps in their order. What only makes VR run better never stands in the way: it is told once VR can be entered.
static func next_of(all: Array[Dictionary], test: Dictionary = {}, live: Dictionary = {}) -> Dictionary:
	if bool(live.get("lost", false)):
		return _next(all, HEADSET, [FAULT], RESTART)
	if bool(live.get("in_vr", false)):
		return {"step": HEADSET, "key": "live.on", "text": TranslationServer.translate("VR is on."), "action": ENTER}
	if not live.is_empty():
		return _next(all, HEADSET, [TODO], ENTER)
	var ready: bool = test.get("outcome", "") == XrHeadsetProbe.ANSWERED
	var order: Array = [[SOFTWARE, [FAULT], CHECK], [COMPUTER, [FAULT], CHECK]]
	if test.is_empty():
		order.append_array([[CONNECTION, [FAULT, TODO], TEST], [HEADSET, [FAULT, TODO], TEST]])
	elif ready:
		order.append([CONTROLLERS, [TODO], ENTER])
	else:
		order.append([HEADSET, [FAULT, TODO], TEST])
	for entry: Array in order:
		var found := _next(all, entry[0], entry[1], entry[2])
		if not found.is_empty():
			return found
	for id: StringName in [HEADSET, COMPUTER]:
		var better := _next(all, id, [TODO], ENTER)
		if not better.is_empty():
			better["text"] = TranslationServer.translate("You can press Enter VR now. One thing would make it run better: %s") % better["text"]
			return better
	return {"step": HEADSET, "key": "", "text": TranslationServer.translate("Everything is ready. Press Enter VR."), "action": ENTER}


## The first line of step `id` in one of `states`, the first state first, as [method next_of] gives it, or an empty Dictionary.
static func _next(all: Array[Dictionary], id: StringName, states: Array, action: StringName) -> Dictionary:
	for step in all:
		if step["id"] != id:
			continue
		for state: StringName in states:
			for line: Dictionary in step["lines"]:
				if line["state"] == state:
					return {"step": id, "key": line["key"], "text": line["text"], "action": action}
	return {}


## Whether an answer of the test still counts when the user asks for the PC's facts again: not for more than [constant ANSWER_LASTS_S], and not once
## the runtime's program is known to have ended.
static func still_counts(facts: Dictionary, age_s: float) -> bool:
	return age_s <= ANSWER_LASTS_S and not (bool(facts["programs_known"]) and not _known(facts).is_empty() and not _is_running(facts))


## The table's entry of the active runtime, or an empty one.
static func _known(facts: Dictionary) -> Dictionary:
	var active := active_runtime(facts)
	return XrHeadsetNames.runtime(String(active.get("name", "")), String(active.get("path", "")))


## Whether a program of the active runtime is known to run.
static func _is_running(facts: Dictionary) -> bool:
	return bool(facts["programs_known"]) and (_known(facts).get("programs", []) as Array).any(func(program: String) -> bool: return program in facts["programs"])


static func state_text(state: StringName) -> String:
	match state:
		DONE:
			return TranslationServer.translate("Done", "a step of connecting the headset")
		TODO:
			return TranslationServer.translate("To do", "a step of connecting the headset")
		FAULT:
			return TranslationServer.translate("Fault", "a step of connecting the headset")
	return TranslationServer.translate("Not known", "a step of connecting the headset")


## The active runtime's entry of the facts, or an empty one.
static func active_runtime(facts: Dictionary) -> Dictionary:
	for runtime: Dictionary in facts["runtimes"]:
		if XrHeadsetFacts.same_path(runtime["path"], facts["active"]):
			return runtime
	return {}


static func _software(facts: Dictionary, choice: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var active := active_runtime(facts)
	var others := (facts["runtimes"] as Array).filter(func(runtime: Dictionary) -> bool: return runtime != active and runtime["state"] == XrHeadsetFacts.OK_STATE)
	if not bool(facts["runtimes_known"]):
		out.append(_line("software.unread", UNKNOWN, TranslationServer.translate("Builder could not read which VR software is installed. The test in step 3 shows whether it works.")))
	elif active.is_empty() and others.is_empty():
		out.append(_line("software.none", FAULT, TranslationServer.translate("No VR software for a headset is installed on this PC. Install it, then press Check again.")))
		if choice["headset"] != XrHeadsetNames.OTHER_HEADSET:
			out.append(_line("software.which", NOTE, TranslationServer.translate("For %s that is %s, or the maker's own program %s. One of them is enough.") % [
				_headset_name(choice), _name(XrHeadsetNames.PC_VR), _name(XrHeadsetNames.VENDOR)]))
		else:
			out.append(_line("software.which_other", NOTE, TranslationServer.translate("It is the PC program that comes with your headset. It has to support OpenXR.")))
	elif active.is_empty():
		out.append(_line("software.not_chosen", FAULT, TranslationServer.translate("%s is installed, but it is not set as the active OpenXR software of this PC.") % _label(others[0])))
		out.append(_line("software.where", NOTE, _where_to_set(others[0])))
	else:
		match active["state"]:
			XrHeadsetFacts.MISSING:
				out.append(_line("software.missing", FAULT, TranslationServer.translate("The active VR software is set to a file that does not exist: %s. Install that program again, or make another one active in its own settings.") % active["path"]))
			XrHeadsetFacts.BROKEN:
				out.append(_line("software.broken", FAULT, TranslationServer.translate("The file that describes the active VR software cannot be read: %s. Repair or install that program again.") % active["path"]))
			XrHeadsetFacts.NO_LIBRARY:
				out.append(_line("software.no_library", FAULT, TranslationServer.translate("%s is active, but its program file is missing: %s. Repair or install it again.") % [_label(active), active["library"]]))
			_:
				out.append(_line("software.active", DONE, TranslationServer.translate("%s is installed and active.") % _label(active)))
		if not others.is_empty():
			var names := PackedStringArray(others.map(func(runtime: Dictionary) -> String: return _label(runtime)))
			out.append(_line("software.others", NOTE, TranslationServer.translate("Also installed: %s.") % ", ".join(names)))
			out.append(_line("software.where", NOTE, _where_to_set(others[0])))
	if bool(facts["from_variable"]):
		out.append(_line("software.variable", NOTE, TranslationServer.translate("The variable %s chooses the software here, not the PC's own setting.") % "XR_RUNTIME_JSON"))
	return out


## Where the runtime's own setting is that makes it the active one. Builder never sets it.
static func _where_to_set(runtime: Dictionary) -> String:
	match XrHeadsetNames.runtime(runtime["name"], runtime["path"]).get("id", ""):
		XrHeadsetNames.PC_VR:
			return TranslationServer.translate("To make %s active: start it, open its menu, then Settings, and set it as the OpenXR runtime on the OpenXR page.") % _label(runtime)
		XrHeadsetNames.VENDOR:
			return TranslationServer.translate("To make %s active: open it on the PC, then Settings and General, and set it as the active OpenXR runtime.") % _label(runtime)
	return TranslationServer.translate("To make %s active, look for OpenXR in its own settings.") % _label(runtime)


static func _connection(facts: Dictionary, choice: Dictionary, test: Dictionary, live: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var active := active_runtime(facts)
	var known := _known(facts)
	var wireless: bool = choice["way"] == WIRELESS
	var reference: bool = choice["headset"] != XrHeadsetNames.OTHER_HEADSET
	var outcome := String(test.get("outcome", ""))
	# Once the headset has answered, what the PC shows of its cable or its program no longer matters.
	var works: bool = bool(live.get("in_vr", false)) or (live.is_empty() and outcome in [XrHeadsetProbe.ANSWERED, XrHeadsetProbe.ASLEEP, XrHeadsetProbe.NO_SESSION])
	if bool(live.get("lost", false)):
		out.append(_line("connection.lost", TODO, TranslationServer.translate("The connection to the headset has ended.")))
	elif works:
		out.append(_line("connection.works", DONE, TranslationServer.translate("The headset is connected.")))
	elif not live.is_empty():
		out.append(_line("connection.live", DONE, TranslationServer.translate("Builder is connected to %s.") % _software_name(live)))
	elif bool(facts["runtimes_known"]) and active.get("state", "") != XrHeadsetFacts.OK_STATE:
		return [_line("connection.after_software", TODO, TranslationServer.translate("Do step 1 first. What to press then stands here."))]
	elif not known.is_empty() and bool(facts["programs_known"]):
		if not _is_running(facts):
			out.append(_line("connection.not_running", TODO, TranslationServer.translate("Connect the headset first: do what step 2 lists, then press Test the connection. %s is not running yet.") % _label(active)))
		elif outcome in [XrHeadsetProbe.NO_HEADSET, XrHeadsetProbe.NO_INSTANCE]:
			out.append(_line("connection.runs_alone", TODO, TranslationServer.translate("%s is running, but without a headset.") % _label(active)))
		else:
			out.append(_line("connection.runs", DONE, TranslationServer.translate("%s is running.") % _label(active)))
	elif not active.is_empty():
		out.append(_line("connection.program_unknown", UNKNOWN, TranslationServer.translate("Builder cannot tell whether %s is running. Start it yourself.") % _label(active)))
	if works:
		if wireless and facts["network"] == "wireless":
			out.append(_line("connection.pc_on_wifi", NOTE, _pc_on_wifi_text()))
	else:
		# The maker's own link needs no network over the cable; the others find the PC over it first, cable or not.
		if wireless or known.get("id", "") != XrHeadsetNames.VENDOR:
			_network(facts, known, wireless, out)
		if not wireless and reference:
			_usb(facts, out)
		elif not wireless:
			out.append(_line("connection.usb_unknown", UNKNOWN, TranslationServer.translate("Builder cannot check the cable of this headset.")))
	var letter := 0
	for text in instructions(String(known.get("id", "")), reference, wireless):
		out.append(_line(HOW, NOTE, TranslationServer.translate("%s. %s", "a numbered instruction") % ["abcdefgh"[letter], text]))
		letter += 1
	return out


## What the PC's network means for the headset. Only a missing network stops anything; the rest is a hint.
static func _network(facts: Dictionary, known: Dictionary, wireless: bool, out: Array[Dictionary]) -> void:
	match facts["network"]:
		"none":
			out.append(_line("connection.no_network", FAULT, TranslationServer.translate("This PC has no network. The headset and the PC need the same one.")))
		"wireless":
			if wireless:
				out.append(_line("connection.pc_on_wifi", NOTE, _pc_on_wifi_text()))
			else:
				out.append(_line("connection.cable_on_wifi", NOTE, TranslationServer.translate("This PC is on Wi-Fi. That is fine with the cable, but the headset has to be in the same network.")))
		"wired":
			if wireless:
				out.append(_line("connection.wired", DONE, TranslationServer.translate("This PC is connected to its network by cable.")))
		_:
			if wireless:
				out.append(_line("connection.network_unknown", UNKNOWN, TranslationServer.translate("Builder cannot tell how this PC is connected to the network.")))
	if facts["network_public"] == "yes" and not _firewall_lets_in(facts, known):
		out.append(_line("connection.public", NOTE, TranslationServer.translate("If the headset does not find this PC: Windows treats this network as public, and its firewall may keep the headset out. If the network is your own, set it to private in the Windows network settings.")))


## Whether the firewall lets every program of this runtime be reached that the headset has to reach, on a public network too.
static func _firewall_lets_in(facts: Dictionary, known: Dictionary) -> bool:
	var needed: Array = known.get("firewall", [])
	return not needed.is_empty() and needed.all(func(program: String) -> bool: return program in facts["public_allowed"])


static func _pc_on_wifi_text() -> String:
	return TranslationServer.translate("This PC is on Wi-Fi itself, so the picture may stutter. Connect the PC to the router by a network cable, or use the headset's USB cable.")


static func _usb(facts: Dictionary, out: Array[Dictionary]) -> void:
	if int(facts["usb"]) > 0:
		out.append(_line("connection.usb_seen", DONE, TranslationServer.translate("Windows sees the headset on a USB port.")))
	elif int(facts["usb"]) == 0:
		# Once the runtime runs, the test tells more than a name on a port.
		out.append(_line("connection.usb_not_seen", NOTE if _is_running(facts) else TODO, TranslationServer.translate("Windows does not see the headset on a USB port. Wake the headset, and use a cable that carries data, in a USB 3 port.")))
	else:
		out.append(_line("connection.usb_unread", UNKNOWN, TranslationServer.translate("Builder could not read the USB ports.")))


## What to press, in order: on the PC and in the headset. For the reference headset with a runtime of the table exactly, else in general.
## Menus change, so each line also says what it is for.
static func instructions(runtime_id: String, reference: bool, wireless: bool) -> PackedStringArray:
	var pc_vr := _name(XrHeadsetNames.PC_VR)
	var vendor := _name(XrHeadsetNames.VENDOR)
	var menu := XrHeadsetNames.VENDOR_MENU
	var app := String(XrHeadsetNames.runtime_by_id(XrHeadsetNames.PC_VR)["app"])
	var out := PackedStringArray()
	if reference and runtime_id == XrHeadsetNames.PC_VR:
		out.append(TranslationServer.translate("PC: start %s and sign in. In its settings, %s has to be on. %s starts by itself when the headset connects.") % [
			XrHeadsetNames.PC_VR_LAUNCHER, XrHeadsetNames.PC_VR_SHARING, pc_vr])
		if wireless:
			out.append(TranslationServer.translate("Headset: join the Wi-Fi of the same router as the PC, on its 5 or 6 GHz band, not a guest network."))
		else:
			out.append(TranslationServer.translate("Connect the headset to a USB 3 port of the PC, and leave its Wi-Fi on, in the same network as the PC: the app looks for the PC there first. If the headset offers its maker's own PC link, refuse it."))
		if wireless:
			out.append(TranslationServer.translate("Headset: open the app %s. It is free in the headset's store.") % app)
		else:
			out.append(TranslationServer.translate("Headset: open the app %s. It is free in the headset's store. The cable needs the newest versions of the app, of the headset and of %s.") % [app, pc_vr])
		out.append(TranslationServer.translate("Headset: choose this PC in the list and connect. The first time, the headset shows a code: type it in the window that %s opens on the PC.") % XrHeadsetNames.PC_VR_LAUNCHER)
		out.append(TranslationServer.translate("Go on when you stand in the empty room of %s, and its window on the PC shows the headset and both controllers.") % pc_vr)
	elif reference and runtime_id == XrHeadsetNames.VENDOR:
		out.append(TranslationServer.translate("PC: open %s and sign in with the account of the headset.") % vendor)
		if wireless:
			out.append(TranslationServer.translate("Headset: join the Wi-Fi of the same router as the PC, on its 5 or 6 GHz band, not a guest network."))
		else:
			out.append(TranslationServer.translate("Connect the headset to a USB 3 port of the PC."))
		out.append(TranslationServer.translate("Headset: press the maker's button on the right controller, select the bar with the clock and the battery, and choose %s.") % menu["cable"])
		if wireless:
			out.append(TranslationServer.translate("Headset: switch on %s, choose this PC and pair. The first time, the headset and the PC program both show a code: if it is the same, confirm it on the PC.") % menu["wireless"])
		else:
			out.append(TranslationServer.translate("Headset: choose this PC. For the cable, %s has to be off.") % menu["wireless"])
		out.append(TranslationServer.translate("Headset: press %s. Go on when you stand in the room of %s.") % [menu["start"], vendor])
	else:
		out.append(TranslationServer.translate("PC: start the headset's own program."))
		if wireless:
			out.append(TranslationServer.translate("Headset: join the same network as the PC, on its 5 or 6 GHz band, and start the streaming to the PC."))
		else:
			out.append(TranslationServer.translate("Connect the headset by its cable, and choose the PC connection in the headset if it asks."))
		out.append(TranslationServer.translate("Go on when the headset shows the PC's room or menu, not its own."))
	return out


static func _headset(facts: Dictionary, test: Dictionary, live: Dictionary) -> Array[Dictionary]:
	if not live.is_empty():
		return _live(live)
	var out: Array[Dictionary] = []
	if test.is_empty():
		out.append(_line("headset.untested", TODO, TranslationServer.translate("Press Test the connection, then put the headset on within %s seconds.") % _wear()))
		return out
	match test["outcome"]:
		XrHeadsetProbe.ANSWERED:
			out.append(_line("headset.answers", DONE, TranslationServer.translate("The headset answers, and its picture works.")))
		XrHeadsetProbe.ASLEEP:
			if bool(test.get("began", false)):
				out.append(_line("headset.not_worn", TODO, TranslationServer.translate("The headset is connected, but nobody wore it during the test, or its own menu was open. Press Test again, then put the headset on within %s seconds.") % _wear()))
			else:
				out.append(_line("headset.asleep", TODO, TranslationServer.translate("The headset is connected but asleep. Press Test again, then put the headset on within %s seconds.") % _wear()))
		XrHeadsetProbe.NO_RUNTIME, XrHeadsetProbe.NO_INSTANCE:
			out.append(_not_started(facts, test["outcome"]))
		XrHeadsetProbe.NO_HEADSET:
			out.append(_line("headset.none", FAULT, TranslationServer.translate("The VR software works, but no headset is connected to it. Do what step 2 lists until the headset shows the PC's room, then test again.")))
		XrHeadsetProbe.GRAPHICS:
			out.append(_line("headset.graphics", FAULT, TranslationServer.translate("The VR software and the graphics card do not work together. Update the graphics driver and the VR software, and restart the PC.")))
		XrHeadsetProbe.NO_SESSION:
			out.append(_line("headset.no_session", FAULT, TranslationServer.translate("The headset is found, but the VR software refused to show a picture. Close other VR programs, restart the VR software, and test again.")))
		XrHeadsetProbe.TIMEOUT:
			out.append(_line("headset.timeout", FAULT, TranslationServer.translate("No answer within %s seconds. The VR software may still be starting. Wait until it shows the headset as connected, then test again.") % Fmt.count(XrHeadsetProbe.HARD_END_S)))
		_:
			out.append(_line("headset.failed", FAULT, TranslationServer.translate("The test ended without an answer. Restart the VR software and test again. If it happens again, restart the PC.")))
	if String(test.get("runtime", "")).is_empty():
		return out
	out.append(_line("headset.software", NOTE, TranslationServer.translate("Software: %s", "the VR software that answered") % _software_name(test)))
	if not String(test.get("system", "")).is_empty():
		out.append(_line("headset.system", NOTE, TranslationServer.translate("Headset: %s", "the headset that answered") % test["system"]))
	var eye: Array = test.get("eye", [0, 0])
	if int(eye[0]) > 0:
		out.append(_line("headset.eye", NOTE, TranslationServer.translate("Picture for each eye: %s × %s pixels") % [Fmt.count(int(eye[0])), Fmt.count(int(eye[1]))]))
	out.append(_rates(test.get("rates_hz", []), float(test.get("rate_hz", 0.0)), _where_rate(facts)))
	return out


## The runtime did not take Builder in. Where step 1 finds no fault, that most likely means a missing headset, so nobody is sent to install
## anything again before the headset was connected and the runtime started.
static func _not_started(facts: Dictionary, outcome: String) -> Dictionary:
	if bool(facts["runtimes_known"]) and active_runtime(facts).get("state", "") != XrHeadsetFacts.OK_STATE:
		return _line("headset.no_runtime", FAULT, TranslationServer.translate("The VR software of this PC did not start. Do step 1 first."))
	if outcome == XrHeadsetProbe.NO_RUNTIME and _is_running(facts):
		return _line("headset.refused", FAULT, TranslationServer.translate("The VR software is running, but it did not answer Builder. Close it, start it again and connect the headset, then test again. If that does not help, restart the PC; only after that install it again."))
	return _line("headset.not_connected", TODO, TranslationServer.translate("No headset is connected yet, or its software did not start. Do what step 2 lists until the headset shows the PC's room, then test again."))


static func _wear() -> String:
	return Fmt.count(int(XrHeadsetTestScene.WEAR_S))


## The line about the refresh rates: listed with the target, listed without it, or not listed at all.
static func _rates(rates: Array, now: float, where: String) -> Dictionary:
	var target := Fmt.count(int(TARGET_HZ))
	if rates.is_empty():
		if absf(now - TARGET_HZ) < 0.5:
			return _line("headset.rate_now", DONE, TranslationServer.translate("Refresh rate: %s Hz.") % target)
		return _line("headset.rate_own", NOTE, TranslationServer.translate("Builder cannot ask for a refresh rate here. Set it to %s Hz yourself %s.") % [target, where])
	var listed := PackedStringArray(rates.map(func(rate: Variant) -> String: return Fmt.count(roundi(float(rate)))))
	if rates.any(func(rate: Variant) -> bool: return absf(float(rate) - TARGET_HZ) < 0.5):
		return _line("headset.rates", DONE, TranslationServer.translate("Refresh rates: %s Hz. Builder asks for %s Hz.") % [", ".join(listed), target])
	return _line("headset.rate_missing", TODO, TranslationServer.translate("Refresh rates: %s Hz, without %s Hz. Set %s Hz %s, or VR runs less smoothly.") % [", ".join(listed), target, target, where])


static func _where_rate(facts: Dictionary) -> String:
	var active := active_runtime(facts)
	match XrHeadsetNames.runtime(String(active.get("name", "")), String(active.get("path", ""))).get("id", ""):
		XrHeadsetNames.PC_VR:
			return TranslationServer.translate("in the settings of %s") % _name(XrHeadsetNames.PC_VR)
		XrHeadsetNames.VENDOR:
			return TranslationServer.translate("in %s, among the settings of the device") % _name(XrHeadsetNames.VENDOR)
	return TranslationServer.translate("in the settings of the headset's software")


## While Builder itself holds the headset (contract 6).
static func _live(live: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if bool(live.get("lost", false)):
		return [_line("live.lost", FAULT, TranslationServer.translate("The headset's software has ended the connection. Builder has to start again in VR mode: press Restart in VR mode."))]
	if bool(live.get("in_vr", false)):
		out.append(_line("live.on", DONE, TranslationServer.translate("VR is on.")))
	else:
		out.append(_line("live.waiting", TODO, TranslationServer.translate("Builder runs in VR mode and waits for the headset. Press Enter VR, then put the headset on.")))
	out.append(_line("live.software", NOTE, TranslationServer.translate("Software: %s", "the VR software that answered") % _software_name(live)))
	var given := float(live.get("rate_hz", 0.0))
	if bool(live.get("in_vr", false)):
		if given <= 0.0:
			out.append(_line("live.rate_unknown", UNKNOWN, TranslationServer.translate("The software does not tell the refresh rate.")))
		elif not bool(live.get("asked", false)):
			out.append(_line("live.rate_own", DONE if absf(given - TARGET_HZ) < 0.5 else TODO, TranslationServer.translate("Refresh rate: %s Hz. Builder could not ask for %s Hz; the headset's software sets it.") % [
				Fmt.number(given, 0), Fmt.count(int(TARGET_HZ))]))
		else:
			out.append(_line("live.rate", DONE if absf(given - TARGET_HZ) < 0.5 else TODO, TranslationServer.translate("Refresh rate: asked for %s Hz, given %s Hz.") % [
				Fmt.count(int(TARGET_HZ)), Fmt.number(given, 0)]))
		var graphics := float(live.get("gpu_ms", 0.0))
		var processor := maxf(float(live.get("cpu_main_ms", 0.0)), float(live.get("cpu_render_ms", 0.0)))
		if graphics > 0.0 or processor > 0.0:
			var budget := 1000.0 / (given if given > 0.0 else TARGET_HZ)
			out.append(_line("live.frames", DONE if maxf(graphics, processor) <= budget else TODO, TranslationServer.translate("Time per picture: graphics card %s ms, processor %s ms. Each has to stay under %s ms.") % [
				Fmt.number(graphics, 1), Fmt.number(processor, 1), Fmt.number(budget, 1)]))
	return out


static func _controllers(test: Dictionary, live: Dictionary) -> Array[Dictionary]:
	var source := live if not live.is_empty() else test
	var hands: Dictionary = source.get("hands", {})
	if source.is_empty() or hands.is_empty() or not (bool(source.get("worn", false)) or bool(source.get("in_vr", false))):
		return [_line("controllers.untested", UNKNOWN, TranslationServer.translate("Not known yet. The controllers show while the headset is worn: the test in step 3 looks for them.")),
			_line("controllers.wake", NOTE, _wake_text())]
	var seen: Array = [&"left", &"right"].filter(func(side: StringName) -> bool: return bool((hands[String(side)] as Dictionary)["seen"]))
	var profile := ""
	for side: String in hands:
		var of_hand := XrHeadsetNames.profile_key(String(hands[side]["profile"]))
		if bool(hands[side]["seen"]) or profile.is_empty():
			profile = of_hand if of_hand != XrHeadsetNames.NO_PROFILE else profile
	if profile == XrHeadsetNames.HANDS_PROFILE:
		return [_line("controllers.hands", TODO, TranslationServer.translate("The headset follows your bare hands. Pick up the controllers and press a button on each: Builder needs their buttons."))]
	if seen.is_empty():
		return [_line("controllers.none", TODO, TranslationServer.translate("No controller is seen. %s") % _wake_text())]
	if seen.size() == 1:
		return [_line("controllers.one", TODO, (TranslationServer.translate("Only the left controller is seen. %s") if seen[0] == &"left" else TranslationServer.translate("Only the right controller is seen. %s")) % _wake_text())]
	if profile.is_empty():
		return [_line("controllers.no_profile", TODO, TranslationServer.translate("Both controllers are seen, but the software does not say which buttons they have. Press a button on each, then test again."))]
	if profile == XrHeadsetNames.SIMPLE_PROFILE:
		return [_line("controllers.simple", TODO, TranslationServer.translate("Both controllers are seen, but only with their two main buttons. Restart the headset's software, then test again."))]
	return [_line("controllers.both", DONE, TranslationServer.translate("Both controllers are seen: %s.") % XrHeadsetNames.controller(profile))]


static func _wake_text() -> String:
	return TranslationServer.translate("To wake a controller, press any button on it and hold it in front of the headset. If it stays dark, change its battery.")


static func _computer(facts: Dictionary) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var card := String(facts["gpu"])
	var free := int(facts["gpu_free_mb"])
	if card.is_empty():
		out.append(_line("computer.card_unknown", UNKNOWN, TranslationServer.translate("Builder cannot tell which graphics card draws its picture.")))
	elif SOFTWARE_RENDERERS.any(func(name_: String) -> bool: return card.to_lower().contains(name_)):
		out.append(_line("computer.no_card", FAULT, TranslationServer.translate("Builder draws without a graphics card (%s). VR needs one: install its driver.") % card))
	elif free < 0:
		out.append(_line("computer.card_free_unknown", UNKNOWN, TranslationServer.translate("Graphics card: %s. Its free memory is not known.") % card))
	elif free < GPU_FREE_MB:
		out.append(_line("computer.card_full", TODO, TranslationServer.translate("Graphics card: %s, %s of %s GB free. That is little: close other programs that draw in 3D or play video.") % [card, _gb(free), _gb(int(facts["gpu_total_mb"]))]))
	else:
		out.append(_line("computer.card", DONE, TranslationServer.translate("Graphics card: %s, %s of %s GB free.") % [card, _gb(free), _gb(int(facts["gpu_total_mb"]))]))
	var memory := int(facts["memory_free_mb"])
	if memory < 0:
		out.append(_line("computer.memory_unknown", UNKNOWN, TranslationServer.translate("Builder cannot tell how much memory is free.")))
	elif memory < MEMORY_FREE_MB:
		out.append(_line("computer.memory_low", TODO, TranslationServer.translate("Little memory is free: %s of %s GB. Restart the PC before a long session.") % [_gb(memory), _gb(int(facts["memory_total_mb"]))]))
	else:
		out.append(_line("computer.memory", DONE, TranslationServer.translate("Memory: %s of %s GB free.") % [_gb(memory), _gb(int(facts["memory_total_mb"]))]))
	match facts["power"]:
		"mains":
			out.append(_line("computer.mains", DONE, TranslationServer.translate("The PC runs on mains power.")))
		"battery":
			out.append(_line("computer.battery", TODO, TranslationServer.translate("The PC runs on its battery, which slows the graphics card. Plug it in.")))
		_:
			out.append(_line("computer.power_unknown", UNKNOWN, TranslationServer.translate("Builder cannot tell whether the PC runs on mains power.")))
	return out


static func _gb(megabytes: int) -> String:
	return Fmt.number(megabytes / 1024.0, 1)


static func _name(runtime_id: String) -> String:
	return String(XrHeadsetNames.runtime_by_id(runtime_id)["name"])


static func _headset_name(choice: Dictionary) -> String:
	return String(XrHeadsetNames.headset(choice["headset"]).get("name", ""))


## A runtime's name as its own manifest gives it, or its file's.
static func _label(runtime: Dictionary) -> String:
	var own := String(runtime.get("name", ""))
	return own if not own.is_empty() else String(runtime["path"]).get_file()


## The runtime that answered, with its version.
static func _software_name(answer: Dictionary) -> String:
	return ("%s %s" % [answer.get("runtime", ""), answer.get("version", "")]).strip_edges()


static func _line(key: String, state: StringName, text: String) -> Dictionary:
	return {"key": key, "state": state, "text": text}


static func _step(id: StringName, title: String, lines: Array[Dictionary]) -> Dictionary:
	var state := DONE
	for line in lines:
		if line["state"] != NOTE and GRAVITY.find(line["state"]) > GRAVITY.find(state):
			state = line["state"]
	return {"id": id, "title": title, "state": state, "lines": lines}
