"""离线工具回归。所有改写和 start 都只落到临时副本。"""
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import specflow


class SpecflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for path in [*SOURCE.glob("*.md"), SOURCE / "project.json"]:
            shutil.copyfile(path, self.root / path.name)
        shutil.copytree(SOURCE / "adr", self.root / "adr")
        mock_root = patch.object(specflow, "ROOT", self.root)
        mock_root.start()
        self.addCleanup(mock_root.stop)

    def command(self, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["specflow.py", *args]), redirect_stdout(output):
            specflow.main()
        return output.getvalue()

    def write_index(self, data):
        (self.root / "project.json").write_text(json.dumps(data), encoding="utf-8")

    def test_run_states_match_ui_database_and_diagram(self):
        ddl = specflow.read("DATABASE.md").split("CHECK (status IN", 1)[1].split("))", 1)[0]
        diagram = specflow.read("CONTRACT.md").split("stateDiagram-v2", 1)[1].split("```", 1)[0]
        statuses = set(re.findall(r"'([A-Z_]+)'", ddl))
        self.assertTrue({"CANCELLED", "COMPLETED"} <= statuses)
        self.assertEqual(statuses, set(re.findall(r"\b[A-Z][A-Z_]+\b", diagram)))
        self.assertEqual(statuses, set(re.findall(r"^\| ([A-Z_]+) \|", specflow.read("UI.md"), re.M)))

    def test_context_matches_bundle(self):
        package = json.loads(self.command("bundle"))
        self.assertEqual(package["format"], "specflow.bundle/v1")
        self.assertEqual([s["id"] for s in package["specs"]], [f"SF-{n:03d}" for n in range(1, 7)])
        for spec in package["specs"]:
            with self.subTest(spec=spec["id"]):
                context = json.loads(self.command("context", spec["id"]))
                self.assertEqual(context, {"format": "specflow.context/v1",
                                           "project": package["project"], "spec": spec})
                self.assertNotIn("uiAutoDisabled", spec)
                self.assertNotIn("sourceVersion", spec)
        for ref in package["project"]["references"]:
            self.assertEqual(ref["content"], specflow.read(ref["name"]))
        self.assertEqual(package["project"]["databaseDesign"]["markdown"], specflow.read("DATABASE.md"))

    def test_ui_tasks_have_distinct_designs(self):
        designs = set()
        for spec in specflow.bundle()["specs"]:
            sections = spec["sections"]
            ui = [item for item in sections if item["id"] == "ui-design"]
            if spec["id"] == "SF-004":
                self.assertEqual(ui, [])
                continue
            self.assertEqual(ui, [sections[1]])
            self.assertIn("```text\n", ui[0]["markdown"])
            for collection, prefix in [("requirements", "REQ"), ("acceptanceCriteria", "AC")]:
                mentioned = set(re.findall(prefix + r"-\d+", ui[0]["markdown"]))
                self.assertTrue(mentioned <= {item["id"] for item in spec[collection]}, spec["id"])
            designs.add(ui[0]["markdown"])
        self.assertEqual(len(designs), 5)

    def test_fences_preserve_headings_and_spaces(self):
        filename = "SF-001.md"
        content = specflow.read(filename)
        sample = "````text\n## 设计\n  [按钮]  \n```\n````\n\n~~~md\n## 背景\n~~~"
        (self.root / filename).write_text(content.replace("## UI 设计\n", "## UI 设计\n\n" + sample + "\n"),
                                          encoding="utf-8")
        design = specflow.bundle()["specs"][0]["sections"][1]
        self.assertTrue(design["markdown"].startswith(sample + "\n"))

    def test_reject_invalid_sections(self):
        source = specflow.read("SF-001.md")
        for bad in ["## UI 设计\n\n无图", "## UI 设计\n\n```text\n   \n```",
                    "## UI 设计\n\n```text\n未关闭", "## 背景\n\n重复", "## 未知\n\n内容"]:
            with self.subTest(case=bad), self.assertRaises(ValueError):
                specflow.markdown_blocks(source[:source.index("## UI 设计")] + bad + "\n\n" +
                                         source[source.index("## 背景"):])

    def test_unknown_fields_rejected_before_output_or_start(self):
        original = specflow.read("project.json")
        for keys in [(), ("project",), ("project", "rules", 0), ("specs", 0)]:
            index = json.loads(original)
            node = index
            for key in keys:
                node = node[key]
            node["localOnly"] = "synthetic-marker"
            self.write_index(index)
            path = "/".join(map(str, (*keys, "localOnly")))
            for argv in [("check",), ("bundle",), ("context", "SF-001"), ("start", "SF-001", "tmp")]:
                with self.subTest(keys=keys, args=argv), self.assertRaisesRegex(ValueError, path):
                    self.command(*argv)
        self.assertFalse((self.root / "runs").exists())

    def test_outer_order_normalized_internal_order_preserved(self):
        index = json.loads(specflow.read("project.json"))
        first, second, third, *rest = index["specs"]
        second["prerequisites"] = []
        third["prerequisites"] = [second["id"], first["id"]]
        index["specs"] = [second, first, third, *rest]
        self.write_index(index)
        specs = specflow.bundle()["specs"]
        self.assertEqual([s["id"] for s in specs[:3]], ["SF-001", "SF-002", "SF-003"])
        self.assertEqual(specs[2]["prerequisites"], ["SF-002", "SF-001"])

    def test_invalid_index_prerequisites(self):
        original = specflow.read("project.json")
        for deps in [["SF-001", "SF-001"], ["SF-002"], ["missing"], ["SF-003"], [None]]:
            index = json.loads(original)
            index["specs"][1]["prerequisites"] = deps
            self.write_index(index)
            with self.subTest(deps=deps), self.assertRaisesRegex(ValueError, "前置任务"):
                self.command("check")

    def test_start_freezes_input_only_once_and_excludes_runs(self):
        before = self.command("bundle")
        self.command("start", "SF-005", "trial")
        directory = self.root / "runs" / "SF-005" / "trial"
        self.assertEqual((directory / "context.json").read_text(encoding="utf-8"),
                         self.command("context", "SF-005"))
        record = (directory / "run.md").read_text(encoding="utf-8")
        self.assertIn("S-04 / AC-07", record)
        self.assertNotIn("{{", record)
        with self.assertRaisesRegex(ValueError, "已经存在"):
            self.command("start", "SF-005", "trial")
        self.assertEqual(self.command("bundle"), before)


if __name__ == "__main__":
    unittest.main()
