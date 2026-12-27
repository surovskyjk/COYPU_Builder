// The points of a scan in the cross-section (T-314): VERTEX is the offset and the height above the section's datum.
shader_type canvas_item;

#include "point_cloud_colour.gdshaderinc"

uniform float size_px = 2.5;

varying flat vec3 colour;
varying flat float kept;

void vertex() {
	colour = point_colour(CUSTOM0, CUSTOM1, VERTEX.y);
	kept = class_hidden(class_of(CUSTOM0)) ? 0.0 : 1.0;
	POINT_SIZE = size_px;
}

void fragment() {
	if (kept <= 0.0) {
		discard;
	}
	COLOR = vec4(colour, 1.0);
}
