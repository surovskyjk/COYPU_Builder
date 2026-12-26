"""The keyed sentences of the model package (ADR 0019, T-226). Each key is a stable dotted name, its template
holds the English, and its `{name}` fields are the named arguments. A key is never reused for another meaning.
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "import.insertion_point": (
        "the insertion point must be three finite numbers, east, north and height, each within {limit} m"
    ),
    "import.placement": (
        "the drawing's move must be four finite numbers with a scale from 1/{limit:g} to {limit:g}"
    ),
    "import.up_axis": "the up axis must be Y or Z, not '{axis}'",
    "import.insertion_rotation": "the insertion rotation must be a finite angle from -360 to 360 degrees",
    "context.product_key": "a context product's key must be a GlobalId of 1 to {limit} characters",
    "context.product_text": "a context product's {field} must be text of at most {limit} characters",
    "context.product_containers": "a context product names at most {limit} containers",
    "context.product_vertices": (
        "a context product's vertices must be a non-empty (n, 3) array of finite numbers"
    ),
    "context.product_triangles": (
        "a context product's triangles must be an (m, 3) array of indices of its {count} vertices"
    ),
    "context.product_anchor": "a context product's anchor must be a finite (E, N) pair",
    # T-246: a product too large for one frame of context.mesh is imported and left out of its tile.
    "context.product_frame_too_large": (
        "{count} products of the model have more than {limit} triangles each, more than one context mesh "
        "frame holds: they are imported but not drawn"
    ),
    # T-246: a stored reading of model products that fails a check is read again (payload_codec)
    "reading.products_type": "the product holds another type than its record states",
    "reading.products_lists": "the product's lists do not have one entry per payload",
    "reading.products_columns": "the product's columns do not have one entry per payload",
    "reading.products_family": "a payload of the product is not drawn with the family its class takes",
    "context.models_not_draped": (
        "a model's products are not draped outlines: they are read as meshes, and only buildings, "
        "vegetation and water are read as tiles"
    ),
}
