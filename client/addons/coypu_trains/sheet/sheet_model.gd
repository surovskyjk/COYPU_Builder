class_name SheetModel
extends RefCounted
## What a [SheetGrid] shows and changes: a table of texts. A cell is a `Vector2i(column, row)`. A model of its own meaning extends this
## class; the grid knows nothing else of it (T-311).
##
## The grid asks [method problem] about every text before it stores it, and hands [method apply] all the good ones of one action together,
## so an action is one change: a cell typed, a range pasted, filled, cut or cleared.

## The texts changed. `moved` when a cell is no longer the same one: rows or columns moved or went. One that only came at the end moves none.
signal changed(moved: bool)
## Something to tell the user about what was typed, already translated.
signal said(text: String)

const LOOK_PLAIN := 0
const LOOK_MUTED := 1
const LOOK_BOLD := 2
const LOOK_RIGHT := 4
const LOOK_SHADED := 8
const LOOK_CENTRE := 16

const MARK_NONE := 0
const MARK_NOTE := 1
const MARK_WARNING := 2
const MARK_ERROR := 3


func rows() -> int:
	return 0


func columns() -> int:
	return 0


## How far a paste may go: a table that grows takes more than it shows.
func max_rows() -> int:
	return rows()


func max_columns() -> int:
	return columns()


func frozen_rows() -> int:
	return 0


func frozen_columns() -> int:
	return 0


func column_width(_column: int) -> float:
	return 80.0


func column_title(_column: int) -> String:
	return ""


## The text of a row's head, at the left of its cells.
func row_title(_row: int) -> String:
	return ""


func row_title_width() -> float:
	return 26.0


func text(_cell: Vector2i) -> String:
	return ""


## The text the editor opens with, and the one that is copied, where it says more than the one shown.
func edit_text(cell: Vector2i) -> String:
	return text(cell)


func look(_cell: Vector2i) -> int:
	return LOOK_PLAIN


## The mark in a cell's corner, one of the `MARK_` values.
func mark(_cell: Vector2i) -> int:
	return MARK_NONE


func tip(cell: Vector2i) -> String:
	return text(cell)


func is_editable(_cell: Vector2i) -> bool:
	return false


## Why `typed` is no value of the cell, or "" when it is one.
func problem(_cell: Vector2i, _typed: String) -> String:
	return ""


## Whether `typed` changes a value instead of being one, as "+5" does. Such a text goes to every cell chosen.
func is_relative(_typed: String) -> bool:
	return false


## The text the relative `typed` makes of the cell's own, or "" where there is nothing to change.
func shifted(_cell: Vector2i, _typed: String) -> String:
	return ""


## Stores `edits`, `[cell, text]` each, as one change.
func apply(_edits: Array) -> void:
	pass


## How the model takes a pasted block of texts from the cell `at` on: `{}` to paste cell by cell, `{"edits": [[cell, text]], "said": String}` for
## places of its own, or `{"refused": String}`.
func pasted(_read: Array[PackedStringArray], _at: Vector2i) -> Dictionary:
	return {}


## What to ask before the cells of a paste are stored, or "" to store them at once.
func paste_question(_edits: Array) -> String:
	return ""


## What names a row and a column for as long as the table lives, so that the cursor stays with its cell when they move; and where it is now,
## -1 when it is gone.
func key_of(cell: Vector2i) -> Array:
	return [cell.x, cell.y]


func find(key: Array) -> Vector2i:
	return Vector2i(key[0], key[1])


## Whole columns or rows were chosen and Delete pressed. Returns whether the model took them out; the grid clears their cells when not.
func remove_columns(_from: int, _to: int) -> bool:
	return false


func remove_rows(_from: int, _to: int) -> bool:
	return false


## Whether the row can be dragged by its head, and where the rows `from` to `to` may go.
func can_drag(_row: int) -> bool:
	return false


func can_drop(_from: int, _to: int, _at: int) -> bool:
	return false


func drop(_from: int, _to: int, _at: int) -> void:
	pass
