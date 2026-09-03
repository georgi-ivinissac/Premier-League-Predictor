# Premier League Predictor — dataset import

Purpose: load league match data from the local `england` dataset.

**Requirements**
- Python 3.8+

**Usage**

Run the importer:

```powershell
python backend/dataset_import.py
```

Generate the standings workbook:

```powershell
python backend/standings.py
```

This creates `data/standings.xlsx`. The `All Seasons` sheet contains aggregate
standings for the Premier League, Championship, League One, and League Two.
Each remaining sheet represents one season and contains the four competition
tables in order, with five blank rows between tables. Historical files named
`division1`, `division2`, and `division3` are mapped to Championship, League
One, and League Two respectively.
Home Goals and Away Goals count goals scored in those locations. Half-time
statistics use only matches that include a half-time score. GBH and GAH count
goals scored before and after half-time; GcBH and GcAH count goals conceded in
those periods. Matches without a half-time score are still included in all
other statistics.

The script deletes any existing `data/standings.xlsx` before creating the new
workbook. Close the workbook in Excel or another program before running the
script.

**Notes**
- The script reads season files from `data/england`, so it does not require an internet connection or GitHub token.
- Data is returned by `load_dataset()` grouped as `season -> division file -> matches`.
- Each match contains home and away teams, full-time goals, and half-time goals when available.
