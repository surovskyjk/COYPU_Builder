class_name BuildingChecks
extends RefCounted
## The names and the sentences of the building-rule checks (T-285): stations, platforms, the ballast bed, the free space beside the
## track, a track's end and level crossings. [ChecksSession] reads them where its own checks end, so an issue of these checks shows as
## any other does. Every value and limit is the backend's.

const KEY_PREFIX := "check."
const TRACK_END := "track_end.buffer_stop"
const ANGLE_UNIT := "°"
const SPEED_UNIT := "km/h"


## The sentence template of a check's key, or "" for a check that is not one of these.
static func template_of(key: String, bound := "") -> String:
	match key.trim_prefix(KEY_PREFIX):
		"track_spacing.station_min":
			return TranslationServer.translate("The spacing to {other} is below the minimum in a station")
		"radius.station.min":
			return TranslationServer.translate("The radius at {at} is below the minimum in a station")
		"radius.at_platform.min":
			return TranslationServer.translate("The radius at {at} is below the minimum along a platform")
		"gradient.station.max":
			return TranslationServer.translate("The grade at {at} is above the maximum in a station")
		"gradient.at_platform.max":
			return TranslationServer.translate("The grade at {at} is above the maximum along a platform")
		"platform.edge_height":
			if bound == "max":
				return TranslationServer.translate("The platform edge at {at} is too high above the rail")
			return TranslationServer.translate("The platform edge at {at} is too low above the rail")
		"platform.edge_offset":
			return TranslationServer.translate("The platform edge at {at} is closer to the track axis than the minimum")
		"ballast.depth":
			return TranslationServer.translate("The ballast under the sleeper at {at} is thinner than the minimum")
		"ballast.crown":
			return TranslationServer.translate("The ballast crown at {at} is narrower than the minimum")
		"track.welded_radius":
			return TranslationServer.translate("The radius at {at} is below the least one for welded rail on these sleepers")
		"track.welded_radius.anchor_1":
			return TranslationServer.translate("Welded rail needs an anchor on every sleeper at {at}")
		"track.welded_radius.anchor_2":
			return TranslationServer.translate("Welded rail needs an anchor on every second sleeper at {at}")
		"track.welded_radius.anchor_3":
			return TranslationServer.translate("Welded rail needs an anchor on every third sleeper at {at}")
		"track.welded_radius.other_sleepers":
			return TranslationServer.translate("The least radii of region {region} belong to {came}; check them for {now}")
		"free_space.obstacle":
			return TranslationServer.translate("{object} stands in the free space beside the track at {at}")
		"platform.safe_strip":
			return TranslationServer.translate("{object} stands on the safe strip of the platform at {at}")
		TRACK_END:
			return TranslationServer.translate("The track ends at {at} without a buffer stop")
		"crossing.speed":
			return TranslationServer.translate("{road} crosses at grade at {at}, where the line speed allows no level crossing")
		"crossing.protection":
			return TranslationServer.translate("The crossing with {road} at {at} needs lights or barriers at this line speed")
		"crossing.angle":
			return TranslationServer.translate("{road} crosses the track at {at} under too small an angle")
		"crossing.road_width":
			return TranslationServer.translate("{road} is narrower than the minimum on the crossing at {at}")
		"crossing.road_gradient":
			return TranslationServer.translate("{road} is too steep beside the crossing at {at}")
		"crossing.equipment_distance":
			return TranslationServer.translate("{object} stands too close to the track at the crossing at {at}")
	return ""


## The track a region came with and the one it lays now, for the sentence of its least radii: {came} and {now} (T-320).
static func track_words(args: Dictionary) -> Dictionary:
	return {"came": _laid(args, "own_"), "now": _laid(args, "")}


static func _laid(args: Dictionary, prefix: String) -> String:
	return TranslationServer.translate("{sleepers} {spacing} apart with {rail}").format({
		"sleepers": _sleepers(String(args.get(prefix + "sleeper", ""))),
		"spacing": "%s mm" % Fmt.number(float(args.get(prefix + "spacing_mm", 0.0)), -1),
		"rail": _rail(String(args.get(prefix + "rail", ""))),
	})


static func _sleepers(type: String) -> String:
	match type:
		"concrete_mono":
			return TranslationServer.translate("concrete sleepers")
		"concrete_twin":
			return TranslationServer.translate("twin-block sleepers")
		"timber":
			return TranslationServer.translate("timber sleepers")
		"steel_trough":
			return TranslationServer.translate("steel trough sleepers")
		"steel_y":
			return TranslationServer.translate("steel Y sleepers")
		"slab_block":
			return TranslationServer.translate("blocks in a slab")
	return TranslationServer.translate("no sleepers")


static func _rail(profile: String) -> String:
	match profile:
		"rail_heavy":
			return TranslationServer.translate("the heavy rail")
		"rail_medium":
			return TranslationServer.translate("the medium rail")
		"rail_light":
			return TranslationServer.translate("the light rail")
		"rail_grooved":
			return TranslationServer.translate("the grooved rail")
	return TranslationServer.translate("no rail")


## The name of a check, or the check's id when it is not one of these.
static func title(check: String) -> String:
	match check:
		"track_spacing.station_min":
			return TranslationServer.translate("Track spacing in a station")
		"radius.station.min":
			return TranslationServer.translate("Radius in a station")
		"radius.at_platform.min":
			return TranslationServer.translate("Radius along a platform")
		"gradient.station.max":
			return TranslationServer.translate("Grade in a station")
		"gradient.at_platform.max":
			return TranslationServer.translate("Grade along a platform")
		"platform.edge_height":
			return TranslationServer.translate("Platform edge height")
		"platform.edge_offset":
			return TranslationServer.translate("Platform edge distance")
		"ballast.depth":
			return TranslationServer.translate("Ballast under the sleeper")
		"ballast.crown":
			return TranslationServer.translate("Ballast crown width")
		"track.welded_radius":
			return TranslationServer.translate("Radius of welded rail")
		"free_space.obstacle":
			return TranslationServer.translate("Free space beside the track")
		"platform.safe_strip":
			return TranslationServer.translate("Safe strip along a platform's edge")
		TRACK_END:
			return TranslationServer.translate("Buffer stop at a track's end")
		"crossing.speed":
			return TranslationServer.translate("Line speed at a level crossing")
		"crossing.protection":
			return TranslationServer.translate("Protection of a level crossing")
		"crossing.angle":
			return TranslationServer.translate("Angle of a level crossing")
		"crossing.road_width":
			return TranslationServer.translate("Road width on a level crossing")
		"crossing.road_gradient":
			return TranslationServer.translate("Road grade at a level crossing")
		"crossing.equipment_distance":
			return TranslationServer.translate("Crossing equipment beside the track")
	return check


## The decimals a value of one of these checks is shown with, or -1 for a check that is not one of these: millimetres for a length,
## a hundredth for a grade or an angle, and a whole speed.
static func decimals(check: String, unit: String) -> int:
	if title(check) == check:
		return -1
	match unit:
		SPEED_UNIT:
			return 0
		ANGLE_UNIT, "‰":
			return 2
	return 1 if check.begins_with("radius.") or check == "track.welded_radius" else 3
