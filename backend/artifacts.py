"""Canonical locations for generated application data and immutable history."""

from dataclasses import dataclass
from pathlib import Path

from backend.config import AppConfig, PROJECT_ROOT


@dataclass(frozen=True)
class ArtifactPaths:
    import_staging: Path
    canonical_database: Path
    feature_datasets: Path
    model_registry: Path
    evaluation_reports: Path
    application_runs: Path
    service_assets: Path


def artifact_paths(config: AppConfig, database=None):
    context_root = config.derived_directory / "context"
    return ArtifactPaths(
        import_staging=config.output_directory,
        canonical_database=Path(database or config.canonical_directory / "football.sqlite").resolve(),
        feature_datasets=context_root,
        model_registry=context_root / "registry",
        evaluation_reports=config.reports_directory,
        application_runs=config.derived_directory / "application-runs",
        service_assets=PROJECT_ROOT / "web",
    )
