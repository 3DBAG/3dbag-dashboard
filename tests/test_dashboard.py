import unittest

from dashboard.report import data_directory, read_metadata


@unittest.skipUnless(
    (data_directory() / "metadata.json").is_file(), "Requires local release files"
)
class DashboardTests(unittest.TestCase):
    def test_release_layout(self):
        from dashboard.wsgi import server

        client = server.test_client()
        for path in (
            "",
            "_dash-dependencies",
            "assets/bootstrap.min.css",
            "assets/typography.css",
        ):
            with client.get("/dashboard/" + path) as response:
                self.assertEqual(response.status_code, 200)
        response = client.get("/dashboard/_dash-layout")
        self.assertEqual(response.status_code, 200)
        edition = read_metadata(data_directory())["identificationInfo"]["citation"][
            "edition"
        ]
        # ctl's verifyEdition looks for the whole quoted string in the layout.
        self.assertIn(f'"3DBAG version {edition}"', response.get_data(as_text=True))
        self.assertIn("CityJSON", response.get_data(as_text=True))

    def test_graph_containers_have_height(self):
        from dash import dcc

        from dashboard.dashboard import app

        def find_graphs(component):
            if isinstance(component, dcc.Graph):
                yield component
            children = getattr(component, "children", [])
            for child in children if isinstance(children, list) else [children]:
                yield from find_graphs(child)

        graphs = list(find_graphs(app.layout))
        self.assertTrue(graphs)
        for graph in graphs:
            self.assertTrue(graph.responsive)
            self.assertRegex(graph.style["height"], r"^[1-9]\d{2,}px$")
