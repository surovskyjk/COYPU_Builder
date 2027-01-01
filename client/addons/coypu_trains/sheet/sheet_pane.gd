class_name SheetPane
extends Control
## One part of a [SheetGrid]: the scrolling cells, the fixed rows, the fixed columns or the corner where both are fixed (T-311). The cells are
## drawn on tiles of [constant TILE] cells that move with the scrolling, so a frame of scrolling draws only the tiles that come into sight, and
## a step of the cursor draws none.

const TILE := Vector2i(8, 16)

var _grid: SheetGrid
var _scrolls := Vector2i.ZERO  # 1 along each axis the pane scrolls on
var _first := Vector2i.ZERO  # the cells of the pane: from here
var _end := Vector2i.ZERO  # to before here
var _tiles := {}  # tile index -> _Tile
var _free: Array[_Tile] = []
var _over := _Over.new()


func _init(grid: SheetGrid, scrolls: Vector2i) -> void:
	_grid = grid
	_scrolls = scrolls
	clip_contents = true
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_over.pane = self
	_over.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_over.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(_over)


## Shows the cells from `first` to before `end` in the rectangle `box` of the grid.
func place(box: Rect2, first: Vector2i, end: Vector2i) -> void:
	visible = box.size.x > 0.0 and box.size.y > 0.0 and end.x > first.x and end.y > first.y
	position = box.position
	size = box.size
	if first != _first or end != _end:
		_first = first
		_end = end
		redraw_cells()
	follow()


## The top left corner of a cell in the pane.
func place_of(cell: Vector2i) -> Vector2:
	return Vector2(_grid.left_of(cell.x) - _grid.left_of(_first.x), (cell.y - _first.y) * SheetGrid.ROW_PX) - _grid.scroll() * Vector2(_scrolls)


## Puts the tiles in sight where the scrolling has them.
func follow() -> void:
	_over.queue_redraw()
	if not visible:
		return
	var from := _grid.scroll() * Vector2(_scrolls)
	var columns := Vector2i(_grid.column_under(_grid.left_of(_first.x) + from.x), _grid.column_under(_grid.left_of(_first.x) + from.x + size.x))
	var rows := Vector2i(floori(from.y / SheetGrid.ROW_PX), floori((from.y + size.y) / SheetGrid.ROW_PX))
	var seen := {}
	for ty in range(rows.x / TILE.y, mini(rows.y, _end.y - _first.y - 1) / TILE.y + 1):
		for tx in range((columns.x - _first.x) / TILE.x, (mini(columns.y, _end.x - 1) - _first.x) / TILE.x + 1):
			seen[Vector2i(tx, ty)] = true
	for index: Vector2i in _tiles.keys():
		if not seen.has(index):
			_tiles[index].visible = false
			_free.append(_tiles[index])
			_tiles.erase(index)
	for index: Vector2i in seen:
		var tile: _Tile = _tiles.get(index)
		if tile == null:
			tile = _free.pop_back() if not _free.is_empty() else _new_tile()
			tile.cells = Rect2i(_first + index * TILE, (_end - _first - index * TILE).min(TILE))
			tile.visible = true
			tile.queue_redraw()
			_tiles[index] = tile
		tile.position = place_of(tile.cells.position)


func _new_tile() -> _Tile:
	var tile := _Tile.new()
	tile.grid = _grid
	tile.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(tile)
	move_child(_over, -1)  # over the cells
	return tile


## The cells say something else: the tiles in sight are drawn again.
func redraw_cells() -> void:
	for index: Vector2i in _tiles:
		_tiles[index].visible = false
		_free.append(_tiles[index])
	_tiles.clear()
	follow()


func redraw_range() -> void:
	_over.queue_redraw()


func cells_in_sight() -> int:
	var out := 0
	for index: Vector2i in _tiles:
		out += (_tiles[index].cells as Rect2i).get_area()
	return out


## The range and the cursor over the cells.
class _Over:
	extends Control

	var pane: SheetPane

	func _draw() -> void:
		var grid := pane._grid
		if grid.model() == null or grid.columns() == 0:
			return
		var chosen := grid.selection()
		var from := pane.place_of(chosen.position)
		var to := pane.place_of(chosen.end)
		if chosen.size != Vector2i.ONE:
			draw_rect(Rect2(from, to - from), CoypuLook.of(grid, &"accent", 0.14))
			draw_rect(Rect2(from, to - from), CoypuLook.of(grid, &"accent", 0.6), false, 1.0)
		var cell := pane.place_of(grid.cursor())
		var box := Rect2(cell, pane.place_of(grid.cursor() + Vector2i.ONE) - cell).grow(-0.5)
		draw_rect(box, CoypuLook.of(grid, &"accent") if grid.has_focus() or grid.is_editing() else CoypuLook.of(grid, &"accent", 0.45), false, 2.0)
		if grid.drop_row() >= 0:
			var row := pane.place_of(Vector2i(pane._first.x, grid.drop_row()))
			draw_rect(Rect2(row, Vector2(grid.left_of(grid.columns()), SheetGrid.ROW_PX)), CoypuLook.of(grid, &"accent", 0.25))


## A block of cells.
class _Tile:
	extends Control

	var grid: SheetGrid
	var cells := Rect2i()

	func _draw() -> void:
		grid.count_cells(cells.get_area())
		var model := grid.model()
		if model == null or cells.end.x > grid.columns() or cells.end.y > grid.rows():
			return
		var ink := grid.ink()
		var paper := grid.paper()
		var fixed := cells.position.x < model.frozen_columns() or cells.position.y < model.frozen_rows()
		if fixed:
			paper = Color(paper.lerp(ink, 0.05), 1.0)
		var item := get_canvas_item()
		var left := grid.left_of(cells.position.x)
		var whole := Vector2(grid.left_of(cells.end.x) - left, cells.size.y * SheetGrid.ROW_PX)
		draw_rect(Rect2(Vector2.ZERO, whole), paper)
		var rules := PackedVector2Array()
		for x in range(cells.position.x, cells.end.x):
			var from := grid.left_of(x) - left
			var wide := grid.left_of(x + 1) - grid.left_of(x)
			rules.append(Vector2(from + wide, 0.0))
			rules.append(Vector2(from + wide, whole.y))
			for y in range(cells.position.y, cells.end.y):
				var cell := Vector2i(x, y)
				var box := Rect2(from, (y - cells.position.y) * SheetGrid.ROW_PX, wide, SheetGrid.ROW_PX)
				var look := model.look(cell)
				var wrong := not grid.reason_of(cell).is_empty()
				if look & SheetModel.LOOK_SHADED:
					draw_rect(box, Color(ink, 0.07))
				if wrong:
					draw_rect(box, CoypuLook.of(grid, &"error_soft"))
				var text := grid.text_of(cell)
				if not text.is_empty():
					# A refused text has the sign of an error before it, and stays as readable as the others.
					var sign_px := SheetGrid.SIGN_PX + 2.0 if wrong else 0.0
					if wrong:
						draw_texture_rect(CoypuLook.sign_of(&"error"), Rect2(box.position + Vector2(3.0, 0.5 * (SheetGrid.ROW_PX - SheetGrid.SIGN_PX)),
							Vector2.ONE * SheetGrid.SIGN_PX), false, CoypuLook.of(grid, &"error"))
					var line := grid.line_of(text, wide - 2.0 * SheetGrid.PAD_PX - sign_px, look)
					var colour := Color(ink, 0.65) if look & SheetModel.LOOK_MUTED and not wrong else ink
					line.draw(item, box.position + Vector2(SheetGrid.PAD_PX + sign_px, 0.5 * (SheetGrid.ROW_PX - line.get_size().y)), colour)
				var mark := model.mark(cell)
				if mark != SheetModel.MARK_NONE:
					var corner := Vector2(box.end.x, box.position.y)
					draw_colored_polygon(PackedVector2Array([corner - Vector2(SheetGrid.MARK_PX, 0.0), corner, corner + Vector2(0.0, SheetGrid.MARK_PX)]),
						[CoypuLook.of(grid, &"accent"), CoypuLook.of(grid, &"warning"), CoypuLook.of(grid, &"error")][mark - 1])
		for y in range(1, cells.size.y + 1):
			rules.append(Vector2(0.0, y * SheetGrid.ROW_PX))
			rules.append(Vector2(whole.x, y * SheetGrid.ROW_PX))
		draw_multiline(rules, Color(paper.lerp(ink, 0.14), 1.0), 1.0)
