"""Business-rules request types.

These types describe rule inputs only. Public rule evaluations still return
domain-level EligibilityResult objects.
"""

from __future__ import annotations

from typing import Literal

ReturnIssue = Literal[
    "change_of_mind",
    "damaged_item",
    "wrong_item",
    "defective_item",
    "missing_item",
]

ExchangeType = Literal["size", "colour", "style"]

ShippingIssue = Literal["delayed_shipment", "lost_parcel", "missing_item"]
