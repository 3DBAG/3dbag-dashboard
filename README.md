# 3DBAG dashboard

Explore reconstruction coverage, point clouds, tile validation and release lineage.

## Prerequisites

Install Python 3.12 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/). Run the commands below from the repository root. The dashboard also needs the release files described below.

## Run locally

Install the locked dependencies and start the development server:

```sh
uv sync --locked
uv run --locked python -m dashboard.wsgi
```

Open [the dashboard](http://127.0.0.1:8050/dashboard/). Stop the server with Ctrl+C. Restart it after changing application code or release data.

To run with Gunicorn on port 8050 on all interfaces instead:

```sh
uv run --locked src/dashboard/run_gunicorn.sh
```

## Release files

Place the following in `./data`, or set `BAG3D_DATA_DIR` to the directory containing them before starting the server:

```sh
export BAG3D_DATA_DIR=/absolute/path/to/release-data
```

- `metadata.json` supplies the release edition, release details, sources, processing steps and software.
- `reconstructed_features.parquet` or `.csv` supplies building and building part rows.
- `validate_compressed_files.parquet` or `.csv` supplies per-tile validation results.
- Optional `export_index.csv` adds the indexed tile count and flags unavailable formats.
- Optional `file_sizes.json`, `_release.json` or `file_sizes.parquet` adds published file sizes under **Output formats**.

Compare geometry coverage by LoD and see how many buildings were flagged as changed between AHN editions. Shares exclude missing flags. The output section lists format availability, validation status and attribute errors. The geometric errors section reports invalid GeoPackage 2D geometries when detected.

The app can read CSV and JSON directly. To speed up startup, run `uv run --locked python convert_to_parquet.py ./data` (substitute your release data directory if needed). This rebuilds Parquet caches for the two CSV files and the optional size inventory. The app prefers a Parquet file when it is at least as recent as its source or when the source is absent.

### Published file sizes

The object-store deployment uses the publication service and dashboard loader in `3dbag-ctl`. They fetch a filtered `file_sizes.json` for the edition selected by the metadata redirect. This works with existing committed releases. No tile downloads are required. Without an inventory the dashboard skips this section.

For local use, put the matching edition's filtered inventory or private `_release.json` in the data directory. Keep the private file out of public download directories. Both JSON inputs have a `release` string and a `files` object keyed by relative path, with a `size` in bytes for each entry. The converter keeps only `path`, `format` and `size_bytes` in `file_sizes.parquet` and stores the edition in the file metadata.

Each tile archive counts once, including ZIP files with multiple members. Individual `.glb` files under `cesium3dtiles/lod12`, `lod13` and `lod22` are grouped by LoD. The nationwide GeoPackage is reported separately. Statistics use stored bytes, decimal units and linearly interpolated percentiles. Whiskers cover the full range. The chart switches to a linear scale if any file is empty.

Each worker builds the Dash layout once. DuckDB scans the reconstruction file twice, grouping geometry flags by BAG identifier and then aggregating point-cloud statistics from parent rows. Only totals, category counts and histogram bins reach Python. DuckDB uses two threads and a 384 MB memory limit per worker. Allow additional memory for the Python process and writable temporary disk space for grouping large editions (`TMPDIR` defaults to the system temporary directory).

The completed layout at `/dashboard/_dash-layout` contains `"3DBAG version <edition>"` for the deployment check. When using the external publication wrapper, each worker still downloads a copy of the input files before loading the app.

3D coverage counts unique BAG identifiers with geometry at LoD 1.2, 1.3 or 2.2 on the building or any part. The recorded reconstruction status appears separately. Point-cloud statistics use parent buildings. Validation totals cover only supplied validation rows. The files can represent different subsets, so subtracting their totals cannot reliably identify missing buildings.

## Development

- Run tests with `uv run --locked python -m unittest discover -s tests -v`. The dashboard integration tests use the configured release directory and are skipped if its `metadata.json` is absent; the remaining required release files must also be present when it is available.
- Open the analysis notebook with `uv run --locked --extra dev jupyter lab dashboard.ipynb`.
- Install all optional GIS, UI component and development packages with `uv sync --locked --all-extras`.
- After dependency changes, regenerate the pip alternative with `uv export --locked --all-extras --no-emit-project --no-hashes --no-annotate -o requirements.txt`.

This software is part of the [3DBAG project](https://github.com/3DBAG).
