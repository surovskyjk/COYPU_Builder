class_name HeadsetHelperCapture
extends RefCounted
## The pictures of *Connect a headset* (T-324, scenarios `headset_helper_1280` and its Czech twin), driven by [CaptureDriver]: all good, no
## VR software, a headset asleep, and little memory. The facts are made up, so a picture shows nothing of the computer it is taken on,
## and no test process is started.

const CHECK := "headset_helper"
const RUNTIME := "/programs/vr/runtime.json"
const HAND := {"profile": "/interaction_profiles/oculus/touch_controller", "seen": true}

var _driver: CaptureDriver
var _main: Node
var _shell: UiShell


func _init(driver: CaptureDriver, main: Node, shell: UiShell) -> void:
	_driver = driver
	_main = main
	_shell = shell


## Coroutine.
func run(block: Dictionary) -> void:
	_shell.apply_preset(&"engineering")
	_shell.set_chrome_visible(true)
	var helper := _main.get_node("XrHeadsetHelper") as XrHeadsetHelper
	var dialog := helper.dialog()
	dialog.choose(XrHeadsetNames.HEADSETS[0]["id"], block["way"])
	await _driver._frames(10)
	await _shot("headset_ribbon")
	var desktop := _main.get_node("XrDesktop") as XrDesktop
	desktop._ask(XrSession.NO_RUNTIME)
	await _driver._frames(10)
	await _shot("headset_message")
	desktop.dialog().hide()
	# A PC on Wi-Fi in a public network, before anything was started, and with its headset asleep; the second wireless, with the firewall's hint.
	var on_wifi := {"network": "wireless", "network_public": "yes", "public_allowed": ["steam.exe", "vrserver.exe"], "usb": 0, "memory_free_mb": 4300}
	for state: Array in [
		["headset_untested", on_wifi.merged({"programs": []}), {}],
		["headset_untested_wireless", on_wifi.merged({"programs": [], "public_allowed": []}, true), {}, XrHeadsetAdvice.WIRELESS],
		["headset_linked", on_wifi, {}],
		["headset_all_good", {"runtimes": [{"path": RUNTIME, "name": "Example runtime", "library": "", "state": XrHeadsetFacts.OK_STATE}]}, _answer(XrHeadsetProbe.ANSWERED)],
		["headset_no_runtime", {"active": "", "runtimes": [], "programs": []}, {}],
		["headset_asleep", on_wifi, _answer(XrHeadsetProbe.ASLEEP)], ["headset_little_memory", {"memory_free_mb": 3072}, _answer(XrHeadsetProbe.ANSWERED)],
	]:
		var facts := _facts()
		facts.merge(state[1], true)
		dialog.choose(XrHeadsetNames.HEADSETS[0]["id"], state[3] if state.size() > 3 else block["way"])
		helper.show_facts(facts, state[2])
		dialog.open()
		await _driver._frames(10)
		await _shot(state[0])
		dialog.scroll().scroll_vertical = 100000
		await _driver._frames(5)
		await _shot(state[0] + "_end")
		dialog.hide()


func _shot(shot: String) -> void:
	await _driver._shot_png(shot, CHECK)


static func _facts() -> Dictionary:
	return {"platform": "Windows", "runtimes_known": true, "active": RUNTIME, "from_variable": false,
		"runtimes": [{"path": RUNTIME, "name": XrHeadsetNames.runtime_by_id(XrHeadsetNames.PC_VR)["name"], "library": "", "state": XrHeadsetFacts.OK_STATE}],
		"programs_known": true, "programs": ["vrserver"], "network": "wired", "network_public": "no",
		"public_allowed": [], "usb": 1, "gpu": "Graphics card 8 GB",
		"gpu_total_mb": 8192, "gpu_free_mb": 6656, "memory_total_mb": 32768, "memory_free_mb": 18432, "power": "mains"}


static func _answer(outcome: String) -> Dictionary:
	var worn := outcome == XrHeadsetProbe.ANSWERED
	return {"outcome": outcome, "detail": "", "runtime": "Example runtime", "version": "2.18.1", "system": "Example headset", "eye": [2064, 2208],
		"rates_hz": [72.0, 80.0, 90.0, 120.0], "rate_hz": 90.0, "initialised": true, "began": worn, "worn": worn, "hands": {"left": HAND, "right": HAND}}
