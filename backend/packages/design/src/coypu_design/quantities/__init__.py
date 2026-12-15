"""Quantities (ADR 0027 §1, T-211): the records of a variant, their grouping with exact sums, and the
measures.

Pure: the engine reads the model only through `view.QuantityView`, and no module here does I/O or imports the
protocol, the server or an `io-*` package.
"""
