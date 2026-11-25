"""Download the Online Retail II dataset from the UCI Machine Learning Repository.

The file is about 43.5 MB, so it is not committed. It is saved to data/raw/ (ignored by Git).
Dataset: https://archive.ics.uci.edu/dataset/502/online+retail+ii (CC BY 4.0)

Usage:
    python data/download.py
"""

import io
import zipfile
from pathlib import Path

import requests

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
RAW_DIR = Path(__file__).resolve().parent / "raw"
EXPECTED = "online_retail_II.xlsx"


def main():
    target = RAW_DIR / EXPECTED
    if target.exists():
        print(f"{target} already exists, nothing to do.")
        return

    print(f"Downloading {URL} ...")
    response = requests.get(URL, timeout=120)
    response.raise_for_status()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        if EXPECTED not in archive.namelist():
            raise SystemExit(f"{EXPECTED} not found in the download. Files: {archive.namelist()}")
        archive.extract(EXPECTED, RAW_DIR)
    print(f"Saved {target} ({target.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
