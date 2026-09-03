from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

from dataset_import import load_dataset


COMPETITIONS = {
    "Premier League": ("1-premierleague",),
    "Championship": ("2-championship", "2-division1"),
    "League One": ("3-league1", "3-division2"),
    "League Two": ("4-league2", "4-division3"),
}
TABLE_COLUMNS = [
    "Team",
    "Played",
    "Win",
    "Draw",
    "Loss",
    "Goals For (Gf)",
    "Goals Against (Ga)",
    "Goals before Half-time (GBH)",
    "Goals after Half-time (GAH)",
    "Goals conceded before Half-time (GcBH)",
    "Goals conceded after Half-time (GcAH)",
    "Home Goals",
    "Away Goals",
    "Points",
    "Home Points",
    "Away Points",
    "Points per game (Ppg)",
    "Goals scored per game (Gfpg)",
    "Goals conceded per game (Gapg)",
]


OUTPUT_PATH = Path(__file__).resolve().parent.parent / "data" / "standings.xlsx"


def _new_team_record(team):
    return {
        "Team": team,
        "Played": 0,
        "Win": 0,
        "Draw": 0,
        "Loss": 0,
        "Goals For (Gf)": 0,
        "Goals Against (Ga)": 0,
        "Goals before Half-time (GBH)": 0,
        "Goals after Half-time (GAH)": 0,
        "Goals conceded before Half-time (GcBH)": 0,
        "Goals conceded after Half-time (GcAH)": 0,
        "Home Goals": 0,
        "Away Goals": 0,
        "Points": 0,
        "Home Points": 0,
        "Away Points": 0,
    }


def _record_result(record, goals_for, goals_against, is_home):
    record["Played"] += 1
    record["Goals For (Gf)"] += goals_for
    record["Goals Against (Ga)"] += goals_against

    if is_home:
        record["Home Goals"] += goals_for
    else:
        record["Away Goals"] += goals_for

    if goals_for > goals_against:
        record["Win"] += 1
        points = 3
    elif goals_for == goals_against:
        record["Draw"] += 1
        points = 1
    else:
        record["Loss"] += 1
        points = 0

    record["Points"] += points
    if is_home:
        record["Home Points"] += points
    else:
        record["Away Points"] += points


def calculate_standings(matches):
    """Calculate team standings from parsed match dictionaries."""
    records = defaultdict(lambda: _new_team_record(""))

    for match in matches:
        home_team = match["home_team"]
        away_team = match["away_team"]
        home = records[home_team]
        away = records[away_team]
        home["Team"] = home_team
        away["Team"] = away_team

        home_goals = match["home_goals"]
        away_goals = match["away_goals"]
        _record_result(home, home_goals, away_goals, is_home=True)
        _record_result(away, away_goals, home_goals, is_home=False)

        home_half = match["home_half_time_goals"]
        away_half = match["away_half_time_goals"]
        if home_half is not None and away_half is not None:
            home["Goals before Half-time (GBH)"] += home_half
            away["Goals before Half-time (GBH)"] += away_half
            home["Goals after Half-time (GAH)"] += home_goals - home_half
            away["Goals after Half-time (GAH)"] += away_goals - away_half
            home["Goals conceded before Half-time (GcBH)"] += away_half
            away["Goals conceded before Half-time (GcBH)"] += home_half
            home["Goals conceded after Half-time (GcAH)"] += away_goals - away_half
            away["Goals conceded after Half-time (GcAH)"] += home_goals - home_half

    standings = []
    for record in records.values():
        played = record["Played"]
        record["Points per game (Ppg)"] = round(record["Points"] / played, 3)
        record["Goals scored per game (Gfpg)"] = round(
            record["Goals For (Gf)"] / played, 3
        )
        record["Goals conceded per game (Gapg)"] = round(
            record["Goals Against (Ga)"] / played, 3
        )
        standings.append(record)

    return sorted(
        standings,
        key=lambda row: (
            -row["Points"],
            -(row["Goals For (Gf)"] - row["Goals Against (Ga)"]),
            -row["Goals For (Gf)"],
            row["Team"],
        ),
    )


def build_competition_tables(dataset):
    """Return season tables and all-season aggregate tables."""
    season_tables = {}
    aggregate_matches = defaultdict(list)

    for season, files in dataset.items():
        for competition, file_names in COMPETITIONS.items():
            matches = next(
                (files[file_name] for file_name in file_names if file_name in files),
                [],
            )
            season_tables[(season, competition)] = calculate_standings(matches)
            aggregate_matches[competition].extend(matches)

    aggregate_tables = {
        competition: calculate_standings(matches)
        for competition, matches in aggregate_matches.items()
    }
    return aggregate_tables, season_tables


def _write_table(sheet, rows, include_competition=None):
    header_row = sheet.max_row + 1
    headers = (["Competition"] if include_competition else []) + TABLE_COLUMNS
    sheet.append(headers)
    for cell in sheet[header_row]:
        cell.font = Font(bold=True)

    for row in rows:
        values = [row[column] for column in TABLE_COLUMNS]
        if include_competition:
            values.insert(0, include_competition)
        sheet.append(values)

    sheet.freeze_panes = f"A{header_row + 1}"
    sheet.auto_filter.ref = sheet.dimensions
    for column_cells in sheet.columns:
        width = min(max(len(str(cell.value or "")) for cell in column_cells) + 2, 34)
        sheet.column_dimensions[column_cells[0].column_letter].width = width


def _append_standings_section(sheet, competition, rows):
    sheet.append([competition])
    sheet.cell(sheet.max_row, 1).font = Font(bold=True, size=14)
    _write_table(sheet, rows)


def write_workbook(dataset, output_path=OUTPUT_PATH):
    """Write aggregate and season standings to an Excel workbook."""
    aggregate_tables, season_tables = build_competition_tables(dataset)
    workbook = Workbook()
    aggregate_sheet = workbook.active
    aggregate_sheet.title = "All Seasons"

    aggregate_sheet.append(["Competition"] + TABLE_COLUMNS)
    for cell in aggregate_sheet[1]:
        cell.font = Font(bold=True)

    for competition in COMPETITIONS:
        for row in aggregate_tables.get(competition, []):
            aggregate_sheet.append(
                [competition] + [row[column] for column in TABLE_COLUMNS]
            )
    aggregate_sheet.freeze_panes = "A2"
    aggregate_sheet.auto_filter.ref = aggregate_sheet.dimensions
    for column_cells in aggregate_sheet.columns:
        width = min(max(len(str(cell.value or "")) for cell in column_cells) + 2, 34)
        aggregate_sheet.column_dimensions[column_cells[0].column_letter].width = width

    seasons = sorted({season for season, _ in season_tables})
    for season in seasons:
        sheet = workbook.create_sheet(season)
        for index, competition in enumerate(COMPETITIONS):
            rows = season_tables[(season, competition)]
            _append_standings_section(sheet, competition, rows)
            if index < len(COMPETITIONS) - 1:
                for _ in range(5):
                    sheet.append([])

    output_path = Path(output_path)
    if output_path.exists():
        output_path.unlink()
    workbook.save(output_path)
    return output_path


if __name__ == "__main__":
    path = write_workbook(load_dataset())
    print(f"Saved standings workbook to {path}")
