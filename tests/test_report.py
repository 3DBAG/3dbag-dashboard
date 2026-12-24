import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from convert_to_parquet import convert
from dashboard.reconstruction import summarize
from dashboard.report import (
    attribute_counts,
    attribute_errors,
    distribution,
    error_chart,
    geometry_rows,
    incomplete_lods,
    parse_field,
    percentage,
    read_table,
    table_path,
)


class ReportTests(unittest.TestCase):
    def test_geometry_rows_use_only_checked_geometries(self):
        validation = pd.DataFrame(
            {
                "cj_nr_checked_footprint": [2, 3],
                "cj_nr_invalid_footprint": [1, 0],
                "cj_errors_lod0": ["[104]", "[]"],
                "cj_nr_buildingpart": [10, 4],
                "cj_nr_checked_buildingpart_lod12": [2, 1],
                "cj_nr_invalid_buildingpart_lod12": [1, 0],
                "cj_nr_mismatch_errors_lod12": [0, 0],
                "obj_nr_checked_buildingpart_lod22": [0, None],
                "obj_nr_invalid_buildingpart_lod22": [0, None],
            }
        )
        self.assertEqual(
            geometry_rows(validation),
            [
                ["CityJSON", "0 (footprint)", "5", "1", "20.00%", "—"],
                ["CityJSON", "1.2", "3", "1", "33.33%", "0"],
                ["OBJ", "2.2", "0", "0", "—", "—"],
            ],
        )
        trace = error_chart(validation, "cj").data[0]
        self.assertEqual((trace.name, list(trace.x)), ("LoD 0", ["104"]))
        self.assertEqual(geometry_rows(validation[["cj_nr_buildingpart"]]), [])

    def test_building_parts_contribute_geometry_once(self):
        frame = pd.DataFrame(
            {
                "id": ["a", "b", "a-0", "c-0", "a-1"],
                "identificatie": ["a", "b", "a", "c", "a"],
                "lod_12": [0, 0, 1, 0, 0],
                "lod_13": [0, 0, 0, 0, 0],
                "lod_22": [0, 0, 1, 1, 1],
                "b3_nodata_fractie_ahn6": [0, 1, 0, 0, 0],
                "b3_pw_bron": ["ahn6", None, "ahn5", "ahn5", "ahn5"],
                "b3_mutatie_ahn6_ahn7": [True, None, False, False, False],
            }
        )
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            name = "reconstructed_features"
            frame.to_csv(directory / f"{name}.csv", index=False)
            csv = summarize(table_path(directory, name))
            # The parts of a building may occur in multiple row groups.
            frame.to_parquet(directory / f"{name}.parquet", row_group_size=2)
            result = summarize(table_path(directory, name))
        self.assertEqual(result, csv)
        self.assertEqual((result.total, result.modeled), (3, 2))
        self.assertEqual(result.flags["lod_22"], {True: 2, False: 1})
        self.assertEqual(result.flags["b3_mutatie_ahn6_ahn7"], {True: 1})
        self.assertEqual(result.categories["b3_pw_bron"], {"ahn6": 1, "Unknown": 2})
        trace = distribution(result, "nodata_fractie").data[0]
        self.assertEqual(trace.name, "AHN6")
        self.assertEqual(list(trace.y), [0.5] + [0.0] * 18 + [0.5])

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
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "features.parquet"
            frame.to_parquet(path)
            result = summarize(path)
            self.assertEqual(result.flags["has_geometry"], {True: 2})
            self.assertEqual(result.flags["any_3d"], {True: 1, False: 1})
            self.assertEqual(result.flags["lod_0"], {True: 2})
            self.assertEqual(result.flags["lod_12"], {True: 1, False: 1})
            self.assertEqual((result.total, result.modeled), (3, 1))

            pd.concat([frame, frame.iloc[:1]]).to_parquet(path, row_group_size=2)
            with self.assertRaisesRegex(ValueError, "Multiple parent"):
                summarize(path)

    def test_distribution_boundaries_and_denominator(self):
        values = [-1, 0, np.nextafter(0.1, 0), 0.1, 0.3, 1, 2, None]
        ids = [f"building{i}" for i in range(len(values))]
        frame = pd.DataFrame(
            {
                "id": ids,
                "identificatie": ids,
                "lod_12": 0,
                "lod_13": 0,
                "lod_22": 0,
                "b3_nodata_fractie_ahn7": values,
                "b3_nodata_fractie_ahn8": None,
                "b3_nodata_fractie_ahn7_other": "unused",
            }
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "features.parquet"
            frame.to_parquet(path)
            result = summarize(path)
        measured = frame["b3_nodata_fractie_ahn7"].dropna()
        counts, _ = np.histogram(measured, bins=20, range=(0, 1))
        self.assertEqual(
            result.distributions["nodata_fractie"],
            {"AHN7": (counts / len(measured)).tolist()},
        )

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
