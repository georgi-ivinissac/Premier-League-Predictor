import re
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_ROOT = PROJECT_ROOT / "data" / "england"
SEASON_PATTERN = re.compile(r"^\d{4}-\d{2}$")

# Newer files use "home v away 2-1"; older files use "home 2-1 away".
MODERN_MATCH = re.compile(
    r"^\s*(?:\d{1,2}:\d{2}\s+)?(?P<home>.+?)\s+v\s+(?P<away>.+?)\s+"
    r"(?P<home_goals>\d+)-(?P<away_goals>\d+)"
    r"(?:\s+\((?P<home_half>\d+)-(?P<away_half>\d+)\))?\s*$"
)
CLASSIC_MATCH = re.compile(
    r"^\s*(?:\d{1,2}:\d{2}\s+)?(?P<home>.+?)\s+"
    r"(?P<home_goals>\d+)-(?P<away_goals>\d+)"
    r"(?:\s+\((?P<home_half>\d+)-(?P<away_half>\d+)\))?\s+"
    r"(?P<away>.+?)\s*$"
)


def parse_match_file(path):
    """Read matches from one openfootball season file."""
    matches = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = MODERN_MATCH.match(line) or CLASSIC_MATCH.match(line)
        if not match:
            continue

        result = match.groupdict()
        matches.append(
            {
                "home_team": result["home"].strip(),
                "away_team": result["away"].strip(),
                "home_goals": int(result["home_goals"]),
                "away_goals": int(result["away_goals"]),
                "home_half_time_goals": (
                    int(result["home_half"]) if result["home_half"] else None
                ),
                "away_half_time_goals": (
                    int(result["away_half"]) if result["away_half"] else None
                ),
            }
        )
    return matches


def load_dataset(dataset_root=DATASET_ROOT):
    """Load all local league text files, grouped by season and division."""
    all_data = {}
    season_dirs = sorted(
        path
        for path in dataset_root.iterdir()
        if path.is_dir() and SEASON_PATTERN.match(path.name)
    )

    for season_dir in season_dirs:
        season_data = {}
        for path in sorted(season_dir.glob("*.txt")):
            season_data[path.stem] = parse_match_file(path)
        all_data[season_dir.name] = season_data

    return all_data


if __name__ == "__main__":
    dataset = load_dataset()
    match_count = sum(
        len(matches)
        for season in dataset.values()
        for matches in season.values()
    )
    print(f"Loaded {match_count} matches from {len(dataset)} seasons in {DATASET_ROOT}")