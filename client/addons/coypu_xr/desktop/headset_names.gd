class_name XrHeadsetNames
extends RefCounted
## The products the headset helper knows (T-324), as data: the only place that names one. Everything else takes a name from here or from
## the runtime's own manifest, so a product that is not listed gets the general texts and "not known" for what only a listed one can tell.

## The headsets of the choice in step 2. `usb` is how Windows names the maker's devices on a USB port.
const HEADSETS: Array[Dictionary] = [
	{"id": "reference", "name": "Meta Quest 3", "usb": "VID_2833"},
]
const OTHER_HEADSET := "other"

## The OpenXR runtimes: `match` finds one by the name or the path of its manifest, `programs` are the processes of which one runs while
## it is in use, `firewall` the programs the headset has to reach through the PC's firewall, and `app` is the app in the reference headset that connects to it ("" where the headset's own menu does it).
const PC_VR := "pc_vr"
const VENDOR := "vendor"
## What the vendor's own link is called in the headset's menus: over the cable, over Wi-Fi, and the button that starts it.
const VENDOR_MENU := {"cable": "Link", "wireless": "Air Link", "start": "Launch"}
const RUNTIMES: Array[Dictionary] = [
	{"id": PC_VR, "name": "SteamVR", "match": ["steamvr", "steamxr"], "programs": ["vrserver", "vrmonitor"],
		"firewall": ["steam.exe", "vrserver.exe"], "app": "Steam Link"},
	{"id": VENDOR, "name": "Meta Horizon Link", "match": ["oculus", "meta horizon", "meta quest", "horizon link"],
		"programs": ["OVRServer_x64"], "firewall": ["ovrserver_x64.exe"], "app": ""},
]
## The program the reference headset's app belongs to on the PC, which has to be signed in.
const PC_VR_LAUNCHER := "Steam"
const PC_VR_SHARING := "Remote Play"

## The controllers by the last part of their interaction profile's path.
const CONTROLLERS := {
	"oculus/touch_controller": "Touch",
	"facebook/touch_controller_pro": "Touch Pro",
	"meta/touch_controller_plus": "Touch Plus",
	"valve/index_controller": "Index",
	"htc/vive_controller": "Vive",
	"htc/vive_focus3_controller": "Vive Focus 3",
	"microsoft/motion_controller": "Motion Controller",
	"bytedance/pico4_controller": "Pico 4",
}
const HANDS_PROFILE := "ext/hand_interaction_ext"
const SIMPLE_PROFILE := "khr/simple_controller"
const NO_PROFILE := "none"


## The entry of the runtime whose manifest has this name and path, or an empty one.
static func runtime(manifest_name: String, path: String) -> Dictionary:
	for key: String in [manifest_name.to_lower(), path.to_lower().replace("\\", "/")]:
		for entry in RUNTIMES:
			for part: String in entry["match"]:
				if not key.is_empty() and key.contains(part):
					return entry
	return {}


static func runtime_by_id(id: String) -> Dictionary:
	for entry in RUNTIMES:
		if entry["id"] == id:
			return entry
	return {}


## The entry of a headset of the choice, or an empty one for any other.
static func headset(id: String) -> Dictionary:
	for entry in HEADSETS:
		if entry["id"] == id:
			return entry
	return {}


## Every process name of the table.
static func programs() -> PackedStringArray:
	var out := PackedStringArray()
	for entry in RUNTIMES:
		out.append_array(entry["programs"])
	return out


## Every program of the table that has to be reached through the firewall, in small letters.
static func firewall_programs() -> PackedStringArray:
	var out := PackedStringArray()
	for entry in RUNTIMES:
		out.append_array(entry["firewall"])
	return out


## The short form of an interaction profile's path: "/interaction_profiles/oculus/touch_controller" gives "oculus/touch_controller".
static func profile_key(profile: String) -> String:
	return profile.trim_prefix("/interaction_profiles/")


## The name of the controllers with this profile, or its short path where the table has none.
static func controller(profile: String) -> String:
	var key := profile_key(profile)
	return String(CONTROLLERS.get(key, key))
