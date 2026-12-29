"""图片来源、重复文件名、离线验图和文案回填的独立测试，无需网络。"""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_images as app



def fixture_bytes():
    # 已有测试图，只在内存中读取原始字节。
    import base64
    import re
    root = Path(app.__file__).resolve().parents[1]
    raw = json.loads((root / "fixtures/demo/demo_full.json").read_text("utf8"))
    encoded = re.search(r"base64,([+/0-9A-Za-z=]+)", raw["days"][0]["photos_html"])[1]
    return base64.b64decode(encoded)


class PhotoCredit(unittest.TestCase):
    def setUp(self):
        job = tempfile.TemporaryDirectory()
        self.addCleanup(job.cleanup)
        self.folder = Path(job.name)
        self.blob = fixture_bytes()
        self.trip = self.folder / "trip.json"
        self.plan = self.folder / "plan.json"
        self.write(self.trip, {"meta":{"lang":"en"}, "image_options":{"photo": True},
                              "days":[{"city":"City","photos_html":"original"}], "expenses":[{"price":23}]})

    @staticmethod
    def write(p, data):
        p.write_text(json.dumps(data), encoding="utf8")

    def fetch(self, title="File:河岸.jpg", blob=None):
        info = {"url":"https://upload.wikimedia.org/test.jpg", "mime":"image/jpeg",
                "descriptionurl":"https://commons.wikimedia.org/wiki/File:Example.jpg",
                "extmetadata":{"LicenseShortName":{"value":"CC BY 2.0"},
                               "LicenseUrl":{"value":"https://creativecommons.org/licenses/by/2.0/"},
                               "Artist":{"value":"A &amp; B"}}}
        reply = {"query":{"pages":{"20":{"title":title,"imageinfo":[info]}}}}
        args = SimpleNamespace(title=title, note="note", out=str(self.folder))
        with patch.object(app, "_api", return_value=reply), \
             patch.object(app.urllib.request,"urlopen",return_value=io.BytesIO(self.blob if blob is None else blob)), \
             redirect_stdout(io.StringIO()):
            app.cmd_fetch(args)

    def embed(self, rows):
        self.write(self.plan, {"1": rows})
        args = SimpleNamespace(plan=str(self.plan),out=str(self.folder),data=str(self.trip))
        with redirect_stdout(io.StringIO()):
            app.cmd_embed(args)
        obj = json.loads(self.trip.read_text("utf8"))
        self.assertEqual(obj["expenses"], [{"price":23}])
        return obj["days"][0]["photos_html"]

    def locals(self):
        paths = ["morning.jpg","lake.jpg"]
        for n in paths:
            (self.folder / n).write_bytes(self.blob)
        return [{"file":n,"cap":'A "quiet" <shore> & view',"artist":"Host","license":"Own work"} for n in paths]

    def test_local_not_given_false_credit(self):
        html = self.embed(self.locals())
        self.assertNotIn("Wikimedia Commons", html)
        self.assertIn("Host", html)

    def test_caption_quoting(self):
        html = self.embed(self.locals())
        self.assertNotIn("<shore>",html)
        self.assertIn("&quot;quiet&quot;", html)

    def test_unicode_names(self):
        self.fetch()
        self.fetch("File:湖心.jpg")
        m = app._load_manifest(str(self.folder))
        self.assertEqual(len({i["file"] for i in m}), 2)

    def test_corrupt_download_rejected(self):
        with self.assertRaises(SystemExit):
            self.fetch(blob=b"broken")
        self.assertFalse((self.folder / "manifest.json").exists())

    def test_wrong_snapshot_rejected(self):
        self.fetch()
        rows = app._load_manifest(str(self.folder))
        rows[0]["sha256_16"] = "0" * 16
        self.write(self.folder / "manifest.json", rows)
        original = self.trip.read_bytes()
        with self.assertRaises(SystemExit):
            self.embed([{"file":rows[0]["file"]}]*2)
        self.assertEqual(original, self.trip.read_bytes())

    def test_commons_attribution(self):
        self.fetch()
        rows = app._load_manifest(str(self.folder))
        html = self.embed([{"file":rows[0]["file"]}]*2)
        self.assertIn("https://commons.wikimedia.org/wiki/File:",html)
        self.assertIn("https://creativecommons.org/licenses/by/2.0/",html)
        self.assertIn("A &amp; B",html)
        self.assertNotIn("&amp;amp;",html)

    def test_incomplete_credit_stays_pending(self):
        rows = self.locals()
        rows[0].pop("license")
        with self.assertRaises(SystemExit):
            self.embed(rows)

    def test_photo_off_rejected(self):
        obj = json.loads(self.trip.read_text("utf8"))
        obj["image_options"]["photo"] = False
        self.write(self.trip,obj)
        with self.assertRaises(SystemExit):
            self.embed(self.locals())

    def test_legacy_manifest(self):
        rows = self.locals()
        old = {"file": rows[0]["file"],"artist":"Sample","license":"CC BY 2.0",
               "title":"File:Lake A.jpg","sha256_16":hashlib.sha256(self.blob).hexdigest()[:16]}
        self.write(self.folder / "manifest.json",[old])
        html = self.embed(rows)
        self.assertEqual(html.count("Wikimedia Commons"),1)
        self.assertIn("File:Lake_A.jpg",html)

    def test_bad_links_blocked(self):
        rows = self.locals()
        rows[0].update(source_url="file:///dummy")
        with self.assertRaises(SystemExit):
            self.embed(rows)

    def test_chinese_language(self):
        obj = json.loads(self.trip.read_text("utf8"))
        obj["meta"]["lang"]="zh"
        self.write(self.trip,obj)
        html=self.embed(self.locals())
        self.assertIn("图：",html)


if __name__ == "__main__":
    unittest.main(verbosity=2)
