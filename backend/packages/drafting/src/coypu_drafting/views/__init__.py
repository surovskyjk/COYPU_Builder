"""The views of the drawing model (ADR 0023 §4). Importing this package registers the plan view (T-216 A)
and the cross-section view (T-218 A)."""

from coypu_drafting.views import cross_section as _cross_section  # noqa: F401  (registers its view)
from coypu_drafting.views import plan as _plan  # noqa: F401  (registers the plan view and its frame resolver)
