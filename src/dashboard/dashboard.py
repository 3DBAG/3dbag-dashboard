"""3DBAG release quality dashboard."""

from collections import Counter
from pathlib import Path

import dash_bootstrap_components as dbc
import pandas as pd
import plotly.graph_objects as go
from dash import Dash, dcc, html

from dashboard.file_sizes import format_size, size_chart, summarize_sizes
from dashboard.reconstruction import Flags, summarize
from dashboard.report import (
    ERROR_NAMES,
    FORMATS,
    attribute_counts,
    attribute_errors,
    data_directory,
    distribution,
    error_chart,
    geometry_rows,
    incomplete_lods,
    percentage,
    read_metadata,
    read_table,
    table_path,
)

CHART_COLORS = ["#2d5fc1", "#24a1c8", "#2c3e50", "#b4dde6", "#4f7de6"]
AHN_COLORS = dict(
    zip(("AHN6", "AHN5", "AHN4", "AHN3", "AHN2"), CHART_COLORS, strict=True)
)


def table(headers: list[str], rows: list) -> dbc.Table:
    return dbc.Table(
        [
            html.Thead(html.Tr([html.Th(label, scope="col") for label in headers])),
            html.Tbody([html.Tr([html.Td(value) for value in row]) for row in rows]),
        ],
        responsive=True,
        hover=True,
        class_name="align-middle",
    )


def chart(title: str, fig: go.Figure) -> dbc.Card:
    for trace in fig.select_traces("bar"):
        if trace.name in AHN_COLORS:
            trace.marker.color = AHN_COLORS[trace.name]
    fig.update_layout(
        template="plotly_white",
        colorway=CHART_COLORS,
        margin={"l": 45, "r": 18, "t": fig.layout.margin.t or 10, "b": 35},
        legend={"orientation": "h", "y": -0.2},
        font={"family": "Inter, sans-serif", "color": "#4a4a4a", "size": 13},
        hoverlabel={"bgcolor": "#2c3e50", "font_color": "white"},
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return dbc.Card(
        dbc.CardBody(
            [
                html.H3(title, className="h5 mb-2"),
                # Responsive Plotly figures derive their height from the graph container.
                dcc.Graph(
                    figure=fig,
                    responsive=True,
                    style={"height": "340px"},
                    config={"displaylogo": False},
                ),
            ]
        ),
        class_name="h-100",
    )


def chart_row(cards: list[dbc.Card]) -> dbc.Row:
    return dbc.Row(
        [dbc.Col(card, xs=12, md=6, xl=12 // len(cards)) for card in cards],
        class_name="g-3 mb-4",
    )


def breakdown(counts: Counter[str]) -> go.Figure:
    ranked = counts.most_common()
    labels = [
        str(label).upper()
        if str(label).lower().startswith("ahn")
        else str(label).strip("_").replace("_", " ").capitalize()
        for label, _ in ranked
    ]
    return go.Figure(
        go.Pie(
            labels=labels,
            values=[value for _, value in ranked],
            hole=0.56,
            textinfo="percent",
            marker_colors=[AHN_COLORS.get(label, "#808080") for label in labels]
            if any(label in AHN_COLORS for label in labels)
            else None,
        )
    )


def tile_issues(label: str, ids: pd.Series) -> html.Details:
    return html.Details(
        [
            html.Summary(f"{label} ({len(ids):,})"),
            html.P(", ".join(sorted(ids)), className="tile-ids"),
        ]
    )


def flag_table(flags: Flags, labels: dict, heading: str, positive: str):
    rows = []
    for column, label in labels.items():
        if column in flags:
            reported = flags[column].total()
            count = flags[column][True]
            rows.append(
                [
                    label,
                    f"{reported:,}",
                    f"{count:,}",
                    percentage(count, reported),
                ]
            )
    return table([heading, "Reported", positive, "Share"], rows) if rows else None


def attribute_cell(fields: dict):
    if not fields:
        return "—"
    attributes, tiles = attribute_counts(fields)
    summary = f"{attributes} attribute{'s' if attributes != 1 else ''} · {tiles:,} tile{'s' if tiles != 1 else ''}"
    items = []
    for (field, layer), affected in sorted(
        fields.items(), key=lambda item: (item[0][0], item[0][1] or "")
    ):
        label = f"{layer}.{field}" if layer else field
        reports = ", ".join(
            f"{tile} ({count:,} values)" if count is not None else str(tile)
            for tile, count in sorted(affected.items())
        )
        items.append(
            html.Details(
                [
                    html.Summary(f"{label} ({len(affected):,})"),
                    html.P(reports, className="tile-ids"),
                ]
            )
        )
    return html.Details([html.Summary(summary), *items], className="attribute-cell")


def attribute_table(validation: pd.DataFrame):
    groups = attribute_errors(validation)
    if not groups:
        return html.P("No attribute errors reported.")
    formats = [
        name
        for key, name in FORMATS.items()
        if f"{key}_attributes_with_errors" in validation
        or f"{key}_value_errors" in validation
    ]
    codes = {label: code for code, label in ERROR_NAMES.items()}
    rows = []
    for error, by_format in sorted(groups.items()):
        label = f"{error} ({codes[error]})" if error in codes else error
        rows.append(
            [label, *[attribute_cell(by_format.get(name, {})) for name in formats]]
        )
    return html.Div(
        [
            html.P(
                "Each cell counts distinct attributes and tiles. Expand a cell to see fields and affected tile counts, then a field to see tile IDs and reported value counts. A dash means no errors reported."
            ),
            table(["Failure type (code)", *formats], rows),
        ]
    )


def outputs(validation: pd.DataFrame, index: pd.DataFrame | None) -> list:
    rows, issues = [], []
    ids = validation["tile_id"]
    for key, name in FORMATS.items():
        if f"{key}_nr_building" not in validation:
            continue
        total = int(validation[f"{key}_nr_building"].sum())
        parts = int(validation[f"{key}_nr_buildingpart"].sum())
        indexed = "—"
        if index is not None:
            available = f"has_{'cityjson' if key == 'cj' else key}"
            if available in index:
                indexed = f"{index[available].eq(True).sum():,}"
                missing = index.loc[index[available].eq(False), "tile_id"]
                if not missing.empty:
                    issues.append(tile_issues(f"{name} absent from export", missing))
        status = validation.get(f"{key}_status")
        summary = (
            " · ".join(
                f"{label} ({count:,})"
                for label, count in status.fillna("Unknown").value_counts().items()
            )
            if status is not None
            else "—"
        )
        rows.append([name, indexed, summary, f"{total:,}", f"{parts:,}"])
        for suffix, label in [
            ("status", "invalid status"),
            ("zip_ok", "invalid archive"),
            ("file_ok", "invalid file"),
            ("schema_valid", "invalid schema"),
            ("schema_warnings", "schema warnings"),
            ("values_valid", "invalid values"),
            ("geometry_valid", "invalid geometry"),
        ]:
            column = f"{key}_{suffix}"
            if column in validation:
                target = (
                    "invalid" if suffix == "status" else suffix == "schema_warnings"
                )
                failed = ids[validation[column].eq(target)]
                if not failed.empty:
                    issues.append(tile_issues(f"{name} · {label}", failed))
        if key == "cj":
            missing = ids[
                validation["cj_lod"]
                .dropna()
                .map(incomplete_lods)
                .reindex(ids.index, fill_value=False)
            ]
            if not missing.empty:
                issues.append(tile_issues("CityJSON · incomplete LoDs", missing))

    return [
        html.H2("Output formats", id="outputs"),
        html.P(
            "Indexed availability covers the full export index. Status and building counts cover validated tiles only. Expand a check to see affected tile IDs."
        ),
        table(
            [
                "Format",
                "Available tiles",
                "Validation status",
                "Buildings",
                "Building parts",
            ],
            rows,
        ),
        *issues,
    ]


def file_sizes(directory: Path, edition: str) -> list:
    rows, national = summarize_sizes(directory, edition)
    if not rows and national is None:
        return []
    section = [html.H3("Published file sizes", id="file-sizes")]
    if rows:
        fig = size_chart(rows)
        scale = "logarithmic" if fig.layout.xaxis.type == "log" else "linear"
        headers = [
            "Format",
            "Files",
            "Min",
            "Q1",
            "Median",
            "Q3",
            "P95",
            "P99",
            "Max",
            "Total",
        ]
        values = [
            [row.label, f"{row.count:,}", *map(format_size, row.statistics())]
            for row in rows
        ]
        section.extend(
            [
                html.P(
                    "Each file is a compressed tile archive or a 3D Tiles GLB. "
                    "Boxes show the middle 50% of sizes and the median. "
                    "Whiskers span the full range. P95 and P99 are the 95th and 99th percentiles."
                ),
                html.Div(
                    chart(f"File size by format ({scale} scale)", fig),
                    className="mb-3",
                ),
                html.Div(table(headers, values), className="file-sizes"),
            ]
        )
    if national is not None:
        section.append(
            html.P(f"Nationwide GeoPackage (.zip) · {format_size(national)}")
        )
    return section


def lineage_tables(lineage: dict) -> list:
    software = []
    for item in lineage["software"]:
        url = item.get("repository") or ""
        name = (
            html.A(item["name"], href=url)
            if url.startswith(("https://", "http://"))
            else item["name"]
        )
        software.append(
            [
                name,
                item.get("description"),
                html.Code((item.get("version") or "—").strip(",")),
            ]
        )
    sources = []
    for item in lineage.get("source", []):
        source = item["source"]
        date = source.get("date")
        website = source.get("website") or ""
        licence = source.get("licence") or ""
        sources.append(
            [
                html.A(source["name"], href=website)
                if website.startswith(("https://", "http://"))
                else source["name"],
                source.get("author"),
                source.get("description"),
                "–".join(map(str, date)) if isinstance(date, list) else date or "—",
                source.get("dateType"),
                html.A("Licence", href=licence)
                if licence.startswith(("https://", "http://"))
                else "—",
            ]
        )
    steps = lineage["processStep"]
    labels = {
        "name": "Process",
        "description": "Description",
        "tileCount": "Tiles",
        "featureCount": "Features",
        "partitionCount": "Partitions",
        "dataVersion": "Data version",
        "dateTime": "Date and time",
        "runId": "Run ID",
    }
    fields = [key for key in labels if any(key in step for step in steps)]
    return [
        html.H2("Release lineage", id="lineage"),
        html.H3("Input processing"),
        table(
            [labels[key] for key in fields],
            [
                [step.get(key) if step.get(key) is not None else "—" for key in fields]
                for step in steps
            ],
        ),
        html.H3("Data sources") if sources else None,
        table(
            ["Source", "Author", "Description", "Date", "Date type", "Terms"], sources
        )
        if sources
        else None,
        html.H3("Software versions"),
        table(["Software", "Description", "Version"], software),
    ]


def layout(directory: Path) -> html.Main:
    metadata = read_metadata(directory)
    info = metadata["identificationInfo"]
    citation = info["citation"]
    edition = citation["edition"]
    contact = info.get("pointOfContact", {}).get("contactInfo", {})
    references = [
        item["referenceSystemIdentifier"]
        for item in metadata.get("referenceSystemInfo", [])
    ]
    terms = [
        item
        for constraint in info.get("resourceConstraints", [])
        for item in constraint.get("otherConstraints", [])
    ]
    summary = summarize(table_path(directory, "reconstructed_features"))
    validation = read_table(directory, "validate_compressed_files")
    geometry = geometry_rows(validation)
    index = (
        read_table(directory, "export_index")
        if any(
            (directory / f"export_index.{ext}").is_file() for ext in ("csv", "parquet")
        )
        else None
    )
    tiles = (
        validation["tile_id"].nunique()
        if index is None
        else len(set(validation["tile_id"]) & set(index["tile_id"]))
    )
    coverage = (
        f"{tiles:,}" if index is None else f"{tiles:,} / {index['tile_id'].nunique():,}"
    )
    metrics = [
        ("Buildings in input file", f"{summary.total:,}"),
        ("With 3D geometry", f"{summary.modeled:,}"),
        ("3D coverage", percentage(summary.modeled, summary.total)),
        ("Validated tiles", coverage),
    ]
    invalid_2d = (
        validation["gpkg_nr_invalid_2d_geom"].sum()
        if "gpkg_nr_invalid_2d_geom" in validation
        else 0
    )
    status = []
    if statuses := summary.categories.get("reconstruction_status"):
        status = [
            html.P(
                "Recorded status · "
                + " · ".join(
                    f"{key} ({value:,})" for key, value in statuses.most_common()
                )
            )
        ]
    return html.Main(
        [
            html.Header(
                [
                    html.H1(
                        [
                            html.Span("3DBAG", className="brand"),
                            " Reconstruction quality",
                        ]
                    ),
                    html.Span(f"3DBAG version {edition}", className="edition"),
                    html.Nav(
                        [
                            html.A(title, href=f"#{anchor}")
                            for anchor, title in [
                                ("cloud", "Point clouds"),
                                ("outputs", "Output formats"),
                                ("geometry", "Geometric errors"),
                                ("lineage", "Release lineage"),
                            ]
                        ],
                        **{"aria-label": "Dashboard sections"},
                    ),
                ]
            ),
            html.Details(
                [
                    html.Summary("Release information"),
                    html.P(info.get("abstract")),
                    table(
                        ["Property", "Value"],
                        [
                            [key, value]
                            for key, value in [
                                ("Creation date", citation.get("date")),
                                ("Identifier", citation.get("identifier")),
                                ("Reference system", ", ".join(references)),
                                (
                                    "Contact",
                                    contact.get("address", {}).get(
                                        "electronicMailAddress"
                                    ),
                                ),
                            ]
                            if value
                        ],
                    ),
                    *[
                        html.P(html.A(item.get("text"), href=item["href"]))
                        for item in terms
                        if item.get("href", "").startswith(("https://", "http://"))
                    ],
                ]
            ),
            dbc.Row(
                [
                    dbc.Col(
                        dbc.Card(
                            dbc.CardBody([html.Span(label), html.Strong(value)]),
                            class_name="h-100",
                        ),
                        xs=12,
                        sm=6,
                        lg=3,
                    )
                    for label, value in metrics
                ],
                class_name="metrics g-3 mb-4 mt-1",
            ),
            html.P(
                f"{summary.total - summary.modeled:,} buildings have no LoD 1.2, 1.3 or 2.2 geometry. Building counts use unique BAG identifiers."
            ),
            *status,
            flag_table(
                summary.flags,
                {
                    "has_geometry": "Any geometry (reported flag)",
                    "lod_0": "LoD 0",
                    "any_3d": "Any 3D geometry",
                    "lod_12": "LoD 1.2",
                    "lod_13": "LoD 1.3",
                    "lod_22": "LoD 2.2",
                },
                "Geometry",
                "Buildings with this geometry",
            ),
            html.P(
                "The reconstruction file, validation results and release metadata may cover different subsets. Unchecked tiles are excluded from validation totals."
            ),
            html.H2("Point clouds", id="cloud"),
            chart_row(
                [
                    chart(
                        "Selected source", breakdown(summary.categories["b3_pw_bron"])
                    ),
                    chart(
                        "Selection reason",
                        breakdown(summary.categories["b3_pw_selectie_reden"]),
                    ),
                ],
            ),
            html.P(
                "Each bar shows the share of buildings with a measured value for that AHN edition. Radius and density charts show a limited range."
            ),
            chart_row(
                [
                    chart("No-data fraction", distribution(summary, "nodata_fractie")),
                    chart(
                        "No-data radius (m)",
                        distribution(summary, "nodata_radius"),
                    ),
                    chart(
                        "Point density (points/m²)",
                        distribution(summary, "puntdichtheid"),
                    ),
                ],
            ),
            flag_table(
                summary.flags,
                {
                    column: column.removeprefix("b3_mutatie_")
                    .replace("_", " → ")
                    .upper()
                    for column in summary.flags
                    if column.startswith("b3_mutatie_")
                },
                "AHN comparison",
                "Buildings flagged as changed",
            ),
            *outputs(validation, index),
            *file_sizes(directory, edition),
            html.H3("Attribute errors"),
            attribute_table(validation),
            html.H2("Geometric errors", id="geometry"),
            html.P(
                "The Building row covers buildings with 3D geometry. In CityJSON, "
                "a footprint error can also make the whole building invalid. "
                "Each LoD row counts only geometries present at that level. "
                "LoD 0 includes footprints of buildings without 3D geometry."
            ),
            html.P(f"Invalid GeoPackage 2D geometries · {invalid_2d:,}")
            if invalid_2d > 0
            else None,
            table(
                [
                    "Format",
                    "Building or geometry LoD",
                    "Checked",
                    "Invalid",
                    "Invalid share",
                    "Buildings with mismatched error codes",
                ],
                geometry,
            )
            if geometry
            else html.P(
                "This release lacks separate counts for checked geometries. "
                "Regenerate the validation report to show invalid shares."
            ),
            html.P(
                [
                    "Reported ",
                    html.A(
                        "val3dity error codes",
                        href="https://val3dity.readthedocs.io/main/errors.html",
                    ),
                    " per level of detail. Tiles can report multiple codes.",
                ]
            ),
            chart_row(
                [
                    chart(FORMATS[key], error_chart(validation, key))
                    for key in ("cj", "obj")
                ],
            ),
            html.Details(
                [
                    html.Summary("Validation parameters"),
                    table(
                        ["Parameter", "Tolerance", "val3dity default"],
                        [
                            [
                                html.A(
                                    key,
                                    href="https://val3dity.readthedocs.io/main/usage.html#"
                                    + key.replace("_", "-"),
                                ),
                                label,
                                value,
                            ]
                            for key, label, value in [
                                ("planarity_d2p_tol", "Distance to plane", "0.01 m"),
                                ("planarity_n_tol", "Normal deviation", "20°"),
                                ("snap_tol", "Vertex snapping", "0.001 m"),
                                ("overlap_tol", "Overlap", "Disabled (-1)"),
                            ]
                        ],
                    ),
                ]
            ),
            *lineage_tables(metadata["dataQualityInfo"]["lineage"]),
        ]
    )


app = Dash(
    __name__, url_base_pathname="/dashboard/", title="3DBAG · Reconstruction quality"
)
server = app.server
app.layout = layout(data_directory())
