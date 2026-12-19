"""Read release files and compute statistics within each file's coverage."""

import ast
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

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


def read_table(directory: Path, name: str) -> pd.DataFrame:
    csv = directory / f"{name}.csv"
    parquet = directory / f"{name}.parquet"
    if parquet.is_file() and (
        not csv.is_file() or parquet.stat().st_mtime_ns >= csv.stat().st_mtime_ns
    ):
        return pd.read_parquet(parquet)
    return pd.read_csv(csv, low_memory=False)


def read_metadata(directory: Path) -> dict:
    return json.loads((directory / "metadata.json").read_text(encoding="utf-8"))


def buildings(features: pd.DataFrame) -> pd.DataFrame:
    # Parent and part rows share a BAG identifier. A footprint alone is not a 3D model.
    lods = [f"lod_{lod.replace('.', '')}" for lod in LODS]
    flags = [c for c in ["has_geometry", "lod_0", *lods] if c in features]
    coverage = (
        features[flags].astype("Int8").groupby(features["identificatie"]).max().eq(1)
    )
    parents = features.loc[features["id"] == features["identificatie"]]
    parents = parents.set_index("identificatie")
    if not parents.index.is_unique:
        raise ValueError("Multiple parent rows for the same BAG identifier")
    result = parents.drop(columns=flags).reindex(coverage.index).join(coverage)
    result["modeled"] = coverage[lods].any(axis=1)
    return result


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
    rows = []
    for key in ("cj", "obj"):
        totals = validation.filter(regex=f"^{key}_nr_").sum()
        for level in ("Building", *LODS):
            suffix = (
                "building"
                if level == "Building"
                else f"buildingpart_lod{level.replace('.', '')}"
            )
            invalid = int(totals[f"{key}_nr_invalid_{suffix}"])
            total = int(totals[f"{key}_nr_{suffix.split('_')[0]}"])
            mismatch = "—"
            if key == "cj" and level != "Building":
                count = int(
                    totals[f"cj_nr_mismatch_errors_lod{level.replace('.', '')}"]
                )
                mismatch = (
                    f"{count:,} ({percentage(count, invalid)})"
                    if invalid
                    else f"{count:,}"
                )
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
    for level in LODS:
        column = f"{key}_errors_lod{level.replace('.', '')}"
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


def distribution(
    frame: pd.DataFrame, metric: str, limit: float, bins: int
) -> go.Figure:
    """Pre-bin each AHN series so the browser never receives individual buildings."""
    fig = go.Figure()
    prefix = f"b3_{metric}_"
    for column in sorted(frame.filter(regex=f"^{prefix}ahn[0-9]+$")):
        values = frame[column].dropna()
        if values.empty:
            continue
        counts, edges = np.histogram(values, bins=bins, range=(0, limit))
        fig.add_bar(
            name=column.removeprefix(prefix).upper(),
            x=((edges[1:] + edges[:-1]) / 2).tolist(),
            y=(counts / len(values)).tolist(),
            hovertemplate="%{y:.2%}",
        )
    fig.update_yaxes(tickformat=".0%")
    fig.update_xaxes(range=[0, limit])
    return fig
