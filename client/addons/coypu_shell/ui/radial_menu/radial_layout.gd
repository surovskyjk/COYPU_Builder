class_name RadialLayout
extends RefCounted
## Where the radial menu's parts are (T-274): pure geometry in the menu's own pixels, so a test needs no scene. The ring has up to
## [constant MAX_ITEMS] round buttons, the first straight up and the rest clockwise. Every size is multiplied by the ring's scale, which
## is 1 unless the view is too small for the whole ring ([method fit_scale]).

const MAX_ITEMS := 8
## The distance from the centre to a button's centre, a button's radius, the hub's radius, and the radius of the plate under it all.
const RING_R := 90.0
const BUTTON_R := 23.0
const HUB_R := 54.0
const PLATE_R := 122.0
## The ring keeps this far from the view's edges, and a press this far outside the plate still counts as the button in its direction.
const MARGIN := 10.0
const GRACE := 10.0
## A view smaller than the ring shrinks it, at most to this.
const MIN_SCALE := 0.6
## The space between a button and its name's pill.
const PILL_GAP := 8.0

const HUB := -1
const OUTSIDE := -2


## The direction of button `index` of `count`, in radians: the first is straight up, the rest follow clockwise.
static func angle_of(index: int, count: int) -> float:
	return -PI * 0.5 + TAU * float(index) / float(maxi(count, 1))


## The centre of button `index` of `count`, for a ring at `centre`.
static func button_centre(index: int, count: int, centre: Vector2, ring_scale := 1.0) -> Vector2:
	return centre + Vector2.from_angle(angle_of(index, count)) * RING_R * ring_scale


## How much the ring shrinks to fit into a view of `size`: 1 when it fits.
static func fit_scale(size: Vector2) -> float:
	return clampf(minf(size.x, size.y) / (2.0 * (PLATE_R + MARGIN)), MIN_SCALE, 1.0)


## The ring's centre for a pointer at `at`: there, or as near to it as keeps the whole ring inside `bounds`. A view smaller than the ring
## gets it in its middle.
static func ring_centre(at: Vector2, bounds: Rect2, ring_scale := 1.0) -> Vector2:
	var reach := (PLATE_R + MARGIN) * ring_scale
	var out := at
	for axis in 2:
		var low := bounds.position[axis] + reach
		var high := bounds.end[axis] - reach
		out[axis] = clampf(at[axis], low, high) if low <= high else bounds.get_center()[axis]
	return out


## What is under `at`: a button's index, [constant HUB], or [constant OUTSIDE]. A button takes its whole sector, from the hub to a little
## beyond the plate, so the pointer need not be on the disc. With `any_distance` (a held right button) the sector has no outer end.
static func item_at(at: Vector2, centre: Vector2, count: int, ring_scale := 1.0, any_distance := false) -> int:
	var out := at - centre
	var distance := out.length()
	if distance <= HUB_R * ring_scale:
		return HUB
	if count <= 0 or (not any_distance and distance > (PLATE_R + GRACE) * ring_scale):
		return OUTSIDE
	var turn := fposmod(out.angle() - angle_of(0, count) + PI / float(count), TAU)
	return int(turn / (TAU / float(count))) % count


## The next button from `index` by `step` (1 clockwise, -1 back); from no button, the first or the last.
static func walk(index: int, step: int, count: int) -> int:
	if count <= 0:
		return HUB
	if index < 0:
		return 0 if step > 0 else count - 1
	return posmod(index + step, count)


## The pill of a button's name, `size` large, beside button `index` on its outer side and kept inside `bounds`. A pill the edge would push
## over its own button goes above or below it: away from the ring's middle, or towards it where there is no room.
static func pill_rect(index: int, count: int, size: Vector2, centre: Vector2, bounds: Rect2, ring_scale := 1.0) -> Rect2:
	var outward := Vector2.from_angle(angle_of(index, count))
	var button := button_centre(index, count, centre, ring_scale)
	var edge := centre + outward * (PLATE_R * ring_scale + PILL_GAP)
	var at := edge - size * 0.5
	at.x += outward.x * size.x * 0.5
	at.y += outward.y * size.y * 0.5
	var inside := bounds.grow(-4.0)
	var clamped := _clamped(Rect2(at, size), inside)
	var disc := Rect2(button - Vector2.ONE * BUTTON_R * ring_scale, Vector2.ONE * 2.0 * BUTTON_R * ring_scale)
	if clamped.intersects(disc):
		var above := disc.position.y - size.y - 6.0
		var below := disc.end.y + 6.0
		var room_above := above >= inside.position.y
		var room_below := below + size.y <= inside.end.y
		var go_above := room_above if button.y <= centre.y else not room_below
		clamped.position.y = above if go_above else below
		clamped = _clamped(clamped, inside)
	return clamped


static func _clamped(rect: Rect2, bounds: Rect2) -> Rect2:
	var out := rect
	out.position.x = clampf(rect.position.x, bounds.position.x, maxf(bounds.position.x, bounds.end.x - rect.size.x))
	out.position.y = clampf(rect.position.y, bounds.position.y, maxf(bounds.position.y, bounds.end.y - rect.size.y))
	return out
