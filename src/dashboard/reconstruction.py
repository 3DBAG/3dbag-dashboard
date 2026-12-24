"""Reduce release features to dashboard counts without materializing buildings."""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import numpy as np

GEOMETRY = ("has_geometry", "lod_0", "lod_12", "lod_13", "lod_22")
CATEGORIES = ("reconstruction_status", "b3_pw_bron", "b3_pw_selectie_reden")
# Upper limit and number of bins for each chart.
DISTRIBUTIONS = {
    "nodata_fractie": (1, 20),
    "nodata_radius": (5, 50),
    "puntdichtheid": (100, 20),
}

type Flags = dict[str, Counter[bool]]
type Categories = dict[str, Counter[str]]
type Distributions = dict[str, dict[str, list[float]]]


@dataclass
class Reconstruction:
    total: int
    modeled: int
    flags: Flags
    categories: Categories
    distributions: Distributions


def _coverage(
    db: duckdb.DuckDBPyConnection, columns: list[str]
) -> tuple[int, int, Flags]:
    # Group across the entire file. A part can be far from its parent, even in
    # a different row group. bool_or leaves an entirely unreported flag NULL.
    flags = [name for name in GEOMETRY if name in columns]
    per_building = ", ".join(f"bool_or({name}::BOOLEAN) AS {name}" for name in flags)
    counts = ", ".join(f"histogram({name})" for name in flags)
    row = db.execute(f"""
        WITH buildings AS (
            SELECT identificatie, count(*) FILTER (id = identificatie) AS parents,
                   {per_building}
            FROM features
            WHERE identificatie IS NOT NULL
            GROUP BY identificatie
        )
        SELECT count(*), histogram(lod_12 OR lod_13 OR lod_22),
               count(*) FILTER (parents > 1), {counts}
        FROM buildings
    """).fetchall()[0]
    total, coverage, duplicates, *values = row
    modeled = Counter(coverage)
    if duplicates:
        raise ValueError("Multiple parent rows for the same BAG identifier")
    return (
        total,
        modeled[True],
        {name: Counter(value) for name, value in zip(flags, values, strict=True)}
        | {"any_3d": modeled},
    )


def _bin_bounds(metric: str) -> list[float]:
    # DuckDB includes the upper bound. Shift every edge except the final one
    # down one float to match NumPy's [left, right) and closed last bin.
    limit, bins = DISTRIBUTIONS[metric]
    edges = np.linspace(0, limit, bins + 1)
    edges[:-1] = np.nextafter(edges[:-1], -np.inf)
    return edges.tolist()


def _parent_metrics(
    db: duckdb.DuckDBPyConnection, columns: list[str], total: int
) -> tuple[Flags, Categories, Distributions]:
    categories = [name for name in CATEGORIES if name in columns]
    changes = sorted(
        name
        for name in columns
        if re.fullmatch(r"b3_mutatie_ahn[0-9]+_ahn[0-9]+", name)
    )
    # Only fixed or pattern-checked column names enter SQL.
    expressions = {name: f"histogram({name}::VARCHAR)" for name in categories}
    expressions.update({name: f"histogram({name}::BOOLEAN)" for name in changes})
    series = {
        name: (metric, name.rsplit("_", 1)[1].upper())
        for metric in DISTRIBUTIONS
        for name in sorted(columns)
        if re.fullmatch(rf"b3_{metric}_ahn[0-9]+", name)
    }
    bounds = {}
    for name, (metric, _) in series.items():
        if metric not in bounds:
            bounds[metric] = _bin_bounds(metric)
        expressions[name] = (
            f"histogram(nullif({name}::DOUBLE, 'NaN'::DOUBLE), ${metric})"
        )

    distributions: Distributions = {metric: {} for metric in DISTRIBUTIONS}
    if not expressions:
        return {}, {}, distributions
    query = f"SELECT {', '.join(expressions.values())} FROM features WHERE id = identificatie"
    (row,) = db.execute(query, bounds).fetchall()
    counts = dict(zip(expressions, row, strict=True))
    breakdowns = {}
    for name in categories:
        values = Counter(counts[name])
        # Include missing parent rows and parents with a NULL category.
        if missing := total - values.total():
            values["Unknown"] += missing
        breakdowns[name] = values
    flags = {name: Counter(counts[name]) for name in changes}
    for name, (metric, source) in series.items():
        if histogram := counts[name]:
            # Out-of-range measurements count towards the denominator only.
            measured = sum(histogram.values())
            distributions[metric][source] = [
                histogram[edge] / measured for edge in bounds[metric][1:]
            ]
    return flags, breakdowns, distributions


def summarize(path: Path) -> Reconstruction:
    """Scan only geometry and parent metrics, allowing the GROUP BY to spill to disk."""
    with (
        TemporaryDirectory(prefix="3dbag-stats-") as tmp,
        duckdb.connect(
            config={
                "memory_limit": "384MB",
                "threads": 2,
                "preserve_insertion_order": False,
                "temp_directory": tmp,
            }
        ) as db,
    ):
        if path.suffix == ".parquet":
            features = db.read_parquet(str(path))
        else:
            features = db.read_csv(str(path), header=True)
        features.create_view("features")
        total, modeled, geometry = _coverage(db, features.columns)
        changes, categories, distributions = _parent_metrics(
            db, features.columns, total
        )
        return Reconstruction(
            total, modeled, geometry | changes, categories, distributions
        )
