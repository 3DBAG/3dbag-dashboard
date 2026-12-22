"""Published tile archives and individual 3D Tiles payloads."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from dashboard.report import LODS

ARCHIVES = {
    "cityjson": (".city.json.gz",),
    "obj": ("-obj.zip", ".obj.zip"),
    "gpkg": (".gpkg.gz",),
    "ifc": ("-ifc.zip", ".ifc.zip"),
}
LABELS = {
    "cityjson": "CityJSON (.gz)",
    "obj": "OBJ (.zip)",
    "gpkg": "GeoPackage (.gz)",
    "ifc": "IFC (.zip)",
    **{f"glb_lod{lod.replace('.', '')}": f"GLB LoD {lod}" for lod in LODS},
}


def file_format(path: str) -> str | None:
    if path == "3dbag_nl.gpkg.zip":
        return "national_gpkg"
    if path.startswith("tiles/"):
        for key, suffixes in ARCHIVES.items():
            if path.endswith(suffixes):
                return key
    if path.startswith("cesium3dtiles/") and path.endswith(".glb"):
        key = "glb_" + path.split("/", 2)[1]
        if key in LABELS:
            return key
    return None


def inventory_path(directory: Path) -> Path:
    filtered = directory / "file_sizes.json"
    return filtered if filtered.is_file() else directory / "_release.json"


def read_inventory(path: Path) -> pd.DataFrame:
    """Keep only the file sizes needed by the dashboard, discarding digests."""
    inventory = json.loads(path.read_bytes())
    frame = pd.DataFrame(
        [
            (name, key, entry["size"])
            for name, entry in inventory["files"].items()
            if (key := file_format(name)) is not None
        ],
        columns=["path", "format", "size_bytes"],
    )
    frame.attrs["release"] = inventory["release"]
    return frame


@dataclass(frozen=True)
class FileSizes:
    label: str
    count: int
    total: int
    minimum: int
    q1: float
    median: float
    q3: float
    p95: float
    p99: float
    maximum: int

    def statistics(self) -> tuple[float, ...]:
        return (
            self.minimum,
            self.q1,
            self.median,
            self.q3,
            self.p95,
            self.p99,
            self.maximum,
            self.total,
        )


def _edition_key(value: str) -> str:
    # Older publications used compact dates in the release directory.
    return re.sub(r"^v(\d{4})\.(\d{2})\.(\d{2})$", r"v\1\2\3", value)


def summarize_sizes(
    directory: Path, edition: str
) -> tuple[list[FileSizes], int | None]:
    source = inventory_path(directory)
    cache = directory / "file_sizes.parquet"
    if cache.is_file() and (
        not source.is_file() or cache.stat().st_mtime_ns >= source.stat().st_mtime_ns
    ):
        frame = pd.read_parquet(cache)
    elif source.is_file():
        frame = read_inventory(source)
    else:
        return [], None
    if _edition_key(frame.attrs.get("release", edition)) != _edition_key(edition):
        raise ValueError("File size inventory belongs to a different edition")
    if frame.empty:
        return [], None
    sizes = frame["size_bytes"]
    if (
        frame["path"].duplicated().any()
        or not pd.api.types.is_integer_dtype(sizes)
        or sizes.isna().any()
        or (sizes < 0).any()
    ):
        raise ValueError("Expected one non-negative integer byte count per file")
    national = sizes[frame["format"] == "national_gpkg"]
    rows = []
    for key, label in LABELS.items():
        values = sizes[frame["format"] == key]
        if values.empty:
            continue
        rows.append(
            FileSizes(
                label,
                len(values),
                int(values.sum()),
                int(values.min()),
                *values.quantile([0.25, 0.5, 0.75, 0.95, 0.99]).tolist(),
                int(values.max()),
            )
        )
    return rows, int(national.item()) if not national.empty else None


def size_chart(rows: list[FileSizes]) -> go.Figure:
    """Send only the precomputed five-number summaries to Plotly."""
    fig = go.Figure(
        go.Box(
            orientation="h",
            y=[row.label for row in rows],
            lowerfence=[row.minimum for row in rows],
            q1=[row.q1 for row in rows],
            median=[row.median for row in rows],
            q3=[row.q3 for row in rows],
            upperfence=[row.maximum for row in rows],
            boxpoints=False,
            showlegend=False,
            name="",
        )
    )
    fig.update_layout(margin_t=32)
    fig.update_yaxes(autorange="reversed", automargin=True)
    fig.update_xaxes(
        type="log" if all(row.minimum > 0 for row in rows) else "linear",
        tickformat="~s",
        ticksuffix="B",
        automargin=True,
    )
    return fig


def format_size(size: float) -> str:
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if size < 1000 or unit == "TB":
            break
        size /= 1000
    return f"{size:.2f}".rstrip("0").rstrip(".") + f" {unit}"
