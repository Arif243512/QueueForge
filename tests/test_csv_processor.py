
import pytest

from queueforge.csv_processor import analyze_csv
from queueforge.models import Job, JobStatus
from queueforge.storage import JobStorage
from queueforge.tasks import create_registry
from queueforge.worker import Worker


@pytest.fixture
def csv_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "queueforge.csv_processor.DATA_DIR",
        tmp_path
    )

    return tmp_path


def test_basic_analysis(csv_directory):
    path = csv_directory / "sample.csv"

    path.write_text(
        "name,score\n"
        "Alice,80\n"
        "Bob,100\n",
        encoding="utf-8"
    )

    result = analyze_csv("sample.csv")

    assert result["row_count"] == 2
    assert result["column_count"] == 2
    assert result["numeric_columns"]["score"]["mean"] == 90


def test_missing_values(csv_directory):
    path = csv_directory / "missing.csv"

    path.write_text(
        "name,score\n"
        "Alice,80\n"
        "Bob,\n",
        encoding="utf-8"
    )

    result = analyze_csv("missing.csv")

    assert result["missing_values"]["score"] == 1
    assert result["total_missing_values"] == 1


def test_numeric_statistics(csv_directory):
    path = csv_directory / "numbers.csv"

    path.write_text(
        "value\n10\n20\n30\n40\n50\n",
        encoding="utf-8"
    )

    result = analyze_csv("numbers.csv")
    stats = result["numeric_columns"]["value"]

    assert stats["count"] == 5
    assert stats["mean"] == 30
    assert stats["median"] == 30
    assert stats["min"] == 10
    assert stats["max"] == 50
    assert stats["sum"] == 150

    assert stats["standard_deviation"] == pytest.approx(
        14.1421356237
    )


def test_categorical_detection(csv_directory):
    path = csv_directory / "categories.csv"

    path.write_text(
        "city,population\n"
        "Toronto,3000000\n"
        "Ottawa,1000000\n",
        encoding="utf-8"
    )

    result = analyze_csv("categories.csv")

    assert "city" in result["categorical_columns"]
    assert "population" in result["numeric_columns"]


def test_missing_file(csv_directory):
    with pytest.raises(FileNotFoundError):
        analyze_csv("unknown.csv")


def test_invalid_extension(csv_directory):
    with pytest.raises(ValueError):
        analyze_csv("notes.txt")


def test_path_traversal(csv_directory):
    with pytest.raises(ValueError):
        analyze_csv("../secret.csv")


def test_empty_file(csv_directory):
    path = csv_directory / "empty.csv"

    path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError):
        analyze_csv("empty.csv")


def test_csv_worker_integration(csv_directory):
    path = csv_directory / "sample.csv"

    path.write_text(
        "value\n10\n20\n30\n",
        encoding="utf-8"
    )

    storage = JobStorage(
        str(csv_directory / "test.db")
    )

    registry = create_registry()
    worker = Worker(storage, registry)

    job = Job(
        name="analyze_csv",
        payload={"filename": "sample.csv"}
    )

    storage.enqueue(job)

    assert worker.run_once() is True

    completed = storage.get_job(job.id)

    assert completed.status == JobStatus.COMPLETED
    assert completed.result["row_count"] == 3

    assert (
        completed.result["numeric_columns"]["value"]["mean"]
        == 20
    )
