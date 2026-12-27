"""Automated checks that must pass before the app is built and published."""
import csv
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

MIN_ROWS = 200      # Version 1 has 200 rows
MAE_LIMIT = 1.50    # Highest average error (USD/t) we allow to be released
URL = "http://127.0.0.1:5000/"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so APP.py can be imported


def read_data():
    with open("data/freight.csv", newline="") as f:
        return list(csv.DictReader(f))


def find_mae(node):
    """Look for the 'mae' number anywhere inside DVC's JSON answer."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key.lower() == "mae":
                return float(value)
            found = find_mae(value)
            if found is not None:
                return found
    return None


def test_data_has_enough_rows():
    rows = read_data()
    assert len(rows) >= MIN_ROWS, f"only {len(rows)} rows"


def test_data_values_are_positive_numbers():
    # Line 1 of the file is the header, so the first data row is line 2
    for line, row in enumerate(read_data(), start=2):
        for column, value in row.items():
            assert value not in (None, ""), f"line {line}: {column} is empty"
            assert float(value) > 0, f"line {line}: {column} = {value}"


def test_model_error_is_within_limit():
    result = subprocess.run(["dvc", "metrics", "show", "--json"],
                            capture_output=True, text=True, check=True)
    mae = find_mae(json.loads(result.stdout))
    assert mae is not None, "no 'mae' found in the DVC metrics"
    print(f"MAE = {mae:.2f}, limit = {MAE_LIMIT:.2f}")
    assert mae <= MAE_LIMIT, f"MAE {mae:.2f} is above the limit {MAE_LIMIT:.2f}"


def test_app_opens():
    app = subprocess.Popen([sys.executable, "APP.py"])
    try:
        status = None
        for _ in range(30):             # wait up to about 30 seconds
            assert app.poll() is None, "APP.py stopped while starting"
            try:
                with urllib.request.urlopen(URL, timeout=2) as page:
                    status = page.status
                break
            except OSError:
                time.sleep(1)
        assert status == 200, "the app did not answer on port 5000"
    finally:
        app.terminate()
        app.wait(timeout=10)


def predict(distance, cargo, bunker):
    """Fill in the app's form and read the result, like a user would."""
    from APP import app
    form = {"distance": distance, "cargo": cargo, "bunker": bunker}
    page = app.test_client().post("/", data=form).get_data(as_text=True)
    return float(page.split("Result: ")[1].split()[0])


def test_reference_voyage():
    # make_data.py's formula without noise: 3 + 5000 * 600 / 300000 * 1 = 13.00
    result = predict(5000, 75000, 600)
    print(f"5000 nm, 75000 t, 600 USD/t -> {result:.2f} USD/t")
    assert abs(result - 13.00) <= 1.50, f"{result:.2f} is too far from 13.00"


def test_longer_voyage_costs_more():
    assert predict(11000, 75000, 600) > predict(2000, 75000, 600)
