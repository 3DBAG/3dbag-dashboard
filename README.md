# 3DBAG dashboard

Explore reconstruction coverage, point clouds, tile validation and release lineage. The dashboard uses Python 3.12 or newer and uv.

## Run locally

From the repository root, run

```sh
uv sync --locked
uv run --locked python -m dashboard.wsgi
```

Open [the dashboard](http://127.0.0.1:8050/dashboard/). To run Gunicorn on port 8050 on all interfaces, use `uv run --locked src/dashboard/run_gunicorn.sh`.

## Release files

Place the following in `./data` or set `BAG3D_DATA_DIR` to an absolute directory path. Restart the server after changing the data.

- `metadata.json` supplies the release edition, processing steps and software.
- `reconstructed_features.csv` supplies building and building part rows.
- `validate_compressed_files.csv` supplies per-tile validation results.
- Optional `export_index.csv` adds the indexed tile count and flags unavailable formats.

The app can read CSV directly. To speed up startup, run `uv run convert_to_parquet.py ./data`. This replaces the two generated Parquet files. The app prefers a Parquet file when it is at least as recent as its CSV or when the CSV is absent.

3D coverage counts unique BAG identifiers with geometry at LoD 1.2, 1.3 or 2.2 on the building or any part. The recorded reconstruction status appears separately. Point-cloud statistics use parent buildings. Validation totals cover only supplied validation rows. The files can represent different subsets, so subtracting their totals cannot reliably identify missing buildings.

## Development

- Run tests with `uv run --locked python -m unittest discover -s tests -v`. The dashboard integration test uses local release files when present.
- Open the analysis notebook with `uv run --locked --extra dev jupyter lab dashboard.ipynb`.
- Install all optional GIS, UI component and development packages with `uv sync --locked --all-extras`.
- After dependency changes, regenerate the pip alternative with `uv export --locked --all-extras --no-emit-project --no-hashes --no-annotate -o requirements.txt`.

This software is part of the [3DBAG project](https://github.com/3DBAG).
