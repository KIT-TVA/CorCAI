import tempfile
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from orchestrator.prover import includes_for


class ProjectResourcesTest(unittest.TestCase):
    def setUp(self):
        self.objects = {"demo/files/include/nested/model.key": b"// Project rules",
                        "demo/files/include/readme.txt": b"Unused",
                        "other/files/include/other.key": b"Another project"}
        objects = self.objects

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                uri = urlsplit(self.path)
                query = parse_qs(uri.query)
                if "list-type" in query:
                    listing = ElementTree.Element("ListBucketResult", xmlns="http://s3.amazonaws.com/doc/2006-03-01/")
                    ElementTree.SubElement(listing, "IsTruncated").text = "false"
                    for key in objects:
                        if key.startswith(query["prefix"][0]):
                            entry = ElementTree.SubElement(listing, "Contents")
                            ElementTree.SubElement(entry, "Key").text = key
                    body = ElementTree.tostring(listing)
                else:
                    body = objects[uri.path.removeprefix("/bucket/")]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.settings = dict(user="test", secret="test", region="eu-west-1", bucket="bucket",
                             endpoint=f"http://127.0.0.1:{server.server_port}")

    def test_project_includes_retain_relative_layout_and_java_sources_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = includes_for("demo", root, self.settings)
            self.assertEqual([root / "include/nested/model.key"], files)
            self.assertEqual(b"// Project rules", files[0].read_bytes())
        self.objects["demo/files/javaSrc/Example.java"] = b"class Example {}"
        with tempfile.TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, "Java sources"):
            includes_for("demo", Path(directory), self.settings)
