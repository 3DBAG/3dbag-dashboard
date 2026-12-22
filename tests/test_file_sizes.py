import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from convert_to_parquet import convert
from dashboard.file_sizes import FileSizes, format_size, size_chart, summarize_sizes


class SizeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def inventory(self, name: str, sizes: dict[str, int]) -> None:
        files = {
            path: {"size": size, "sha256": "unused"} for path, size in sizes.items()
        }
        (self.directory / name).write_text(
            json.dumps({"release": "v20261215", "files": files}), encoding="utf-8"
        )

    def test_published_formats_and_payloads(self):
        self.inventory(
            "file_sizes.json",
            {
                "tiles/1/2/3/1-2-3.city.json.gz": 200,
                "tiles/1/2/3/1-2-3-obj.zip": 310,
                "tiles/1/2/3/1-2-3.gpkg.gz": 420,
                "tiles/1/2/3/1-2-3-ifc.zip": 540,
                "cesium3dtiles/lod12/tiles/a.glb": 12,
                "cesium3dtiles/lod13/tiles/a.glb": 13,
                **{f"cesium3dtiles/lod22/tiles/{n}.glb": n * 100 for n in range(1, 6)},
                "cesium3dtiles/lod22/tileset.json": 1,
                "debug/a.glb": 2,
                "tiles/1/2/3/1-2-3-lod22.obj": 3,
                "3dbag_nl.gpkg.zip": 9_100_000_000,
            },
        )
        rows, national = summarize_sizes(self.directory, "v2026.12.15")
        self.assertEqual(format_size(national), "9.1 GB")
        self.assertEqual(
            [(r.label, r.total) for r in rows],
            [
                ("CityJSON (.gz)", 200),
                ("OBJ (.zip)", 310),
                ("GeoPackage (.gz)", 420),
                ("IFC (.zip)", 540),
                ("GLB LoD 1.2", 12),
                ("GLB LoD 1.3", 13),
                ("GLB LoD 2.2", 1500),
            ],
        )
        self.assertEqual(
            rows[-1],
            FileSizes("GLB LoD 2.2", 5, 1500, 100, 200, 300, 400, 480, 496, 500),
        )
        self.assertEqual(rows[0].statistics(), (200,) * 8)
        fig = size_chart(rows)
        self.assertEqual(fig.layout.xaxis.type, "log")
        box = fig.data[0]
        self.assertEqual(box.orientation, "h")
        self.assertIsNone(box.x)
        for field, value in zip(
            ("lowerfence", "q1", "median", "q3", "upperfence"),
            (100, 200, 300, 400, 500),
            strict=True,
        ):
            self.assertEqual(box[field][-1], value)

    def test_marker_cache_and_edition(self):
        self.inventory("_release.json", {"tiles/a.obj.zip": 1200, "metadata.json": 77})
        expected = summarize_sizes(self.directory, "v20261215")
        for name in ("reconstructed_features", "validate_compressed_files"):
            pd.DataFrame({"value": [1]}).to_parquet(self.directory / f"{name}.parquet")
        convert(self.directory)
        cache = self.directory / "file_sizes.parquet"
        self.assertEqual(
            pd.read_parquet(cache).to_dict("records"),
            [{"path": "tiles/a.obj.zip", "format": "obj", "size_bytes": 1200}],
        )
        (self.directory / "_release.json").unlink()
        self.assertEqual(summarize_sizes(self.directory, "v20261215"), expected)
        with self.assertRaisesRegex(ValueError, "different edition"):
            summarize_sizes(self.directory, "v20261216")
        os.utime(cache, (1, 1))
        self.inventory("_release.json", {"tiles/a.obj.zip": 0})
        rows, national = summarize_sizes(self.directory, "v20261215")
        self.assertIsNone(national)
        self.assertEqual(rows[0].total, 0)
        self.assertEqual(size_chart(rows).layout.xaxis.type, "linear")

    def test_missing_empty_and_invalid(self):
        self.assertEqual(summarize_sizes(self.directory, "v20261215"), ([], None))
        self.inventory("file_sizes.json", {"metadata.json": 15})
        self.assertEqual(summarize_sizes(self.directory, "v20261215"), ([], None))
        self.inventory("file_sizes.json", {"tiles/file-ifc.zip": -1})
        with self.assertRaisesRegex(ValueError, "non-negative"):
            summarize_sizes(self.directory, "v20261215")
