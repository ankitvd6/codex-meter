import tempfile
import unittest
from pathlib import Path

from codex_meter.pricing import (
    DEFAULT_SCENARIO_MODELS,
    ModelPrice,
    build_pricing_summary,
    calculate_cost,
    load_pricing_cache,
    with_pricing,
)


class PricingTests(unittest.TestCase):
    def test_calculate_cost_uses_non_cached_cached_and_output_rates(self) -> None:
        price = ModelPrice(model="gpt-test", input=5.0, cached_input=0.5, output=30.0)

        cost = calculate_cost(
            non_cached_input_tokens=45_000,
            cached_input_tokens=500_000,
            output_tokens=3_000,
            price=price,
        )

        self.assertAlmostEqual(cost, 0.565)

    def test_build_pricing_summary_uses_scenario_models_when_session_model_missing(self) -> None:
        rates = {
            "gpt-5.5": ModelPrice(model="gpt-5.5", input=5.0, cached_input=0.5, output=30.0),
            "gpt-5.3-codex": ModelPrice(model="gpt-5.3-codex", input=1.75, cached_input=0.175, output=14.0),
            "gpt-5.4-mini": ModelPrice(model="gpt-5.4-mini", input=0.75, cached_input=0.075, output=4.5),
        }
        summary = {
            "totals": {
                "input_tokens": 543_133,
                "cached_input_tokens": 497_792,
                "output_tokens": 3_025,
                "non_cached_input_tokens": 45_341,
            },
            "sessions": [{"model": None}],
        }

        pricing = build_pricing_summary(summary, rates, fetched_at="2026-05-06T00:00:00Z")

        self.assertEqual(pricing["mode"], "scenario")
        self.assertEqual([estimate["model"] for estimate in pricing["estimates"]], list(DEFAULT_SCENARIO_MODELS))
        self.assertEqual(pricing["token_basis"]["non_cached_input_tokens"], 45_341)

    def test_load_pricing_cache_uses_cached_rates_for_same_day(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "pricing.json"
            cache_path.write_text(
                """
                {
                  "fetched_for_day": "2026-05-06",
                  "fetched_at": "2026-05-06T00:00:00Z",
                  "source_url": "https://example.test",
                  "models": {
                    "gpt-5.5": {"input": 5.0, "cached_input": 0.5, "output": 30.0}
                  }
                }
                """,
                encoding="utf-8",
            )

            cache = load_pricing_cache(cache_path, "2026-05-06")

        self.assertIsNotNone(cache)
        assert cache is not None
        self.assertEqual(cache.rates["gpt-5.5"].output, 30.0)

    def test_with_pricing_adds_estimates_to_ranges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "pricing.json"
            cache_path.write_text(
                """
                {
                  "fetched_for_day": "2026-05-06",
                  "fetched_at": "2026-05-06T00:00:00Z",
                  "source_url": "https://example.test",
                  "models": {
                    "gpt-5.5": {"input": 5.0, "cached_input": 0.5, "output": 30.0},
                    "gpt-5.3-codex": {"input": 1.75, "cached_input": 0.175, "output": 14.0},
                    "gpt-5.4-mini": {"input": 0.75, "cached_input": 0.075, "output": 4.5}
                  }
                }
                """,
                encoding="utf-8",
            )
            summary = {
                "totals": {
                    "input_tokens": 100_000,
                    "cached_input_tokens": 80_000,
                    "output_tokens": 1_000,
                    "non_cached_input_tokens": 20_000,
                },
                "sessions": [{"model": None}],
                "ranges": {
                    "last_7_days": {
                        "totals": {
                            "input_tokens": 200_000,
                            "cached_input_tokens": 150_000,
                            "output_tokens": 2_000,
                            "non_cached_input_tokens": 50_000,
                        },
                        "sessions": [{"model": None}],
                    }
                },
            }

            priced = with_pricing(summary, cache_path=cache_path, today="2026-05-06")

        self.assertIn("pricing", priced["ranges"]["last_7_days"])
        self.assertEqual(priced["ranges"]["last_7_days"]["pricing"]["estimates"][0]["model"], "gpt-5.5")


if __name__ == "__main__":
    unittest.main()
