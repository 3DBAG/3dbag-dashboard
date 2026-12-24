"""Read release files and compute statistics within each file's coverage."""

import ast
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from dashboard.reconstruction import DISTRIBUTIONS, Reconstruction

FORMATS = {"cj": "CityJSON", "obj": "OBJ", "gpkg": "GeoPackage", "ifc": "IFC"}
LODS = ("1.2", "1.3", "2.2")
ERROR_NAMES = {
    1: "Extra building attribute",
    2: "Missing building attribute",
    3: "Extra surface attribute",
    4: "Missing surface attribute",
    5: "Incorrect data type",
    6: "Incorrect nullability",
    7: "Incorrect value",
}


def data_directory() -> Path:
    return Path(
        os.environ.get("BAG3D_DATA_DIR", Path(__file__).resolve().parents[2] / "data")
    )


def table_path(directory: Path, name: str) -> Path:
    csv = directory / f"{name}.csv"
    parquet = directory / f"{name}.parquet"
    if parquet.is_file() and (
        not csv.is_file() or parquet.stat().st_mtime_ns >= csv.stat().st_mtime_ns
    ):
        return parquet
    return csv


def read_table(directory: Path, name: str) -> pd.DataFrame:
    path = table_path(directory, name)
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path, low_memory=False)


def read_metadata(directory: Path) -> dict:
    return json.loads((directory / "metadata.json").read_text(encoding="utf-8"))


def parse_field(value: str) -> dict | list:
    # Older exports used Python literals with single quotes.
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return ast.literal_eval(value)


def incomplete_lods(value: str) -> bool:
    return not {"0", *LODS}.issubset(map(str, parse_field(value)))


def attribute_errors(validation: pd.DataFrame) -> dict:
    """Group each failure by format and original field, retaining affected tiles."""
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    tiles = validation["tile_id"]
    for key, name in FORMATS.items():
        column = f"{key}_attributes_with_errors"
        if column not in validation:
            continue
        for tile, value in zip(tiles, validation[column], strict=True):
            if pd.isna(value) or not value:
                continue
            for attribute, codes in parse_field(value).items():
                for code in map(int, codes):
                    if code:
                        error = ERROR_NAMES.get(code, f"Unknown code {code}")
                        groups[error][name][(attribute, None)][tile] = None

    if "gpkg_value_errors" in validation:
        for tile, value in zip(tiles, validation["gpkg_value_errors"], strict=True):
            if pd.isna(value) or not value:
                continue
            for layer, attributes in parse_field(value).items():
                for attribute, errors in attributes.items():
                    for error, count in errors.items():
                        label = error.replace("_", " ").capitalize()
                        groups[label][FORMATS["gpkg"]][(attribute, layer)][tile] = count
    return dict(groups)


def attribute_counts(fields: dict) -> tuple[int, int]:
    names = {field.split("attribute__")[-1] for field, _ in fields}
    tiles = {tile for affected in fields.values() for tile in affected}
    return len(names), len(tiles)


def percentage(count: int, total: int) -> str:
    return f"{count / total:.2%}" if total else "—"


def geometry_rows(validation: pd.DataFrame) -> list[list]:
    levels = {"Building": "building", "0 (footprint)": "footprint"}
    for lod in LODS:
        levels[lod] = f"buildingpart_lod{lod.replace('.', '')}"

    rows = []
    for key in ("cj", "obj"):
        totals = validation.filter(regex=f"^{key}_nr_").sum()
        for level, suffix in levels.items():
            checked = f"{key}_nr_checked_{suffix}"
            if checked not in totals:
                # OBJ has no footprints and older reports lack checked counts.
                continue
            total = int(totals[checked])
            invalid = int(totals[f"{key}_nr_invalid_{suffix}"])
            mismatch = "—"
            if key == "cj" and level in LODS:
                column = f"cj_nr_mismatch_errors_lod{level.replace('.', '')}"
                mismatch = f"{int(totals[column]):,}"
            rows.append(
                [
                    FORMATS[key],
                    level,
                    f"{total:,}",
                    f"{invalid:,}",
                    percentage(invalid, total),
                    mismatch,
                ]
            )
    return rows


def error_chart(validation: pd.DataFrame, key: str) -> go.Figure:
    fig = go.Figure()
    for level in ("0", *LODS):
        column = f"{key}_errors_lod{level.replace('.', '')}"
        if column not in validation:
            continue
        counts = Counter(
            str(code)
            for value in validation[column].dropna()
            if value
            for code in parse_field(value)
        )
        if counts:
            fig.add_bar(x=list(counts), y=list(counts.values()), name=f"LoD {level}")
    if not fig.data:
        fig.add_annotation(text="No error codes reported", showarrow=False)
    fig.update_xaxes(type="category", title="val3dity code")
    fig.update_yaxes(title="Reports", rangemode="tozero")
    return fig


def distribution(summary: Reconstruction, metric: str) -> go.Figure:
    fig = go.Figure()
    limit, bins = DISTRIBUTIONS[metric]
    edges = np.linspace(0, limit, bins + 1)
    centers = ((edges[1:] + edges[:-1]) / 2).tolist()
    for source, shares in summary.distributions[metric].items():
        fig.add_bar(name=source, x=centers, y=shares, hovertemplate="%{y:.2%}")
    fig.update_yaxes(tickformat=".0%")
    fig.update_xaxes(range=[0, limit])
    return fig
