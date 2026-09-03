import os
import datetime
import requests

owner = "openfootball"
repo = "england"

# Read GitHub token from environment (set GITHUB_TOKEN)
token = os.environ.get("GITHUB_TOKEN")
headers = {"Accept": "application/vnd.github.v3+json"}
if token:
    headers["Authorization"] = f"token {token}"

# list top-level contents (returns a list of dicts)
url = f"https://api.github.com/repos/{owner}/{repo}/contents/"
resp = requests.get(url, headers=headers)
resp.raise_for_status()
items = resp.json()

print("Authenticated:" , bool(token))
print("Rate limit remaining:", resp.headers.get("X-RateLimit-Remaining"), "reset:", datetime.datetime.fromtimestamp(int(resp.headers.get("X-RateLimit-Reset",0))))

folders = [
    item["name"]
    for item in items
    if isinstance(item, dict) and item.get("type") == "dir"
]

all_data = {}

for folder in folders:
    # 2. List files inside each folder
    folder_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{folder}"
    resp = requests.get(folder_url, headers=headers)
    try:
        resp.raise_for_status()
    except requests.HTTPError:
        print(f"Failed to list folder '{folder}': {resp.status_code} {resp.text[:200]}")
        continue

    try:
        files = resp.json()
    except ValueError:
        print(f"Non-JSON response for folder '{folder}': {resp.text[:200]}")
        continue

    if not isinstance(files, list):
        print(f"Unexpected JSON type for folder '{folder}': {type(files)} - skipping. Preview: {str(files)[:200]}")
        continue

    # 3. Find the specific file you want (adjust the match condition)
    target_file = next((f for f in files if isinstance(f, dict) and f.get("name") == "scores.json"), None)

    if target_file:
        raw_url = target_file.get("download_url")
        if not raw_url:
            print(f"No download_url for '{folder}' entry: {target_file}")
            continue

        # raw.githubusercontent serves raw files; auth header optional
        data_resp = requests.get(raw_url, headers=headers)
        try:
            data_resp.raise_for_status()
            data = data_resp.json()
        except Exception as e:
            print(f"Failed to download/parse '{raw_url}': {e}")
            continue

        all_data[folder] = data

print(all_data.keys())
print(all_data)