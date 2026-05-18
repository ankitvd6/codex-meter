from __future__ import annotations

import html
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen


PRICING_URL = "https://developers.openai.com/api/docs/pricing?latest-pricing=standard"
DEFAULT_PRICING_CACHE = Path.home() / ".codex-meter" / "pricing.json"
DEFAULT_SCENARIO_MODELS = ("gpt-5.5", "gpt-5.3-codex", "gpt-5.4-mini")

BUILTIN_RATES = {
    "gpt-5.5": {"input": 5.0, "cached_input": 0.5, "output": 30.0},
    "gpt-5.3-codex": {"input": 1.75, "cached_input": 0.175, "output": 14.0},
    "gpt-5.4-mini": {"input": 0.75, "cached_input": 0.075, "output": 4.5},
}


@dataclass(frozen=True)
class ModelPrice:
    model: str
    input: float
    cached_input: float
    output: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PricingCache:
    fetched_for_day: str
    fetched_at: str
    source_url: str
    rates: dict[str, ModelPrice]
    warning: str | None = None


def with_pricing(
    summary: dict[str, Any],
    cache_path: Path = DEFAULT_PRICING_CACHE,
    today: str | None = None,
) -> dict[str, Any]:
    cache_day = today or date.today().isoformat()
    cache = load_pricing_cache(cache_path, cache_day)
    if cache is None:
        cache = refresh_pricing_cache(cache_path, cache_day)
    summary["pricing"] = build_pricing_summary(summary, cache.rates, cache.fetched_at, cache.source_url, cache.warning)
    for range_summary in (summary.get("ranges") or {}).values():
        range_summary["pricing"] = build_pricing_summary(range_summary, cache.rates, cache.fetched_at, cache.source_url, cache.warning)
    return summary


def load_pricing_cache(cache_path: Path, selected_day: str) -> PricingCache | None:
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if data.get("fetched_for_day") != selected_day:
        return None

    rates = _rates_from_json(data.get("models") or {})
    if not rates:
        return None

    return PricingCache(
        fetched_for_day=str(data.get("fetched_for_day") or selected_day),
        fetched_at=str(data.get("fetched_at") or ""),
        source_url=str(data.get("source_url") or PRICING_URL),
        rates=rates,
        warning=data.get("warning"),
    )


def refresh_pricing_cache(cache_path: Path, selected_day: str) -> PricingCache:
    fetched_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    warning = None
    try:
        rates = fetch_pricing_rates()
    except (OSError, URLError, TimeoutError, ValueError) as error:
        rates = _rates_from_json(BUILTIN_RATES)
        warning = f"Using built-in pricing fallback because latest pricing could not be fetched: {error}"

    data = {
        "fetched_for_day": selected_day,
        "fetched_at": fetched_at,
        "source_url": PRICING_URL,
        "warning": warning,
        "models": {model: price.to_dict() for model, price in rates.items()},
    }
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
    return PricingCache(selected_day, fetched_at, PRICING_URL, rates, warning)


def fetch_pricing_rates() -> dict[str, ModelPrice]:
    request = Request(PRICING_URL, headers={"User-Agent": "codex-meter/1.0"})
    with urlopen(request, timeout=20) as response:
        page = response.read().decode("utf-8", "replace")
    rates = parse_pricing_page(page)
    if not all(model in rates for model in DEFAULT_SCENARIO_MODELS):
        missing = ", ".join(model for model in DEFAULT_SCENARIO_MODELS if model not in rates)
        raise ValueError(f"pricing page missing expected models: {missing}")
    return rates


def parse_pricing_page(page: str) -> dict[str, ModelPrice]:
    decoded = html.unescape(page)
    row_pattern = re.compile(
        r'\[1,\[\[0,"(?P<label>[^"]+)"\],\[0,(?P<input>[0-9.]+)\],\[0,(?P<cached>[0-9.]+|""|"-")\],\[0,(?P<output>[0-9.]+)\]\]\]'
    )
    rates: dict[str, ModelPrice] = {}
    for match in row_pattern.finditer(decoded):
        label = match.group("label")
        model = label.split(" (", 1)[0]
        cached = match.group("cached")
        if cached in ('""', '"-"', "-"):
            continue
        if model not in rates:
            rates[model] = ModelPrice(
                model=model,
                input=float(match.group("input")),
                cached_input=float(cached),
                output=float(match.group("output")),
            )
    return rates


def build_pricing_summary(
    summary: dict[str, Any],
    rates: dict[str, ModelPrice],
    fetched_at: str,
    source_url: str = PRICING_URL,
    warning: str | None = None,
) -> dict[str, Any]:
    totals = summary["totals"]
    sessions = summary.get("sessions") or []
    known_models = sorted({session.get("model") for session in sessions if session.get("model") in rates})
    all_sessions_have_known_models = bool(sessions) and len(known_models) > 0 and all(session.get("model") in rates for session in sessions)
    models = known_models if all_sessions_have_known_models else [model for model in DEFAULT_SCENARIO_MODELS if model in rates]

    token_basis = {
        "non_cached_input_tokens": int(totals.get("non_cached_input_tokens") or 0),
        "cached_input_tokens": int(totals.get("cached_input_tokens") or 0),
        "output_tokens": int(totals.get("output_tokens") or 0),
    }
    estimates = [
        _estimate(model, rates[model], token_basis)
        for model in models
    ]
    return {
        "mode": "actual_model" if all_sessions_have_known_models else "scenario",
        "fetched_at": fetched_at,
        "source_url": source_url,
        "warning": warning,
        "token_basis": token_basis,
        "estimates": estimates,
    }


def calculate_cost(non_cached_input_tokens: int, cached_input_tokens: int, output_tokens: int, price: ModelPrice) -> float:
    return (
        non_cached_input_tokens / 1_000_000 * price.input
        + cached_input_tokens / 1_000_000 * price.cached_input
        + output_tokens / 1_000_000 * price.output
    )


def _estimate(model: str, price: ModelPrice, token_basis: dict[str, int]) -> dict[str, Any]:
    cost = calculate_cost(
        token_basis["non_cached_input_tokens"],
        token_basis["cached_input_tokens"],
        token_basis["output_tokens"],
        price,
    )
    return {
        "model": model,
        "usd": round(cost, 6),
        "input_per_million": price.input,
        "cached_input_per_million": price.cached_input,
        "output_per_million": price.output,
    }


def _rates_from_json(data: dict[str, Any]) -> dict[str, ModelPrice]:
    rates: dict[str, ModelPrice] = {}
    for model, row in data.items():
        try:
            rates[model] = ModelPrice(
                model=model,
                input=float(row["input"]),
                cached_input=float(row["cached_input"]),
                output=float(row["output"]),
            )
        except (KeyError, TypeError, ValueError):
            continue
    return rates
