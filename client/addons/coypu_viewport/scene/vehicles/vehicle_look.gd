class_name VehicleLook
extends RefCounted
## Which kind of vehicle a car is drawn as (T-276). The catalogue may say it (`look`, `cab_ends`, `pantographs`); a car that says
## nothing, or a word this version does not know, is judged by its mode, its size, its place in the set and the plain words of its
## name. A look is generic: it never stands for one product. Nothing here fails: every car gets a look.

const EMU_END := &"emu_end"
const EMU_MID := &"emu_mid"
const DMU_RAILCAR := &"dmu_railcar"
const LOCO_ELECTRIC := &"loco_electric"
const LOCO_DIESEL := &"loco_diesel"
const COACH := &"coach"
const WAGON_COVERED := &"wagon_covered"
const WAGON_TANK := &"wagon_tank"
const WAGON_CONTAINER := &"wagon_container"
const WAGON_OPEN := &"wagon_open"
const WAGON_FLAT := &"wagon_flat"
const TRAM_CLASSIC_END := &"tram_classic_end"
const TRAM_LOWFLOOR_END := &"tram_lowfloor_end"
const TRAM_LOWFLOOR_MID := &"tram_lowfloor_mid"
const TROLLEYBUS := &"trolleybus"
const BUS := &"bus"
const SERVICE_CAR := &"service_car"

const ALL: Array[StringName] = [
	EMU_END, EMU_MID, DMU_RAILCAR, LOCO_ELECTRIC, LOCO_DIESEL, COACH, WAGON_COVERED, WAGON_TANK, WAGON_CONTAINER, WAGON_OPEN,
	WAGON_FLAT, TRAM_CLASSIC_END, TRAM_LOWFLOOR_END, TRAM_LOWFLOOR_MID, TROLLEYBUS, BUS, SERVICE_CAR,
]
const WAGONS: Array[StringName] = [WAGON_COVERED, WAGON_TANK, WAGON_CONTAINER, WAGON_OPEN, WAGON_FLAT]
const ROAD: Array[StringName] = [TROLLEYBUS, BUS, SERVICE_CAR]
const TRAMS: Array[StringName] = [TRAM_CLASSIC_END, TRAM_LOWFLOOR_END, TRAM_LOWFLOOR_MID]

const CAB_ENDS: Array[String] = ["front", "rear", "both", "none"]

## The plain words of a car's or a set's name that give a rail vehicle away, the first match winning. English and Czech, no products.
const _RAIL_WORDS := [
	["diesel loco|motorová lokomotiva|dieselová lokomotiva|shunter", LOCO_DIESEL],
	["loco|locomotive|lokomotiva|electric loco", LOCO_ELECTRIC],
	["tank wagon|tanker|cisterna|cisternový", WAGON_TANK],
	["container|kontejner|kontejnerový", WAGON_CONTAINER],
	["flat wagon|flatcar|plošinový|plošinový vůz|klanicový", WAGON_FLAT],
	["open wagon|hopper|gondola|otevřený vůz|vysokostěnný|výsypný", WAGON_OPEN],
	["wagon|van|freight|nákladní|krytý vůz", WAGON_COVERED],
	["coach|carriage|osobní vůz|coaches", COACH],
	["dmu|railcar|diesel|motorový vůz|motorová jednotka", DMU_RAILCAR],
]
## From this length a tram car of the usual floor height is a single four-axle car, not a module of a longer tram.
const _CLASSIC_TRAM_LENGTH_M := 12.5
const _BUS_LENGTH_M := 7.5


## The look of the car `spec`: a `CarSpecDTO` dictionary with the set's `mode`, `set_name`, `set_index` and `set_count` that
## [TrainsetNode] adds. A bare dictionary is a rail car on its own.
static func of(spec: Dictionary) -> StringName:
	var stated := StringName(str(spec.get("look", "")))
	if stated in ALL:
		return stated
	var mode := str(spec.get("mode", "heavy_rail"))
	var length := float(spec.get("length_m", 0.0))
	var is_end := _is_end(spec)
	match mode:
		"trolleybus":
			return TROLLEYBUS
		"road_service":
			return BUS if length >= _BUS_LENGTH_M else SERVICE_CAR
		"light_rail_tram":
			if int(spec.get("set_count", 1)) == 1 and length >= _CLASSIC_TRAM_LENGTH_M:
				return TRAM_CLASSIC_END
			return TRAM_LOWFLOOR_END if is_end else TRAM_LOWFLOOR_MID
	for text: String in [str(spec.get("name", "")), str(spec.get("set_name", ""))]:
		var found := _by_words(text)
		if not found.is_empty():
			if found == DMU_RAILCAR and not is_end:
				return EMU_MID
			return found
	if int(spec.get("set_count", 1)) == 1:
		return DMU_RAILCAR
	return EMU_END if is_end else EMU_MID


## Which ends of the car have a driver's cab, as (front, rear).
static func cabs(spec: Dictionary, look: StringName) -> Array[bool]:
	var stated := str(spec.get("cab_ends", ""))
	if stated in CAB_ENDS:
		return [stated == "front" or stated == "both", stated == "rear" or stated == "both"]
	var index := int(spec.get("set_index", 0))
	var count := int(spec.get("set_count", 1))
	match look:
		LOCO_ELECTRIC, LOCO_DIESEL, TRAM_CLASSIC_END, TROLLEYBUS, BUS, SERVICE_CAR:
			return [true, true]
		EMU_END, TRAM_LOWFLOOR_END, DMU_RAILCAR:
			if count == 1:
				return [true, true]
			return [index < count - 1, index == count - 1]
	return [false, false]


## How many pantographs (or, on a trolleybus, pairs of poles) stand on the roof.
static func pantographs(spec: Dictionary, look: StringName) -> int:
	var stated: Variant = spec.get("pantographs")
	if (stated is int or stated is float) and float(stated) >= 0.0:
		return mini(int(stated), 2)
	match look:
		LOCO_ELECTRIC:
			return 2
		TRAM_CLASSIC_END, TROLLEYBUS:
			return 1
		EMU_END:
			return 1 if int(spec.get("set_index", 0)) == 0 else 0
		TRAM_LOWFLOOR_MID:
			return 1 if int(spec.get("set_index", 0)) == int(int(spec.get("set_count", 1)) / 2.0) else 0
		TRAM_LOWFLOOR_END:
			return 1 if int(spec.get("set_count", 1)) <= 2 and int(spec.get("set_index", 0)) == 0 else 0
	return 0


## Whether a wheelset pair of this car is one axle: on a road vehicle, and wherever two axles of the stated wheelbase would touch.
static func has_single_axles(spec: Dictionary, look: StringName) -> bool:
	return look in ROAD or float(spec.get("bogie_wheelbase_m", 0.0)) < float(spec.get("wheel_diameter_m", 0.0))


static func _is_end(spec: Dictionary) -> bool:
	var index := int(spec.get("set_index", 0))
	return index == 0 or index == int(spec.get("set_count", 1)) - 1


static func _by_words(text: String) -> StringName:
	var padded := " %s " % " ".join(text.to_lower().replace("-", " ").replace(",", " ").replace("+", " ").split(" ", false))
	for row: Array in _RAIL_WORDS:
		for word: String in String(row[0]).split("|"):
			if padded.contains(" %s " % word):
				return row[1]
	return &""
