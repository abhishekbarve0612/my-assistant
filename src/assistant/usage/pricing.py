"""Integer micro-USD prices, conservative quotes, and charges from reported usage.

Token rates come from Chatty's dated list-price table (`chatty.pricing`). Every amount
here is an integer number of micro-USD (1 USD = 1,000,000), rounded up, so no binary
floating-point value ever reaches the ledger. A model with no known rate is unpriced: a
paid call to it is unavailable rather than free.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from assistant.core.contracts import DomainError
from chatty.pricing import BATCH_DISCOUNT, PRICE_SOURCE, PRICES_AS_OF, UsagePart, rate_for

MICRO = 1_000_000
# Anthropic's server-side web search: $10 per 1,000 searches. Web fetch has no extra fee.
WEB_SEARCH_MICROUSD = 10_000
WEB_SEARCH_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"


def _micro_per_token(usd_per_million: float) -> Decimal:
    # str() first: the table's literals are exact decimals, the float is not.
    return Decimal(str(usd_per_million))  # micro-USD per token == USD per million tokens


def _ceil(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_CEILING))


def parse_usd(text: str) -> int:
    """Decimal USD text to micro-USD. Rejects negatives and sub-micro precision."""
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"not a USD amount: {text}") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"not a USD amount: {text}")
    micro = value * MICRO
    if micro != micro.to_integral_value():
        raise ValueError("USD amounts have at most six decimal places")
    return int(micro)


def format_usd(microusd: int | None) -> str | None:
    if microusd is None:
        return None
    value = Decimal(microusd) / MICRO
    cents = value.quantize(Decimal("0.01"))
    # Whole cents read as "0.50"; smaller amounts keep their digits ("0.000123").
    return str(cents) if cents == value else format(value.normalize(), "f")


@dataclass(frozen=True)
class Priced:
    upper_bound_microusd: int
    model: str
    price_as_of: str = PRICES_AS_OF
    price_source: str = PRICE_SOURCE

    def bound(self) -> int:
        return self.upper_bound_microusd


@dataclass(frozen=True)
class Unpriced:
    model: str
    reason: str

    def bound(self) -> int:
        raise DomainError(
            "unpriced",
            f"There is no known price for {self.model}, so paid calls to it are unavailable.",
            details={"model": self.model, "reason": self.reason},
        )


Quote = Priced | Unpriced


def quote(
    model: str,
    input_tokens: int,
    max_output_tokens: int,
    *,
    web_searches: int = 0,
    batch: bool = False,
) -> Quote:
    """The most this call can cost: every prompt token at the dearest input rate (a cache
    write), every allowed output token, and every allowed search."""
    if min(input_tokens, max_output_tokens, web_searches) < 0:
        raise ValueError("token and search counts must be nonnegative")
    rate = rate_for(model, input_tokens)
    if rate is None:
        return Unpriced(model=model, reason="no rate in the price table")
    per_input = max(_micro_per_token(rate.input), _micro_per_token(rate.cache_write))
    tokens = per_input * input_tokens + _micro_per_token(rate.output) * max_output_tokens
    if batch:
        tokens *= Decimal(str(BATCH_DISCOUNT))
    return Priced(_ceil(tokens) + web_searches * WEB_SEARCH_MICROUSD, model=model)


def charge_for(parts: tuple[UsagePart, ...], *, web_searches: int = 0) -> int | None:
    """What reported usage costs, or None when any part's usage or price is unknown."""
    total = Decimal(0)
    for part in parts:
        if part.free:
            continue
        if not part.reported or part.output_tokens is None:
            return None
        prompt = part.input_tokens + part.cache_write_tokens + part.cache_read_tokens
        rate = rate_for(part.model, prompt)
        if rate is None:
            return None
        cost = (
            _micro_per_token(rate.input) * part.input_tokens
            + _micro_per_token(rate.cache_write) * part.cache_write_tokens
            + _micro_per_token(rate.cache_read) * part.cache_read_tokens
            + _micro_per_token(rate.output) * part.output_tokens
        )
        if part.batch:
            cost *= Decimal(str(BATCH_DISCOUNT))
        total += cost
    return _ceil(total) + web_searches * WEB_SEARCH_MICROUSD
