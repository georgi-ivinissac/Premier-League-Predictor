"""Validated competition and provider settings. Loading never downloads data."""

import argparse
import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from string import Formatter
from typing import Mapping, Optional, Tuple
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS = Path(os.environ.get(
    "FOOTBALL_PREDICTOR_CONFIG",
    str(PROJECT_ROOT / "config" / "settings.json"),
)).expanduser().resolve()
ID_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
ENV_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]*$")


class ConfigError(ValueError):
    """An invalid or incomplete configuration."""


def _object(value, context, required, optional=()):
    if not isinstance(value, dict):
        raise ConfigError(f"{context} must be an object")
    if set(required) - value.keys():
        raise ConfigError(f"{context} is missing required fields")
    if value.keys() - set(required) - set(optional):
        raise ConfigError(f"{context} contains unsupported fields")
    return value


def _string(value, context):
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{context} must be a nonempty string")
    return value


def _integer(value, context, minimum=1, maximum=None):
    if type(value) is not int or value < minimum:
        raise ConfigError(f"{context} must be an integer >= {minimum}")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{context} must be <= {maximum}")
    return value


def _boolean(value, context):
    if type(value) is not bool:
        raise ConfigError(f"{context} must be a boolean")
    return value


def _strings(value, context):
    if not isinstance(value, list):
        raise ConfigError(f"{context} must be a list")
    result = tuple(_string(item, context) for item in value)
    if len(set(result)) != len(result):
        raise ConfigError(f"{context} contains duplicate entries")
    return result


def _read_json(path):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ConfigError(f"Duplicate JSON field in {path}")
            result[key] = value
        return result

    try:
        return json.loads(Path(path).read_text(encoding="utf-8"),
                          object_pairs_hook=unique_keys)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Cannot read valid JSON from {path}") from exc


def _path(value, base, context):
    path = Path(_string(value, context))
    return (base / path).resolve()


@dataclass(frozen=True)
class Competition:
    id: str
    name: str
    country: str
    division: Optional[int]
    season_format: str
    historical_names: Tuple[str, ...]
    competition_type: str
    promotion_to: Tuple[str, ...]
    relegation_to: Tuple[str, ...]


def load_registry(path):
    raw = _object(_read_json(path), "registry", ("schema_version", "competitions"))
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ConfigError("Unsupported registry schema version")
    if not isinstance(raw["competitions"], list) or not raw["competitions"]:
        raise ConfigError("Registry must contain competitions")
    registry = {}
    fields = tuple(Competition.__dataclass_fields__)
    for entry in raw["competitions"]:
        item = _object(entry, "competition", fields)
        identifier = _string(item["id"], "competition ID")
        if not ID_PATTERN.fullmatch(identifier) or identifier in registry:
            raise ConfigError("Competition IDs must be unique stable kebab-case IDs")
        country = _string(item["country"], "country")
        if not re.fullmatch(r"[A-Z]{2}", country):
            raise ConfigError("Country must be a two-letter uppercase code")
        kind = item["competition_type"]
        if kind not in ("league", "domestic_cup", "continental", "friendly"):
            raise ConfigError("Unsupported competition type")
        division = item["division"]
        if kind == "league":
            _integer(division, "league division")
        elif division is not None:
            raise ConfigError("Non-league competitions must have a null division")
        if item["season_format"] not in ("autumn_spring", "calendar_year"):
            raise ConfigError("Unsupported season format")
        registry[identifier] = Competition(
            identifier, _string(item["name"], "competition name"), country,
            division, item["season_format"],
            _strings(item["historical_names"], "historical names"), kind,
            _strings(item["promotion_to"], "promotion links"),
            _strings(item["relegation_to"], "relegation links"),
        )
    for competition in registry.values():
        for direction, targets in (("promotion", competition.promotion_to),
                                   ("relegation", competition.relegation_to)):
            for target_id in targets:
                target = registry.get(target_id)
                if target is None:
                    raise ConfigError("Competition link references an unknown ID")
                if (competition.competition_type != "league"
                        or target.competition_type != "league"
                        or competition.country != target.country):
                    raise ConfigError("Division links must connect leagues in the same country")
                delta = -1 if direction == "promotion" else 1
                if target.division != competition.division + delta:
                    raise ConfigError("Division links must connect adjacent division levels")
                reverse = target.relegation_to if direction == "promotion" else target.promotion_to
                if competition.id not in reverse:
                    raise ConfigError("Division links must be reciprocal")
    return registry


@dataclass(frozen=True)
class HistoricalRange:
    start_year: int
    end_year: Optional[int]

    def season_start_years(self, competition, today=None):
        """Include the preceding autumn season; filter match dates after import."""
        last = self.end_year if self.end_year is not None else (today or date.today()).year
        first = self.start_year - (competition.season_format == "autumn_spring")
        return range(max(1, first), last + 1)

    def contains(self, match_date, today=None):
        last = self.end_year if self.end_year is not None else (today or date.today()).year
        return self.start_year <= match_date.year <= last


@dataclass(frozen=True)
class CacheSettings:
    enabled: bool
    directory: Path
    ttl_seconds: int


@dataclass(frozen=True)
class Credentials:
    values: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True)
class ProviderMapping:
    code: Optional[str] = None
    filenames: Tuple[str, ...] = ()
    paths: Tuple[str, ...] = ()
    season_paths: Mapping[int, Tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Provider:
    id: str
    enabled: bool
    kind: str
    mappings: Mapping[str, ProviderMapping]
    credential_env: Mapping[str, str]
    refresh_seconds: Mapping[str, int]
    url_template: Optional[str] = None
    root: Optional[Path] = None
    priority: int = 100
    terms_reference: str = ""
    access_policy: str = "unreviewed"
    min_request_interval_seconds: int = 1
    max_attempts: int = 3
    timeout_seconds: int = 30
    cost_per_1000_requests: Optional[float] = None
    cost_currency: Optional[str] = None

    def credentials(self, environ=None):
        """Resolve secrets only when needed; never include values in repr/errors."""
        environment = os.environ if environ is None else environ
        values = {}
        for name, variable in self.credential_env.items():
            value = environment.get(variable)
            if not isinstance(value, str) or not value.strip():
                raise ConfigError(f"Provider {self.id} requires environment variable {variable}")
            values[name] = value
        return Credentials(values)

    def result_locations(self, competition_id, season_start):
        """Return configured candidates, without promising coverage or fetching."""
        _integer(season_start, "season start year", maximum=9998)
        if competition_id not in self.mappings:
            raise ConfigError(f"Provider {self.id} has no mapping for {competition_id}")
        mapping = self.mappings[competition_id]
        season = f"{season_start}-{(season_start + 1) % 100:02d}"
        if self.kind == "http_text":
            return tuple(self.url_template.format(path=path.format(season=season))
                         for path in mapping.season_paths.get(season_start, mapping.paths))
        if self.kind == "http_csv":
            season = f"{season_start % 100:02d}{(season_start + 1) % 100:02d}"
            return (self.url_template.format(season=season, code=mapping.code),)
        season = f"{season_start}-{(season_start + 1) % 100:02d}"
        return tuple(str(self.root / season / filename) for filename in mapping.filenames)


@dataclass(frozen=True)
class AppConfig:
    competitions: Mapping[str, Competition]
    enabled_competitions: Tuple[str, ...]
    historical: HistoricalRange
    cache: CacheSettings
    providers: Mapping[str, Provider]
    offline: bool = False
    raw_directory: Path = PROJECT_ROOT / "data" / "raw"
    output_directory: Path = PROJECT_ROOT / "data" / "derived" / "imports"
    club_aliases: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    tracked_clubs: Tuple[Tuple[str, str], ...] = ()
    canonical_directory: Path = PROJECT_ROOT / "data" / "canonical"
    derived_directory: Path = PROJECT_ROOT / "data" / "derived"
    reports_directory: Path = PROJECT_ROOT / "data" / "output"
    settings_path: Path = DEFAULT_SETTINGS
    config_hash: str = ""

    def summary(self):
        """Safe CLI output: credential references are names, never secret values."""
        return {
            "settings_path": str(self.settings_path),
            "config_hash": self.config_hash,
            "competitions": list(self.competitions),
            "enabled_competitions": list(self.enabled_competitions),
            "offline": self.offline,
            "raw_directory": str(self.raw_directory),
            "output_directory": str(self.output_directory),
            "canonical_directory": str(self.canonical_directory),
            "derived_directory": str(self.derived_directory),
            "reports_directory": str(self.reports_directory),
            "historical": {"start_year": self.historical.start_year,
                           "end_year": self.historical.end_year},
            "cache": {"enabled": self.cache.enabled,
                      "directory": str(self.cache.directory),
                      "ttl_seconds": self.cache.ttl_seconds},
            "providers": {key: {"enabled": provider.enabled,
                                "kind": provider.kind,
                                "priority": provider.priority,
                                "access_policy": provider.access_policy,
                                "terms_reference": provider.terms_reference,
                                "min_request_interval_seconds": provider.min_request_interval_seconds,
                                "mapped_competitions": list(provider.mappings),
                                "credential_env": dict(provider.credential_env),
                                "refresh_seconds": dict(provider.refresh_seconds),
                                "cost_per_1000_requests": provider.cost_per_1000_requests,
                                "cost_currency": provider.cost_currency}
                          for key, provider in self.providers.items()},
        }


def _text_paths(value):
    paths = _strings(value, "text paths")
    if not paths:
        raise ConfigError("Text mappings require source paths")
    for source_path in paths:
        if (not re.fullmatch(r"[A-Za-z0-9_./{}-]+", source_path)
                or any(part in ("", ".", "..") for part in source_path.split("/"))
                or not source_path.endswith(".txt")):
            raise ConfigError("Text paths require a safe relative .txt path")
        try:
            placeholders = [name for _, name, _, _ in Formatter().parse(source_path) if name is not None]
            if placeholders != ["season"] or any(spec or conversion for _, _, spec, conversion
                                                  in Formatter().parse(source_path)):
                raise ConfigError("Text paths require exactly one {season} placeholder")
            source_path.format(season="1999-00")
        except ValueError as exc:
            raise ConfigError("Invalid text path template") from exc
    return paths


def _provider(identifier, raw, registry, base):
    if not ID_PATTERN.fullmatch(identifier):
        raise ConfigError("Provider ID must be stable kebab-case")
    item = _object(raw, "provider", ("enabled", "kind", "mappings", "credential_env",
                                     "refresh_seconds"), ("url_template", "root", "priority",
                                     "terms_reference", "access_policy", "min_request_interval_seconds",
                                     "max_attempts", "timeout_seconds", "cost_per_1000_requests",
                                     "cost_currency"))
    kind = item["kind"]
    if kind not in ("http_csv", "http_text", "local_text"):
        raise ConfigError("Unsupported provider kind")
    mappings = {}
    if not isinstance(item["mappings"], dict) or not item["mappings"]:
        raise ConfigError("Provider mappings must be a nonempty object")
    for competition_id, value in item["mappings"].items():
        if competition_id not in registry:
            raise ConfigError("Provider mapping references an unknown competition")
        if registry[competition_id].season_format != "autumn_spring":
            raise ConfigError("Current provider adapters require autumn_spring seasons")
        if kind == "http_csv":
            value = _object(value, "CSV mapping", ("code",))
            code = _string(value["code"], "provider code")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", code):
                raise ConfigError("Invalid provider code")
            mappings[competition_id] = ProviderMapping(code=code)
        elif kind == "http_text":
            value = _object(value, "text mapping", ("paths",), ("season_paths",))
            overrides = value.get("season_paths", {})
            if not isinstance(overrides, dict):
                raise ConfigError("Season paths must be an object indexed by start year")
            season_paths = {}
            for year, paths in overrides.items():
                if not re.fullmatch(r"[1-9][0-9]{0,3}", year):
                    raise ConfigError("Season path overrides require numeric start years")
                season_paths[_integer(int(year), "season override year", maximum=9998)] = _text_paths(paths)
            mappings[competition_id] = ProviderMapping(paths=_text_paths(value['paths']), season_paths=season_paths)
        else:
            value = _object(value, "local mapping", ("filenames",))
            filenames = _strings(value["filenames"], "local filenames")
            if not filenames or any(not re.fullmatch(r"[A-Za-z0-9_-]+\.txt", name)
                                    for name in filenames):
                raise ConfigError("Local mappings require simple .txt filenames")
            mappings[competition_id] = ProviderMapping(filenames=filenames)
    credentials = item["credential_env"]
    if not isinstance(credentials, dict):
        raise ConfigError("credential_env must be an object of environment variable references")
    for name, variable in credentials.items():
        _string(name, "credential name")
        if not isinstance(variable, str) or not ENV_PATTERN.fullmatch(variable):
            raise ConfigError("Credentials must reference uppercase environment variable names")
    refresh = _object(item["refresh_seconds"], "refresh intervals", ("results",))
    _integer(refresh["results"], "results refresh interval")
    url = None
    root = None
    if kind in ("http_csv", "http_text"):
        if "root" in item:
            raise ConfigError("HTTP providers cannot have a local root")
        url = _string(item.get("url_template"), "URL template")
        # No credentials or arbitrary substitutions belong in source-controlled URLs.
        try:
            parsed = urlsplit(url)
            fields = list(Formatter().parse(url))
        except ValueError as exc:
            raise ConfigError("Invalid provider URL template") from exc
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ConfigError("Provider URL must use HTTPS without embedded credentials")
        if parsed.query or parsed.fragment:
            raise ConfigError("Provider URL cannot contain query parameters or fragments")
        placeholders = [name for _, name, _, _ in fields if name is not None]
        expected = ["code", "season"] if kind == "http_csv" else ["path"]
        if sorted(placeholders) != expected:
            raise ConfigError("URL template has incorrect placeholders for the provider kind")
        if any(spec or conversion for _, _, spec, conversion in fields):
            raise ConfigError("URL placeholders cannot use conversions or format specifications")
        try:
            url.format(season="9900", code="E0", path="england/master/1999-00/1-premierleague.txt")
        except (KeyError, ValueError, IndexError) as exc:
            raise ConfigError("Invalid provider URL template") from exc
    else:
        if "url_template" in item:
            raise ConfigError("Local providers cannot have a URL template")
        root = _path(item.get("root"), base, "local provider root")
    policy = item.get("access_policy", "unreviewed")
    if policy not in ("public_domain", "restricted", "unreviewed", "licensed"):
        raise ConfigError("Unsupported provider access policy")
    terms = item.get("terms_reference", "")
    if not isinstance(terms, str) or (policy != "unreviewed" and not terms.strip()):
        raise ConfigError("Reviewed providers require a terms reference")
    cost = item.get("cost_per_1000_requests")
    currency = item.get("cost_currency")
    if (cost is None) != (currency is None):
        raise ConfigError("Provider cost metadata requires both rate and currency")
    if cost is not None:
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            raise ConfigError("Provider cost per 1000 requests must be a finite nonnegative number")
        try:
            cost = float(cost)
        except OverflowError as exc:
            raise ConfigError("Provider cost per 1000 requests must be a finite nonnegative number") from exc
        if not math.isfinite(cost) or cost < 0:
            raise ConfigError("Provider cost per 1000 requests must be a finite nonnegative number")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
            raise ConfigError("Provider cost currency must be a three-letter uppercase code")
    return Provider(identifier, _boolean(item["enabled"], "provider enabled"), kind,
                    mappings, dict(credentials), dict(refresh), url, root,
                    _integer(item.get("priority", 100), "provider priority", minimum=0),
                    terms, policy,
                    _integer(item.get("min_request_interval_seconds", 1), "request interval"),
                    _integer(item.get("max_attempts", 3), "maximum attempts", maximum=10),
                    _integer(item.get("timeout_seconds", 30), "request timeout"),
                    cost, currency)


def load_config(path=DEFAULT_SETTINGS):
    """Resolve file paths relative to the settings file, independent of cwd."""
    path = Path(path).resolve()
    raw = _object(_read_json(path), "settings", ("schema_version", "registry",
                  "enabled_competitions", "historical", "cache", "providers"),
                  ("offline", "raw_directory", "output_directory", "club_aliases", "tracked_clubs",
                   "canonical_directory", "derived_directory", "reports_directory"))
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ConfigError("Unsupported settings schema version")
    registry = load_registry(_path(raw["registry"], path.parent, "registry path"))
    enabled = _strings(raw["enabled_competitions"], "enabled competitions")
    if not enabled or any(key not in registry for key in enabled):
        raise ConfigError("Enabled competitions must reference registered IDs")
    history = _object(raw["historical"], "historical range", (), ("start_year", "end_year"))
    start = _integer(history.get("start_year", 2000), "start year", maximum=9998)
    end = history.get("end_year")
    if end is not None:
        _integer(end, "end year", minimum=start, maximum=9998)
    cache = _object(raw["cache"], "cache", ("enabled", "directory", "ttl_seconds"))
    cache_settings = CacheSettings(
        _boolean(cache["enabled"], "cache enabled"),
        _path(cache["directory"], path.parent, "cache directory"),
        _integer(cache["ttl_seconds"], "cache TTL"),
    )
    if not isinstance(raw["providers"], dict) or not raw["providers"]:
        raise ConfigError("Providers must be a nonempty object")
    providers = {key: _provider(key, value, registry, path.parent)
                 for key, value in raw["providers"].items()}
    for identifier in enabled:
        if not any(provider.enabled and identifier in provider.mappings
                   for provider in providers.values()):
            raise ConfigError(f"Enabled competition {identifier} has no enabled provider mapping")
    aliases = raw.get("club_aliases", {})
    if not isinstance(aliases, dict):
        raise ConfigError("Club aliases must be an object indexed by country")
    for country, names in aliases.items():
        if not re.fullmatch(r"[A-Z]{2}", country) or not isinstance(names, dict):
            raise ConfigError("Club aliases require country codes and name mappings")
        for alias, canonical in names.items():
            _string(alias, "club alias")
            _string(canonical, "canonical club name")
        if len({name.strip().casefold() for name in names}) != len(names):
            raise ConfigError("Club aliases must not differ only by case or whitespace")
        lookup = {name.strip().casefold(): canonical for name, canonical in names.items()}
        if any(lookup.get(canonical.strip().casefold(), canonical) != canonical
               for canonical in names.values()):
            raise ConfigError("Club aliases cannot contain chains or cycles")
    tracked = []
    if not isinstance(raw.get("tracked_clubs", []), list):
        raise ConfigError("Tracked clubs must be a list")
    for club in raw.get("tracked_clubs", []):
        club = _object(club, "tracked club", ("country", "name"))
        if not isinstance(club["country"], str) or not re.fullmatch(r"[A-Z]{2}", club["country"]):
            raise ConfigError("Tracked club requires a country code")
        tracked.append((club["country"], _string(club["name"], "tracked club name")))
    config_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    configuration = AppConfig(registry, enabled, HistoricalRange(start, end), cache_settings, providers,
                     _boolean(raw.get("offline", False), "offline"),
                     _path(raw.get("raw_directory", "../data/raw"), path.parent, "raw directory"),
                     _path(raw.get("output_directory", "../data/derived/imports"), path.parent, "output directory"),
                     aliases, tuple(tracked),
                     _path(raw.get("canonical_directory", "../data/canonical"), path.parent, "canonical directory"),
                     _path(raw.get("derived_directory", "../data/derived"), path.parent, "derived directory"),
                     _path(raw.get("reports_directory", "../data/output"), path.parent, "reports directory"),
                     path, config_hash)
    roots = [configuration.raw_directory, configuration.canonical_directory,
             configuration.derived_directory, configuration.reports_directory, configuration.cache.directory]
    for index, left in enumerate(roots):
        for right in roots[index + 1:]:
            if left == right or left in right.parents or right in left.parents:
                raise ConfigError('Raw, canonical, derived, output, and cache roots must not overlap')
    for root in (configuration.raw_directory, configuration.canonical_directory,
                 configuration.reports_directory, configuration.cache.directory):
        staged = configuration.output_directory
        if staged == root or staged in root.parents or root in staged.parents:
            raise ConfigError('Staged imports cannot overlap raw, canonical, output, or cache storage')
    return configuration


def main():
    parser = argparse.ArgumentParser(description="Validate and inspect Football Predictor settings")
    parser.add_argument("--config", type=Path, default=DEFAULT_SETTINGS)
    args = parser.parse_args()
    try:
        configuration = load_config(args.config)
    except ConfigError as exc:
        parser.exit(2, f"Configuration error: {exc}\n")
    print(json.dumps(configuration.summary(), indent=2))


if __name__ == "__main__":
    main()
