"""Offline storage and request-volume estimates for configured result imports."""

from datetime import date


def estimate_import(config, today=None):
    today = today or date.today()
    request_counts = {}
    maximum_attempts = 0
    priced_costs = []
    unpriced_providers = []
    for provider in sorted(config.providers.values(), key=lambda item: item.id):
        if not provider.enabled:
            continue
        count = 0
        for competition_id in config.enabled_competitions:
            if competition_id not in provider.mappings:
                continue
            competition = config.competitions[competition_id]
            for season in config.historical.season_start_years(competition, today=today):
                count += len(provider.result_locations(competition_id, season))
        if count:
            request_counts[provider.id] = {
                "requests": count,
                "maximum_attempts_per_request": provider.max_attempts,
            }
            maximum_attempts += count * provider.max_attempts
            if provider.cost_per_1000_requests is None:
                unpriced_providers.append(provider.id)
            else:
                priced_costs.append({
                    "provider": provider.id,
                    "currency": provider.cost_currency,
                    "maximum_cost": round(
                        count * provider.max_attempts
                        * provider.cost_per_1000_requests / 1000,
                        6,
                    ),
                })

    raw_files = sorted(config.raw_directory.rglob("*.raw")) if config.raw_directory.exists() else []
    sizes = [path.stat().st_size for path in raw_files]
    largest_sample = max(sizes, default=None)
    request_total = sum(item["requests"] for item in request_counts.values())
    return {
        "generated_for_date": today.isoformat(),
        "scope": {
            "competitions": list(config.enabled_competitions),
            "start_year": config.historical.start_year,
            "end_year": config.historical.end_year,
        },
        "requests": {
            "by_provider": request_counts,
            "total": request_total,
            "maximum_attempts": maximum_attempts,
        },
        "api_cost": {
            "provider_estimates": priced_costs,
            "unpriced_providers": unpriced_providers,
            "maximum_total": (
                round(sum(item["maximum_cost"] for item in priced_costs), 6)
                if not unpriced_providers
                and len({item["currency"] for item in priced_costs}) <= 1 else None
            ),
            "currency": (
                priced_costs[0]["currency"]
                if priced_costs and len({item["currency"] for item in priced_costs}) == 1
                else None
            ),
            "status": (
                "estimated"
                if not unpriced_providers
                and len({item["currency"] for item in priced_costs}) <= 1 else
                "incomplete_pricing_or_currency_conversion_required"
            ),
            "basis": "configured per-1000-request rate multiplied by maximum retry attempts",
        },
        "storage": {
            "retained_raw_samples": len(sizes),
            "largest_retained_raw_bytes": largest_sample,
            "projected_raw_bytes": (
                largest_sample * request_total if largest_sample is not None else None
            ),
            "estimate_method": (
                "request count multiplied by largest retained raw object"
                if largest_sample is not None else
                "unavailable until at least one retained raw object exists"
            ),
            "excludes": ["SQLite indexes", "derived reports", "temporary files"],
        },
        "event_level_imports_supported": False,
    }
