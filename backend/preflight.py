"""Offline storage and request-volume estimates for configured result imports."""

from datetime import date


def estimate_import(config, today=None):
    today = today or date.today()
    request_counts = {}
    maximum_attempts = 0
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
