"""Annotation: label placement (`labels`), first version; T-216 B completes it (ADR 0023 §6)."""

from coypu_drafting.annotate.labels import (
    Candidate,
    LabelRequest,
    Placement,
    apply_overrides,
    place_labels,
)

__all__ = ["Candidate", "LabelRequest", "Placement", "apply_overrides", "place_labels"]
