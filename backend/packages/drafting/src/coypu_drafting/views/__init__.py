"""The views of the drawing model (ADR 0023 §4). Importing this package registers the plan view (T-216 A),
the profile view (T-217), the cross-section view (T-218 A), the detail view with its callouts and the
schematic (T-218 B), the table and the key plan (T-284), and the wiring scheme (T-282)."""

from coypu_drafting.views import callouts as _callouts  # noqa: F401  (registers the callouts, T-218 B)
from coypu_drafting.views import cross_section as _cross_section  # noqa: F401  (registers its view)
from coypu_drafting.views import detail as _detail  # noqa: F401  (registers the detail view, T-218 B)
from coypu_drafting.views import key_plan as _key_plan  # noqa: F401  (registers the key plan, T-284)
from coypu_drafting.views import plan as _plan  # noqa: F401  (registers the plan view and its frame resolver)
from coypu_drafting.views import profile as _profile  # noqa: F401  (registers the profile view, T-217)
from coypu_drafting.views import schematic as _schematic  # noqa: F401  (registers the schematic, T-218 B)
from coypu_drafting.views import table as _table  # noqa: F401  (registers the table view, T-284)
from coypu_drafting.views import wiring as _wiring  # noqa: F401  (registers the wiring scheme, T-282)
