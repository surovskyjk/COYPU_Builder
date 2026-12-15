"""The drawing model of COYPU Builder (ADR 0023): sheets, viewports, text metrics, labels, hatches and the
composer.

The package is pure: it does no I/O and takes text and metrics as arguments. It imports `kernel`, `params`,
`model` and `design`, and numpy alone among third-party packages (ADR 0012).
"""
