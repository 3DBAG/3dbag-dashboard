"""Build optional Parquet caches from release CSV files and the size inventory."""

import argparse
from pathlib import Path

import pandas as pd

from dashboard.file_sizes import inventory_path, read_inventory


def convert(directory: Path) -> None:
    for name in ("reconstructed_features", "validate_compressed_files"):
        source = directory / f"{name}.csv"
        target = directory / f"{name}.parquet"
        if source.is_file() or not target.is_file():
            frame = pd.read_csv(source, low_memory=False)
            frame.to_parquet(target, index=False)
    inventory = inventory_path(directory)
    if inventory.is_file():
        read_inventory(inventory).to_parquet(
            directory / "file_sizes.parquet", index=False
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("data"))
    convert(parser.parse_args().directory)
