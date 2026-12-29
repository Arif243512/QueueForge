
import csv
import math

from pathlib import Path
from statistics import mean, median, pstdev


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def resolve_csv_path(filename: str) -> Path:
    """Resolve a CSV file inside the allowed data directory."""

    root = DATA_DIR.resolve()
    path = (root / filename).resolve()

    if not path.is_relative_to(root):
        raise ValueError("Access outside data directory is forbidden")

    if path.suffix.lower() != ".csv":
        raise ValueError("Only CSV files are supported")

    if not path.is_file():
        raise FileNotFoundError(f"CSV file not found: {filename}")

    return path


def analyze_csv(filename: str) -> dict:
    """Analyze a CSV file and return a statistical summary."""

    path = resolve_csv_path(filename)

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:
            raise ValueError("CSV file has no headers")

        columns = reader.fieldnames

        if len(columns) != len(set(columns)):
            raise ValueError("Duplicate column names")

        rows = list(reader)

    missing_values = {}
    numeric_columns = {}
    categorical_columns = []

    for column in columns:
        values = []
        missing_count = 0

        for row in rows:
            raw_value = row.get(column)

            if raw_value is None or not raw_value.strip():
                missing_count += 1
            else:
                values.append(raw_value.strip())

        missing_values[column] = missing_count

        if not values:
            continue

        try:
            numbers = [float(value) for value in values]

        except ValueError:
            categorical_columns.append(column)
            continue

        if not all(math.isfinite(n) for n in numbers):
            raise ValueError(
                f"Non-finite numeric value in column: {column}"
            )

        numeric_columns[column] = {
            "count": len(numbers),
            "sum": sum(numbers),
            "mean": mean(numbers),
            "median": median(numbers),
            "min": min(numbers),
            "max": max(numbers),
            "standard_deviation": pstdev(numbers)
        }

    return {
        "filename": filename,
        "row_count": len(rows),
        "column_count": len(columns),
        "columns": columns,
        "missing_values": missing_values,
        "total_missing_values": sum(missing_values.values()),
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns
    }
