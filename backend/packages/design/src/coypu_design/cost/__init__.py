"""Price lists and the estimate (ADR 0027 §5, T-212): the `coypu/pricelist/1` schema, its loader, and the
estimate of a variant's quantity records. Pure: the example list is package data, which the server reads
through `importlib.resources`.
"""

CATALOGUE: str = "catalogue"
"""The folder of the example price lists, beside this module."""
