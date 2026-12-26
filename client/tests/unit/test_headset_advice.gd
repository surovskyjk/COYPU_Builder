extends GdUnitTestSuite
## The headset helper's advice (T-324, contract 3, acceptance 1): a table of facts, each with the step, its state, and the sentence in English
## and in Czech. Also the one thing to do next, the instructions of each way, and the report without private data.

const ADVICE := preload("res://addons/coypu_xr/desktop/headset_advice.gd")
const PLATFORM_JSON := "/programs/vr/steamxr_win64.json"
const VENDOR_JSON := "/programs/oculus-runtime/oculus_openxr_64.json"
const CABLE := {"headset": "reference", "way": "cable"}
const AIR := {"headset": "reference", "way": "wireless"}
const OTHER := {"headset": "other", "way": "cable"}
const OTHER_AIR := {"headset": "other", "way": "wireless"}
const HANDS := {"left": {"profile": "/interaction_profiles/oculus/touch_controller", "seen": true},
	"right": {"profile": "/interaction_profiles/oculus/touch_controller", "seen": true}}

var _locale := ""


func before() -> void:
	_locale = TranslationServer.get_locale()


func after_test() -> void:
	TranslationServer.set_locale(_locale)


## A PC on which all is well, with a change or two.
static func _facts(changes: Dictionary = {}) -> Dictionary:
	var facts := {"platform": "Windows", "runtimes_known": true, "active": PLATFORM_JSON, "from_variable": false,
		"runtimes": [_runtime(PLATFORM_JSON, "SteamVR")], "programs_known": true, "programs": ["vrserver"], "network": "wired",
		"network_public": "no", "public_allowed": [], "usb": 1, "gpu": "Example GPU", "gpu_total_mb": 8192, "gpu_free_mb": 6144, "memory_total_mb": 32768,
		"memory_free_mb": 16384, "power": "mains"}
	facts.merge(changes, true)
	return facts


static func _runtime(path: String, name_: String, state: String = "ok") -> Dictionary:
	return {"path": path, "name": name_, "library": "/programs/vr/client.dll", "state": state}


static func _answer(changes: Dictionary = {}) -> Dictionary:
	var answer := {"outcome": "answered", "detail": "", "runtime": "SteamVR/OpenXR", "version": "2.18.1", "system": "Example headset", "last": true, "eye": [2064, 2208],
		"rates_hz": [72.0, 90.0, 120.0], "rate_hz": 90.0, "initialised": true, "began": true, "worn": true, "hands": HANDS.duplicate(true)}
	answer.merge(changes, true)
	return answer


static func _hands(left: Array, right: Array) -> Dictionary:
	return {"hands": {"left": {"profile": left[0], "seen": left[1]}, "right": {"profile": right[0], "seen": right[1]}}}


## Each row: facts, choice, test, live; then the step, its state, the line's key, and what it says in English and in Czech.
static func _table() -> Array[Array]:
	var none := {"active": "", "runtimes": []}
	var touch := "/interaction_profiles/oculus/touch_controller"
	return [
		[{}, CABLE, {}, {}, "software", "done", "software.active", "SteamVR is installed and active.", "SteamVR: nainstalováno a aktivní."],
		[none, CABLE, {}, {}, "software", "fault", "software.none", "No VR software for a headset is installed", "není nainstalovaný žádný software pro brýle"],
		[none, CABLE, {}, {}, "software", "fault", "software.which", "For Meta Quest 3 that is SteamVR, or the maker's own program Meta Horizon Link.", "Pro Meta Quest 3 je to SteamVR, nebo program výrobce Meta Horizon Link."],
		[none, OTHER, {}, {}, "software", "fault", "software.which_other", "It has to support OpenXR.", "Musí podporovat OpenXR."],
		[{"runtimes_known": false, "active": "", "runtimes": []}, CABLE, {}, {}, "software", "unknown", "software.unread", "could not read which VR software", "nemohl přečíst, jaký software pro VR"],
		[{"active": "", "runtimes": [_runtime(VENDOR_JSON, "Oculus")]}, CABLE, {}, {}, "software", "fault", "software.not_chosen", "Oculus is installed, but it is not set as the active OpenXR software", "Oculus: nainstalováno, ale v tomto počítači není nastaveno"],
		[{"runtimes": [_runtime(PLATFORM_JSON, "SteamVR", "missing")]}, CABLE, {}, {}, "software", "fault", "software.missing", "a file that does not exist: " + PLATFORM_JSON, "soubor, který neexistuje: " + PLATFORM_JSON],
		[{"runtimes": [_runtime(PLATFORM_JSON, "SteamVR", "broken")]}, CABLE, {}, {}, "software", "fault", "software.broken", "cannot be read: " + PLATFORM_JSON, "nelze přečíst: " + PLATFORM_JSON],
		[{"runtimes": [_runtime(PLATFORM_JSON, "SteamVR", "library")]}, CABLE, {}, {}, "software", "fault", "software.no_library", "SteamVR is active, but its program file is missing: /programs/vr/client.dll", "SteamVR je aktivní, ale chybí soubor programu: /programs/vr/client.dll"],
		[{"runtimes": [_runtime(PLATFORM_JSON, "SteamVR"), _runtime(VENDOR_JSON, "Oculus")]}, CABLE, {}, {}, "software", "done", "software.others", "Also installed: Oculus.", "Dále nainstalováno: Oculus."],
		[{"runtimes": [_runtime(PLATFORM_JSON, "SteamVR"), _runtime(VENDOR_JSON, "Oculus")]}, CABLE, {}, {}, "software", "done", "software.where", "Settings and General", "obecné (General)"],
		[{"from_variable": true}, CABLE, {}, {}, "software", "done", "software.variable", "The variable XR_RUNTIME_JSON chooses", "určuje proměnná XR_RUNTIME_JSON"],
		[none, CABLE, {}, {}, "connection", "todo", "connection.after_software", "Do step 1 first.", "Nejdřív udělejte krok 1."],
		[{}, CABLE, {}, {}, "connection", "done", "connection.how", "a. PC: start Steam and sign in.", "a. Počítač: spusťte Steam a přihlaste se."],
		[{}, CABLE, {}, {}, "connection", "done", "connection.runs", "SteamVR is running.", "SteamVR běží."],
		[{"programs": []}, CABLE, {}, {}, "connection", "todo", "connection.not_running", "then press Test the connection. SteamVR is not running yet.", "a pak stiskněte Vyzkoušet připojení. SteamVR ještě neběží."],
		[{"programs_known": false, "programs": []}, CABLE, {}, {}, "connection", "unknown", "connection.program_unknown", "cannot tell whether SteamVR is running", "nepozná, zda SteamVR běží"],
		[{"programs": []}, CABLE, {"outcome": "no_headset"}, {}, "connection", "todo", "connection.not_running", "SteamVR is not running", "SteamVR ještě neběží"],
		[{}, CABLE, {"outcome": "no_headset"}, {}, "connection", "todo", "connection.runs_alone", "SteamVR is running, but without a headset", "SteamVR běží, ale bez brýlí"],
		[{"usb": 0}, CABLE, {}, {}, "connection", "done", "connection.usb_not_seen", "does not see the headset on a USB port", "na portu USB nevidí"],
		[{"usb": 0, "programs": []}, CABLE, {}, {}, "connection", "todo", "connection.usb_not_seen", "does not see the headset on a USB port", "na portu USB nevidí"],
		[{"usb": -1}, CABLE, {}, {}, "connection", "unknown", "connection.usb_unread", "could not read the USB ports", "nemohl přečíst porty USB"],
		[{}, OTHER, {}, {}, "connection", "unknown", "connection.usb_unknown", "cannot check the cable of this headset", "Kabel těchto brýlí Builder ověřit neumí"],
		[{}, AIR, {}, {}, "connection", "done", "connection.wired", "connected to its network by cable", "k síti připojený kabelem"],
		[{"network": "wireless"}, AIR, {}, {}, "connection", "done", "connection.pc_on_wifi", "This PC is on Wi-Fi itself", "Sám počítač je připojený přes Wi-Fi"],
		[{"network": "wireless"}, CABLE, {}, {}, "connection", "done", "connection.cable_on_wifi", "has to be in the same network", "brýle musí být ve stejné síti"],
		[{"network": "none"}, CABLE, {}, {}, "connection", "fault", "connection.no_network", "This PC has no network", "není v žádné síti"],
		[{"network": "none"}, AIR, {}, {}, "connection", "fault", "connection.no_network", "This PC has no network", "není v žádné síti"],
		[{"network": "unknown"}, AIR, {}, {}, "connection", "unknown", "connection.network_unknown", "how this PC is connected to the network", "jak je počítač připojený k síti"],
		[{"network_public": "yes"}, AIR, {}, {}, "connection", "done", "connection.public", "If the headset does not find this PC: Windows treats this network as public", "Kdyby brýle počítač nenašly: Windows považuje tuto síť za veřejnou"],
		[{"network_public": "yes", "public_allowed": ["vrserver.exe"]}, CABLE, {}, {}, "connection", "done", "connection.public", "its firewall may keep the headset out", "brána firewall může brýle blokovat"],
		[{"programs": [], "usb": 0}, CABLE, _answer({"outcome": "asleep", "began": false, "worn": false}), {}, "connection", "done", "connection.works", "The headset is connected.", "Brýle jsou připojené."],
		[{"usb": 0, "programs": [], "network_public": "yes"}, CABLE, _answer(), {}, "connection", "done", "connection.works", "The headset is connected.", "Brýle jsou připojené."],
		[{"network": "wireless"}, AIR, _answer(), {}, "connection", "done", "connection.pc_on_wifi", "the picture may stutter", "se obraz může trhat"],
		[{}, CABLE, {}, {}, "headset", "todo", "headset.untested", "Press Test the connection, then put the headset on within 20 seconds.", "Stiskněte Vyzkoušet připojení a do 20 sekund si nasaďte brýle."],
		[{}, CABLE, _answer(), {}, "headset", "done", "headset.answers", "The headset answers", "Brýle odpovídají"],
		[{}, CABLE, _answer(), {}, "headset", "done", "headset.eye", "2064 × 2208 pixels", "2064 × 2208 pixelů"],
		[{}, CABLE, _answer(), {}, "headset", "done", "headset.rates", "Refresh rates: 72, 90, 120 Hz. Builder asks for 90 Hz.", "Obnovovací frekvence: 72, 90, 120 Hz. Builder požádá o 90 Hz."],
		[{}, CABLE, _answer({"rates_hz": [60.0, 72.0]}), {}, "headset", "todo", "headset.rate_missing", "Set 90 Hz in the settings of SteamVR", "Nastavte 90 Hz v nastavení softwaru SteamVR"],
		[{}, CABLE, _answer({"rates_hz": [], "rate_hz": 0.0}), {}, "headset", "done", "headset.rate_own", "Set it to 90 Hz yourself", "Nastavte 90 Hz sami"],
		[{}, CABLE, _answer({"outcome": "asleep", "began": false, "worn": false}), {}, "headset", "todo", "headset.asleep", "connected but asleep", "připojené, ale spí"],
		[{}, CABLE, _answer({"outcome": "asleep", "worn": false}), {}, "headset", "todo", "headset.not_worn", "nobody wore it", "nikdo neměl nasazené"],
		[{}, CABLE, {"outcome": "no_runtime"}, {}, "headset", "fault", "headset.refused", "did not answer Builder. Close it, start it again", "Builderu neodpověděl. Zavřete ho, znovu ho spusťte"],
		[{"programs": []}, CABLE, {"outcome": "no_runtime"}, {}, "headset", "todo", "headset.not_connected", "No headset is connected yet, or its software did not start", "Brýle ještě nejsou připojené, nebo se nespustil jejich software"],
		[{}, CABLE, {"outcome": "no_instance"}, {}, "headset", "todo", "headset.not_connected", "No headset is connected yet", "Brýle ještě nejsou připojené"],
		[none, CABLE, {"outcome": "no_runtime"}, {}, "headset", "fault", "headset.no_runtime", "Do step 1 first", "Nejdřív udělejte krok 1"],
		[{}, CABLE, {"outcome": "no_headset"}, {}, "headset", "fault", "headset.none", "no headset is connected to it", "žádné brýle k němu nejsou připojené"],
		[{}, CABLE, {"outcome": "graphics"}, {}, "headset", "fault", "headset.graphics", "Update the graphics driver", "Aktualizujte ovladač grafické karty"],
		[{}, CABLE, {"outcome": "no_session"}, {}, "headset", "fault", "headset.no_session", "refused to show a picture", "odmítl ukázat obraz"],
		[{}, CABLE, {"outcome": "timeout"}, {}, "headset", "fault", "headset.timeout", "No answer within 60 seconds", "Do 60 sekund nepřišla odpověď"],
		[{}, CABLE, {"outcome": "failed"}, {}, "headset", "fault", "headset.failed", "ended without an answer", "skončil bez odpovědi"],
		[{}, CABLE, {}, {}, "controllers", "unknown", "controllers.untested", "Not known yet", "Zatím není známo"],
		[{}, CABLE, _answer({"outcome": "asleep", "worn": false}), {}, "controllers", "unknown", "controllers.wake", "press any button on it", "stisknutím kteréhokoli tlačítka"],
		[{}, CABLE, _answer(), {}, "controllers", "done", "controllers.both", "Both controllers are seen: Touch.", "Oba ovladače jsou vidět: Touch."],
		[{}, CABLE, _answer(_hands(["", false], ["/interaction_profiles/none", false])), {}, "controllers", "todo", "controllers.none", "No controller is seen", "Není vidět žádný ovladač"],
		[{}, CABLE, _answer(_hands([touch, true], ["", false])), {}, "controllers", "todo", "controllers.one", "Only the left controller", "jen levý ovladač"],
		[{}, CABLE, _answer(_hands(["", false], [touch, true])), {}, "controllers", "todo", "controllers.one", "Only the right controller", "jen pravý ovladač"],
		[{}, CABLE, _answer(_hands(["/interaction_profiles/ext/hand_interaction_ext", true], ["/interaction_profiles/ext/hand_interaction_ext", true])), {}, "controllers", "todo", "controllers.hands", "bare hands", "prázdné ruce"],
		[{}, CABLE, _answer(_hands(["/interaction_profiles/khr/simple_controller", true], ["/interaction_profiles/khr/simple_controller", true])), {}, "controllers", "todo", "controllers.simple", "two main buttons", "dvěma hlavními tlačítky"],
		[{}, CABLE, _answer(_hands(["", true], ["", true])), {}, "controllers", "todo", "controllers.no_profile", "does not say which buttons", "neříká, jaká mají tlačítka"],
		[{}, CABLE, {}, {}, "computer", "done", "computer.card", "Example GPU, 6.0 of 8.0 GB free", "Example GPU, volné 6,0 z 8,0 GB"],
		[{"gpu_free_mb": 1024}, CABLE, {}, {}, "computer", "todo", "computer.card_full", "1.0 of 8.0 GB free. That is little", "volné 1,0 z 8,0 GB. To je málo"],
		[{"gpu_free_mb": -1}, CABLE, {}, {}, "computer", "unknown", "computer.card_free_unknown", "Its free memory is not known", "Kolik má volné paměti, není známo"],
		[{"gpu": "llvmpipe (LLVM 18)"}, CABLE, {}, {}, "computer", "fault", "computer.no_card", "without a graphics card", "bez grafické karty"],
		[{"gpu": ""}, CABLE, {}, {}, "computer", "unknown", "computer.card_unknown", "which graphics card", "která grafická karta"],
		[{"memory_free_mb": 3072}, CABLE, {}, {}, "computer", "todo", "computer.memory_low", "Little memory is free: 3.0 of 32.0 GB. Restart the PC before a long session.", "Volné paměti je málo: 3,0 z 32,0 GB. Před delší prohlídkou restartujte počítač."],
		[{"memory_free_mb": -1}, CABLE, {}, {}, "computer", "unknown", "computer.memory_unknown", "how much memory", "kolik paměti"],
		[{"power": "battery"}, CABLE, {}, {}, "computer", "todo", "computer.battery", "runs on its battery", "běží na baterii"],
		[{"power": "unknown"}, CABLE, {}, {}, "computer", "unknown", "computer.power_unknown", "runs on mains power", "napájený ze sítě"],
		[{}, CABLE, {}, _answer({"in_vr": false}), "headset", "todo", "live.waiting", "waits for the headset", "čeká na brýle"],
		[{}, CABLE, {}, _answer({"in_vr": false, "lost": true}), "headset", "fault", "live.lost", "press Restart in VR mode", "stiskněte Restartovat v režimu VR"],
		[{}, CABLE, {}, _answer({"in_vr": false, "lost": true}), "connection", "todo", "connection.lost", "has ended", "skončilo"],
		[{}, CABLE, {}, _answer({"in_vr": true, "asked": true, "gpu_ms": 6.0, "cpu_main_ms": 4.0, "cpu_render_ms": 5.0}), "headset", "done", "live.frames", "graphics card 6.0 ms, processor 5.0 ms. Each has to stay under 11.1 ms", "grafická karta 6,0 ms, procesor 5,0 ms. Každý musí zůstat pod 11,1 ms"],
		[{}, CABLE, {}, _answer({"in_vr": true, "asked": true, "rate_hz": 72.0}), "headset", "todo", "live.rate", "asked for 90 Hz, given 72 Hz", "požadováno 90 Hz, skutečně 72 Hz"],
		[{}, CABLE, {}, _answer({"in_vr": true, "asked": false, "rate_hz": 72.0}), "headset", "todo", "live.rate_own", "could not ask for 90 Hz", "O 90 Hz Builder požádat nemohl"],
	]


func test_each_combination_of_facts_has_its_state_and_its_sentence_in_both_languages() -> void:
	var table := _table()
	assert_int(table.size()).is_greater_equal(25)
	for row in table:
		for language: Array in [["en", row[7]], ["cs", row[8]]]:
			TranslationServer.set_locale(language[0])
			var steps := ADVICE.steps(_facts(row[0]), row[1], row[2], row[3])
			var step: Dictionary = steps.filter(func(each: Dictionary) -> bool: return String(each["id"]) == row[4])[0]
			var lines: Array = (step["lines"] as Array).filter(func(line: Dictionary) -> bool: return line["key"] == row[6])
			assert_str(String(step["state"])).override_failure_message("%s: the step is %s, not %s" % [row[6], step["state"], row[5]]).is_equal(row[5])
			assert_int(lines.size()).override_failure_message("%s: no such line" % row[6]).is_greater(0)
			if not lines.is_empty():
				assert_str(lines[0]["text"]).contains(language[1])


## No sentence keeps a placeholder, and every one has its own Czech.
func test_no_sentence_is_left_unfilled_or_in_english() -> void:
	var same: Array[String] = ["headset.software", "live.software"]  # "Software: …" is the same word in both languages
	for row in _table():
		var texts := {}
		for language: String in ["en", "cs"]:
			TranslationServer.set_locale(language)
			for step in ADVICE.steps(_facts(row[0]), row[1], row[2], row[3]):
				for index in (step["lines"] as Array).size():
					var line: Dictionary = step["lines"][index]
					assert_str(line["text"]).not_contains("%s")
					var place := "%s/%d" % [step["id"], index]
					if language == "en":
						texts[place] = line["text"]
					elif not line["key"] in same:
						assert_str(line["text"]).is_not_equal(texts[place])


## What the user sees at the top of the window, and the blue button, after each action of a first session on a PC that is on Wi-Fi in a public
## network, with its VR software installed but not running, no headset yet and little memory (acceptance 1, the walk).
func test_the_walk_through_a_first_session() -> void:
	var pc := {"programs": [], "network": "wireless", "network_public": "yes", "usb": 0, "memory_free_mb": 4096}
	var linked := pc.merged({"programs": ["vrserver", "vrmonitor"]}, true)
	var asleep := _answer({"outcome": "asleep", "began": false, "worn": false})
	for way: Dictionary in [CABLE, AIR]:
		for row: Array in [
			["cold", pc, {}, {}, "Connect the headset first: do what step 2 lists, then press Test the connection.", "Nejdřív připojte brýle", "test"],
			["tested cold", pc, {"outcome": "no_instance"}, {}, "No headset is connected yet, or its software did not start.", "Brýle ještě nejsou připojené", "test"],
			["linked", linked, {}, {}, "Press Test the connection, then put the headset on within 20 seconds.", "Stiskněte Vyzkoušet připojení", "test"],
			["asleep", linked, asleep, {}, "The headset is connected but asleep. Press Test again", "Brýle jsou připojené, ale spí.", "test"],
			["asleep, read before the software ran", pc, asleep, {}, "The headset is connected but asleep.", "Brýle jsou připojené, ale spí.", "test"],
			["not worn", linked, _answer({"outcome": "asleep", "worn": false}), {}, "The headset is connected, but nobody wore it", "ale při testu je nikdo neměl nasazené", "test"],
			["worn, one controller asleep", linked, _answer(_hands(["", false], ["/interaction_profiles/oculus/touch_controller", true])), {}, "Only the right controller", "Je vidět jen pravý ovladač", "enter"],
			["all good, little memory", linked, _answer(), {}, "You can press Enter VR now.", "Už můžete stisknout Vstoupit do VR.", "enter"],
			["all good", linked.merged({"memory_free_mb": 20000}, true), _answer(), {}, "Everything is ready. Press Enter VR.", "Vše je připravené.", "enter"],
			["restarted, not worn yet", linked, {}, _answer({"in_vr": false}), "Builder runs in VR mode and waits", "Builder běží v režimu VR a čeká", "enter"],
			["in VR", linked, {}, _answer({"in_vr": true, "asked": true, "rate_hz": 72.0}), "VR is on.", "VR běží.", "enter"],
			["session lost", linked, {}, _answer({"in_vr": false, "lost": true}), "The headset's software has ended the connection.", "Software brýlí ukončil spojení.", "restart"],
		]:
			for language: Array in [["en", row[4]], ["cs", row[5]]]:
				TranslationServer.set_locale(language[0])
				var next := _next(row[1], way, row[2], row[3])
				assert_str(next["text"]).override_failure_message("%s, %s: %s" % [row[0], way["way"], next["text"]]).contains(language[1])
				assert_str(String(next["action"])).override_failure_message("%s: %s" % [row[0], next["action"]]).is_equal(row[6])


static func _next(changes: Dictionary, choice: Dictionary, test: Dictionary, live: Dictionary = {}) -> Dictionary:
	return ADVICE.next_of(ADVICE.steps(_facts(changes), choice, test, live), test, live)


func test_what_makes_vr_impossible_comes_first() -> void:
	TranslationServer.set_locale("en")
	var none := _next({"usb": 0, "active": "", "runtimes": []}, CABLE, {"outcome": "no_runtime"})
	assert_str(none["text"]).starts_with("No VR software")
	assert_str(String(none["action"])).is_equal("check")
	assert_str(_next({"gpu": "llvmpipe"}, CABLE, {})["text"]).starts_with("Builder draws without a graphics card")
	# A refresh rate that is not listed never stands in the way of VR.
	assert_str(_next({}, CABLE, _answer({"rates_hz": [60.0]}))["text"]).starts_with("You can press Enter VR now.")


## With rules that let the headset's software in on a public network, nothing is said about the firewall.
func test_the_public_network_is_no_matter_where_the_firewall_lets_the_software_in() -> void:
	var facts := _facts({"network_public": "yes", "public_allowed": ["steam.exe", "vrserver.exe"]})
	for way: Dictionary in [CABLE, AIR]:
		for line: Dictionary in ADVICE.steps(facts, way, {})[1]["lines"]:
			assert_str(line["key"]).is_not_equal("connection.public")


## An answer counts for five minutes, and while the runtime's program is not known to have ended.
func test_an_answer_ages() -> void:
	assert_bool(ADVICE.still_counts(_facts(), 299.0)).is_true()
	assert_bool(ADVICE.still_counts(_facts(), 301.0)).is_false()
	assert_bool(ADVICE.still_counts(_facts({"programs": []}), 5.0)).is_false()
	assert_bool(ADVICE.still_counts(_facts({"programs": [], "programs_known": false}), 5.0)).is_true()


## Contract 4: the reference headset has its own order for each way and each software; any other gets the general one.
func test_each_way_has_its_own_instructions() -> void:
	TranslationServer.set_locale("en")
	var seen := {}
	for runtime_id: String in ["pc_vr", "vendor", ""]:
		for wireless: bool in [false, true]:
			var lines := ADVICE.instructions(runtime_id, true, wireless)
			assert_int(lines.size()).is_between(3, 5)
			seen["\n".join(lines)] = true
			assert_bool("USB" in "\n".join(lines)).is_equal(not wireless and not runtime_id.is_empty())
	assert_int(seen.size()).is_equal(6)
	assert_array(Array(ADVICE.instructions("pc_vr", false, true))).is_equal(Array(ADVICE.instructions("", true, true)))
	assert_str("\n".join(ADVICE.instructions("pc_vr", true, false))).contains("Steam Link")
	assert_str("\n".join(ADVICE.instructions("vendor", true, false))).not_contains("Steam Link")
	assert_str("\n".join(ADVICE.instructions("vendor", true, true))).contains("Air Link")


## Contract 5: no user, no computer, no folder of theirs and no serial number, in any spelling.
func test_the_report_holds_nothing_private() -> void:
	var profile := "C:" + "\\Users\\" + "novak"
	var text := "a %s\\AppData\\vr.json b %s/x c \"%s\\\\y\" d NOVAK e PC-NOVAK-7 f 1WMHH8123456789 g XR_ERROR_FORM_FACTOR_UNAVAILABLE h novakova" % [
		profile, profile.replace("\\", "/"), profile.replace("\\", "\\\\")]
	var clean := XrHeadsetReport.clean(text, profile, ["Novak", "PC-NOVAK-7", ""])
	assert_str(clean).not_contains("Users")
	assert_str(clean.to_lower().replace("novakova", "")).not_contains("novak")
	assert_str(clean).not_contains("1WMHH8123456789")
	assert_str(clean).contains("XR_ERROR_FORM_FACTOR_UNAVAILABLE")
	assert_str(clean).contains("novakova")
	TranslationServer.set_locale("en")
	var steps := ADVICE.steps(_facts(), CABLE, _answer())
	var report := XrHeadsetReport.text_of(_facts(), CABLE, _answer(), {}, steps)
	for part: String in ["SteamVR is installed and active.", "[Done]", "test.outcome = \"answered\"", "Meta Quest 3, cable"]:
		assert_str(report).contains(part)
