# Premier League Predictor — dataset import

Purpose: small helper to download `scores.json` files from the `openfootball/england` GitHub repo.

**Requirements**
- Python 3.8+
- `requests` library (`pip install requests`)

**Setup**
- Install dependencies:

```powershell
pip install requests
```

- (Recommended) create a GitHub Personal Access Token and set it as `GITHUB_TOKEN` to avoid API rate limits.

Temporary (current PowerShell session):

```powershell
$env:GITHUB_TOKEN = "ghp_..."
python dataset_import.py
```

Persistent (new terminals):

```powershell
setx GITHUB_TOKEN "ghp_..."
```

**Usage**

Run the importer:

```powershell
python dataset_import.py
```

**Notes**
- The script uses the GitHub API and will print rate-limit info. Using a token increases the limit to 5,000 requests/hour.
- Never commit your personal token to source control. Keep it private.
