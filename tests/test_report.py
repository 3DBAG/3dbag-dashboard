import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from convert_to_parquet import convert
from dashboard.report import (
    attribute_errors,
    buildings,
    distribution,
    incomplete_lods,
    parse_field,
    percentage,
    read_table,
)


class ReportTests(unittest.TestCase):
    def test_building_parts_contribute_geometry_once(self):
        frame = pd.DataFrame(
            {
                "id": ["a", "a-0", "a-1", "b"],
                "identificatie": ["a", "a", "a", "b"],
                "lod_12": [0, 0, 0, 0],
                "lod_13": [0, 0, 0, 0],
                "lod_22": [0, 1, 1, 0],
                "b3_nodata_fractie_ahn6": [0, 0, 0, 1],
            }
        )
        result = buildings(frame)
        self.assertEqual(result.modeled.to_dict(), {"a": True, "b": False})
        trace = distribution(result, "nodata_fractie", 1, 2).data[0]
        self.assertEqual(trace.name, "AHN6")
        self.assertEqual(list(trace.y), [0.5, 0.5])

    def test_lod_encoding(self):
        self.assertFalse(incomplete_lods('["2.2", "0", "1.3", "1.2"]'))
        self.assertFalse(incomplete_lods("['0', '1.2', '1.3', '2.2']"))
        self.assertTrue(incomplete_lods('["0"]'))
        with self.assertRaises(ValueError):
            parse_field("list()")

    def test_attribute_errors(self):
        frame = pd.DataFrame(
            {
                "cj_attributes_with_errors": ["{}", None],
                "ifc_attributes_with_errors": [
                    '{"height": [2]}',
                    "{'height': [2, 99]}",
                ],
            }
        )
        self.assertEqual(
            attribute_errors(frame),
            [
                ["IFC", "height", 2, "Missing building attribute"],
                ["IFC", "height", 99, "Unknown"],
            ],
        )
        self.assertEqual(attribute_errors(frame.iloc[:0]), [])
        self.assertEqual(percentage(0, 0), "—")

    def test_cache_freshness(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in ("reconstructed_features", "validate_compressed_files"):
                (directory / f"{name}.csv").write_text("value\n1\n", encoding="utf-8")
            convert(directory)
            name = "reconstructed_features"
            csv = directory / f"{name}.csv"
            csv.unlink()
            self.assertEqual(read_table(directory, name).value.tolist(), [1])
            csv.write_text("value\n2\n", encoding="utf-8")
            os.utime(directory / f"{name}.parquet", (1, 1))
            self.assertEqual(read_table(directory, name).value.tolist(), [2])
