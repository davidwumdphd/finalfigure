"""Structural validation for hash-addressed CSV RefData sources."""

import hashlib
from pathlib import Path

import pytest

from finalfigure.spec.data import HashMismatchError, load_ref
from finalfigure.spec.datasource import RefData


def _csv_ref(tmp_path: Path, text: str, *, dtypes: dict[str, str] | None = None) -> RefData:
    raw = text.encode("utf-8")
    (tmp_path / "data.csv").write_bytes(raw)
    return RefData(
        path="data.csv",
        sha256=hashlib.sha256(raw).hexdigest(),
        format="csv",
        dtypes={} if dtypes is None else dtypes,
    )


def test_hash_mismatch_precedes_csv_structure_validation(tmp_path: Path) -> None:
    ref = _csv_ref(tmp_path, "x,x\n1,2\n")
    bad_ref = RefData(
        path=ref.path,
        sha256="0" * 64,
        format=ref.format,
        dtypes=ref.dtypes,
    )

    with pytest.raises(HashMismatchError):
        load_ref(bad_ref, tmp_path)


def test_unclosed_quotes_cannot_absorb_following_rows(tmp_path: Path) -> None:
    ref = _csv_ref(tmp_path, 'id,name\n1,"alpha\n2,beta\n')
    with pytest.raises(ValueError, match=r"RefData 'data\.csv' CSV line 3:"):
        load_ref(ref, tmp_path)


@pytest.mark.parametrize(
    "text,reason",
    [
        ("x,x\n1,2\n", "duplicate column name 'x' at columns 1 and 2"),
        ("x,   \n1,2\n", "column 2 has an empty name"),
        ("", "expected at least one named column"),
    ],
)
def test_invalid_header(tmp_path: Path, text: str, reason: str) -> None:
    ref = _csv_ref(tmp_path, text)
    with pytest.raises(ValueError, match=rf"RefData 'data\.csv' CSV header: {reason}\."):
        load_ref(ref, tmp_path)


def test_dtype_declarations_must_name_header_columns(tmp_path: Path) -> None:
    ref = _csv_ref(
        tmp_path,
        "x\n1\n",
        dtypes={"z": "f64", "ghost": "str"},
    )

    with pytest.raises(
        ValueError,
        match=(
            r"RefData 'data\.csv' CSV header: dtype declarations name absent "
            r"columns: 'ghost', 'z'\."
        ),
    ):
        load_ref(ref, tmp_path)


@pytest.mark.parametrize(
    ("row", "actual"),
    (("1,2,3", 3), ("1", 1)),
    ids=("wider", "shorter"),
)
def test_row_width_must_match_header(tmp_path: Path, row: str, actual: int) -> None:
    ref = _csv_ref(tmp_path, f"x,y\n{row}\n")

    with pytest.raises(
        ValueError,
        match=(
            r"RefData 'data\.csv' CSV row 2: expected 2 fields from header, "
            rf"got {actual}\."
        ),
    ):
        load_ref(ref, tmp_path)


def test_a_csv_file_saved_by_excel_keeps_its_first_column_name(tmp_path: Path) -> None:
    ref = _csv_ref(tmp_path, "\ufeffdose,response\n1,2\n", dtypes={"dose": "f64"})
    assert load_ref(ref, tmp_path).column("dose").values == (1.0,)
