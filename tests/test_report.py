import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from convert_to_parquet import convert
from dashboard.report import (
    attribute_counts,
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

    def test_geometry_flags_preserve_missing_and_include_parts(self):
        frame = pd.DataFrame(
            {
                "id": ["a", "a-1", "b", "c"],
                "identificatie": ["a", "a", "b", "c"],
                "has_geometry": [False, True, True, None],
                "lod_0": [0, 1, 1, None],
                "lod_12": [0, 1, 0, None],
                "lod_13": [0, 0, 0, None],
                "lod_22": [0, 0, 0, None],
            }
        )
        result = buildings(frame)
        self.assertTrue(result.loc["a", "has_geometry"])
        self.assertTrue(result.loc["b", "lod_0"])
        self.assertTrue(pd.isna(result.loc["c", "lod_0"]))
        self.assertEqual(result.modeled.tolist(), [True, False, False])

    def test_lod_encoding(self):
        self.assertFalse(incomplete_lods('["2.2", "0", "1.3", "1.2"]'))
        self.assertFalse(incomplete_lods("['0', '1.2', '1.3', '2.2']"))
        self.assertTrue(incomplete_lods('["0"]'))
        with self.assertRaises(ValueError):
            parse_field("list()")

    def test_attribute_errors(self):
        frame = pd.DataFrame(
            {
                "tile_id": ["a", "b"],
                "cj_attributes_with_errors": ["{}", None],
                "ifc_attributes_with_errors": [
                    '{"height": [2]}',
                    "{'height': [2, 99]}",
                ],
            }
        )
        groups = attribute_errors(frame)
        self.assertEqual(
            attribute_counts(groups["Missing building attribute"]["IFC"]), (1, 2)
        )
        self.assertEqual(
            groups["Unknown code 99"]["IFC"][("height", None)], {"b": None}
        )
        self.assertEqual(attribute_errors(frame.iloc[:0]), {})
        self.assertEqual(percentage(0, 0), "—")

    def test_combined_attribute_and_value_errors(self):
        frame = pd.DataFrame(
            {
                "tile_id": ["3/384/896"],
                "cj_attributes_with_errors": ['{"height": [5]}'],
                "gpkg_value_errors": ['{"lod0":{"date":{"INCORRECT_VALUE":6}}}'],
            }
        )
        frame["gpkg_attributes_with_errors"] = [
            '{"semantics.attribute__date":[7], "height":[7]}'
        ]
        groups = attribute_errors(frame)
        self.assertEqual(
            attribute_counts(groups["Incorrect data type"]["CityJSON"]), (1, 1)
        )
        fields = groups["Incorrect value"]["GeoPackage"]
        self.assertEqual(attribute_counts(fields), (2, 1))
        self.assertEqual(fields[("date", "lod0")], {"3/384/896": 6})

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
