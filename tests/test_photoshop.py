import json
import shutil
import tempfile
import unittest
from pathlib import Path

from auto_ui.exporter import ExportError, export_psd
from auto_ui.photoshop import finalize_job, prepare_job
from test_exporter import make_fixture


class NativeJobTests(unittest.TestCase):
    def test_native_results_rejoin_same_protocol_and_reject_stale_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            script = prepare_job(output)
            self.assertTrue(script.exists())
            self.assertNotIn("/*AUTO_UI_PLAN*/", script.read_text(encoding="utf-8"))
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            nodes = []
            for node in layout["nodes"]:
                if node["asset"]:
                    shutil.copyfile(output / node["asset"], output / "native-render" / ("img_" + node["id"] + ".png"))
                    nodes.append({"id": node["id"], "rect": node["rect"]})
            job = json.loads((output / "native-render/job.json").read_text(encoding="utf-8"))
            result = {"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": job["jobId"], "nodes": nodes}
            (output / "native-render/result.json").write_text(json.dumps(result), encoding="utf-8")
            report = finalize_job(output)
            self.assertEqual(report["comparison"]["differentPixelFraction"], 0)
            updated = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["renderBackend"], "photoshop")
            self.assertEqual(updated["documentId"], layout["documentId"])
            source.write_bytes(source.read_bytes() + b"changed")
            with self.assertRaises(ExportError):
                finalize_job(output)

    def test_incomplete_native_result_does_not_replace_existing_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            prepare_job(output)
            original = (output / "layout.json").read_bytes()
            layout = json.loads(original)
            job = json.loads((output / "native-render/job.json").read_text(encoding="utf-8"))
            (output / "native-render/result.json").write_text(json.dumps({"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": job["jobId"], "nodes": []}), encoding="utf-8")
            with self.assertRaises(ExportError):
                finalize_job(output)
            self.assertEqual((output / "layout.json").read_bytes(), original)

    def test_new_native_job_rejects_old_complete_result_for_same_psd(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "page.psd", root / "export"
            make_fixture(source)
            export_psd(source, output)
            script = prepare_job(output, automatic=True)
            plan = json.loads(script.read_text(encoding="utf-8").splitlines()[1][len("var plan = "):-1])
            self.assertTrue(plan["quiet"])
            layout = json.loads((output / "layout.json").read_text(encoding="utf-8"))
            nodes = []
            for node in layout["nodes"]:
                if node["asset"]:
                    shutil.copyfile(output / node["asset"], output / "native-render" / ("img_" + node["id"] + ".png"))
                    nodes.append({"id": node["id"], "rect": node["rect"]})
            result = {"documentId": layout["documentId"], "sourceSha256": layout["sourceSha256"], "jobId": plan["jobId"], "nodes": nodes}
            (output / "native-render/result.json").write_text(json.dumps(result), encoding="utf-8")
            original = (output / "layout.json").read_bytes()
            prepare_job(output, automatic=True)
            with self.assertRaisesRegex(ExportError, "上一次任务"):
                finalize_job(output)
            self.assertEqual((output / "layout.json").read_bytes(), original)
