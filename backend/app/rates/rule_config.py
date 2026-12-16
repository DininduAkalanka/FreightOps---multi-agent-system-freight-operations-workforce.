"""Strict per-kind validation of pricing rule settings, so bad values never reach pricing."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    field_validator,
)

from app.rates.importer import SUPPORTED_CURRENCIES


def _exact_number(value: Any) -> Any:
    # Floats and booleans are refused: money must arrive as exact text or whole numbers.
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise ValueError("must be a number written as text, for example '100.00'")
    return value


def _currency(value: str) -> str:
    if value not in SUPPORTED_CURRENCIES:
        raise ValueError("unsupported currency")
    return value


_Number = Annotated[
    Decimal,
    BeforeValidator(_exact_number),
    Field(allow_inf_nan=False, max_digits=16, decimal_places=6),
]


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Volumetric(_Config):
    divisor_cm3_per_kg: Annotated[_Number, Field(ge=1)]
    require_volume: StrictBool = True


class _SurchargeLine(_Config):
    charge_code: str = Field(min_length=1, max_length=64)
    # Optional, but never null: pricing would print the word "None".
    description: str = Field(default="-", min_length=1, max_length=200)
    calc_type: Literal["fixed", "per_kg", "percent_of_freight"] = "fixed"
    amount: Annotated[_Number, Field(ge=0)]
    currency: str = "USD"

    @field_validator("currency")
    @classmethod
    def _known_currency(cls, value: str) -> str:
        return _currency(value)


class _Surcharge(_Config):
    # A fraction: 0.18 means 18%.
    tax_rate: Annotated[_Number, Field(ge=0, le=1)] = Decimal("0")
    lines: list[_SurchargeLine] = Field(default_factory=list, max_length=50)


class _Fx(_Config):
    pairs: dict[str, Annotated[_Number, Field(gt=0)]] = Field(min_length=1, max_length=50)
    expires_on: str

    @field_validator("expires_on")
    @classmethod
    def _iso_date(cls, value: str) -> str:
        date.fromisoformat(value)  # The same parser pricing uses.
        return value

    @field_validator("pairs")
    @classmethod
    def _known_pairs(cls, value: dict[str, Decimal]) -> dict[str, Decimal]:
        for pair in value:
            source, arrow, target = pair.partition("->")
            if not arrow or source == target:
                raise ValueError("pairs must look like 'EUR->USD'")
            _currency(source)
            _currency(target)
        return value


_BY_KIND: dict[str, type[_Config]] = {
    "volumetric": _Volumetric,
    "surcharge": _Surcharge,
    "fx": _Fx,
}

USABLE_RULE_KINDS = frozenset(_BY_KIND)


def check_rule_config(rule_kind: str, config: dict[str, Any]) -> None:
    """Raise ValueError naming the first wrong setting; submitted values are not echoed."""
    model = _BY_KIND.get(rule_kind)
    if model is None:
        # Older databases may hold drafts of kind "tax", which no rate row can refer to.
        raise ValueError(
            "rule_kind: quotes do not use this kind of rule; "
            "for tax, set tax_rate in a surcharge rule."
        )
    try:
        model.model_validate(config)
    except ValidationError as exc:
        first = exc.errors(include_url=False, include_input=False)[0]
        where = ".".join(str(part) for part in first["loc"])[:120]
        raise ValueError(f"config_json.{where}: {first['msg']}") from None
