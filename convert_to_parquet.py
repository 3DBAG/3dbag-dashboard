"""Build optional Parquet caches from release CSV files."""

import argparse
from pathlib import Path

import pandas as pd


def convert(directory: Path) -> None:
    for name in ("reconstructed_features", "validate_compressed_files"):
        frame = pd.read_csv(directory / f"{name}.csv", low_memory=False)
        frame.to_parquet(directory / f"{name}.parquet", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path("data"))
    convert(parser.parse_args().directory)
