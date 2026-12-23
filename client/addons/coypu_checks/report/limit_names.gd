class_name LimitNames
extends RefCounted
## The names of a rule pack's entries as the check report shows them (T-305). An entry that a check is named after has the check's
## title; the others are here. The backend's `coypu_io_reports.check_labels` holds the same names for the exported report.


static func title(limit: String) -> String:
	match limit:
		"track_spacing.max_search_m":
			return TranslationServer.translate("Search distance for a neighbouring track")
		"cut_slope.max":
			return TranslationServer.translate("Maximum cut slope")
		"fill_slope.max":
			return TranslationServer.translate("Maximum fill slope")
		"formation.min_width":
			return TranslationServer.translate("Minimum formation width")
		"drainage_gradient.min":
			return TranslationServer.translate("Minimum drainage gradient")
		"drainage.flat_length.max":
			return TranslationServer.translate("Greatest length without a drainage fall")
		"junction_spacing.min":
			return TranslationServer.translate("Minimum junction spacing")
		"clearance.min":
			return TranslationServer.translate("Minimum clearance")
		"clash.tolerance":
			return TranslationServer.translate("Clash tolerance")
		"radius.at_short_platform.min":
			return TranslationServer.translate("Minimum radius along a short platform")
		"platform.short_length.max":
			return TranslationServer.translate("Greatest length of a short platform")
		"platform.edge_height.min":
			return TranslationServer.translate("Minimum platform edge height")
		"platform.edge_height.max":
			return TranslationServer.translate("Maximum platform edge height")
		"platform.edge_offset.min":
			return TranslationServer.translate("Minimum platform edge distance")
		"platform.edge_offset.min_curve":
			return TranslationServer.translate("Minimum platform edge distance on a curve")
		"platform.safe_strip.min":
			return TranslationServer.translate("Minimum safe strip along a platform's edge")
		"ballast.concrete.min_depth":
			return TranslationServer.translate("Minimum ballast under a concrete sleeper")
		"ballast.timber.min_depth":
			return TranslationServer.translate("Minimum ballast under a timber sleeper")
		"ballast.min_crown":
			return TranslationServer.translate("Minimum ballast crown width")
		"free_space.half_width":
			return TranslationServer.translate("Half width of the free space")
		"free_space.station_half_width":
			return TranslationServer.translate("Half width of the free space in a station")
		"free_space.height":
			return TranslationServer.translate("Height of the free space")
		"free_space.low_height":
			return TranslationServer.translate("Height of the low free space")
		"track_end.buffer_stop_reach":
			return TranslationServer.translate("Search distance for a buffer stop")
		"crossing.max_speed":
			return TranslationServer.translate("Maximum line speed at a level crossing")
		"crossing.cross_only.max_speed":
			return TranslationServer.translate("Maximum line speed at a crossing with a warning cross only")
		"crossing.angle.min":
			return TranslationServer.translate("Minimum angle of a level crossing")
		"crossing.road_width.min":
			return TranslationServer.translate("Minimum road width on a level crossing")
		"crossing.road_gradient.max":
			return TranslationServer.translate("Maximum road grade at a level crossing")
		"crossing.road_gradient.reach_m":
			return TranslationServer.translate("Length of road whose grade is checked")
		"crossing.equipment_distance.min":
			return TranslationServer.translate("Minimum distance of the crossing equipment")
		"cables.cover.min":
			return TranslationServer.translate("Minimum cable cover")
		"cables.under_track_cover.min":
			return TranslationServer.translate("Minimum cable cover under a track")
		"cables.separation.min":
			return TranslationServer.translate("Minimum cable separation")
		"cables.track_distance.min":
			return TranslationServer.translate("Minimum distance of a cable from a track")
		"cables.foundation_distance.min":
			return TranslationServer.translate("Minimum distance of a cable from a foundation")
	return ChecksSession.check_title(limit)
