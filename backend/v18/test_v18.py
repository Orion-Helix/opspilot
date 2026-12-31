import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import time
import unittest
from unittest.mock import patch

from . import core as c
from .report import generate, render


class Desk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = c.workspace()

    def selection(self, **kwargs):
        return c.select(self.d, **kwargs)[1]

    def test_all_sources_pinned(self):
        for label in c.PINS:
            with self.subTest(label=label), patch.dict(c.PINS, {label: "0"*64}):
                with self.assertRaises(ValueError):
                    c.workspace()

    def test_all_rows_preserve_source(self):
        originals = {r["ref"]:r for r in c.verified("reconciliation")["items"]}
        self.assertEqual(len(originals), 281)
        for ref, y, key, party, note in self.d["rows"]:
            r = originals.pop(ref)
            self.assertEqual((y,note), (r["year"],r["annotated"]))
            self.assertEqual(party in ("company","both"), r["company_adjusted"])
            self.assertEqual(party in ("agency","both"), r["agency_adjusted"])
            self.assertEqual(c.GROUPS[key]["before"], c.STATES[r["initial"]])
            self.assertEqual(c.GROUPS[key]["after"], c.STATES[r["final"]])
            self.assertEqual("residual" if key=="missing_gap" else key, r["result"])
        self.assertFalse(originals)

    def test_priority_and_totals(self):
        self.assertEqual(self.d["rows"][:6], self.selection(focus="priority"))
        self.assertEqual([len(self.selection(focus=k)) for k in c.FOCUS],
                         [281,6,227,52,4,2,108,115,15,12,25])
        self.assertEqual([len(self.selection(year=y)) for y in ("2020","2021")],[131,150])

    def test_scope_intersection(self):
        for party in ("company","agency"):
            rows = self.selection(year="2021", focus="priority", party=party)
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r[2]=="new_gap" for r in rows))
        self.assertEqual(len(self.selection(year="2020",focus="incomplete",party="none")),2)

    def test_unique_lookup(self):
        for r in self.d["rows"]:
            self.assertEqual(self.selection(q=" GY-"+r[0].upper()+" "),[r])
            self.assertEqual(self.selection(q=r[0][:8]),[r])

    def test_invalid_and_empty(self):
        for f in [dict(year="2024"),dict(focus="bad"),dict(party="0"),dict(q="GY-"),
                  dict(q="../x"),dict(q="=1"),dict(q="a"*17),dict(q="<script>")]:
            with self.assertRaises(ValueError):
                self.selection(**f)
        with self.assertRaises(LookupError):
            self.selection(year="2020",focus="new_gap")

    def test_no_live_claim(self):
        self.assertEqual(self.d["review"]["live"],0)
        self.assertGreater(self.d["review"]["common"],0)
        for t in self.d["timings"]:
            self.assertEqual(t["n"], t["visible"]+t["rejected"])
            self.assertEqual(t["rejected"]>0, t["operation_us"]+t["transit_us"]>100000)

    def test_csv_all_rows(self):
        scope,rows = c.select(self.d)
        content = render(self.d,scope,rows,"csv")
        self.assertTrue(content.startswith(b"\xef\xbb\xbf"))
        report = list(csv.reader(StringIO(content.decode("utf-8-sig"))))
        self.assertEqual(len(report),282)
        for source,line in zip(rows,report[1:]):
            self.assertEqual(len(line),len(report[0]))
            self.assertEqual(line[0],"GY-"+source[0])
            self.assertEqual(line[-2:], [self.d["digest"],c.LIMIT])
            self.assertFalse(any(v.startswith(("=","-","+","@","\t","\r")) for v in line))

    def test_scoped_reports(self):
        scope,rows = c.select(self.d,focus="priority",year="2020")
        for fmt in ["csv","html","md"]:
            doc = render(self.d,scope,rows,fmt).decode("utf-8-sig")
            self.assertIn(scope,doc)
            self.assertIn(c.LIMIT,doc)
            self.assertIn(self.d["digest"],doc)
            self.assertIn("空白",doc)
            self.assertNotIn(self.d["rows"][0][0],doc)
            self.assertTrue(all(r[0] in doc for r in rows))

    def test_export_isolated_and_repeatable(self):
        with tempfile.TemporaryDirectory() as dest:
            base = Path(dest)
            a,b = [generate(q=self.d["rows"][0][0],folder=base) for _ in range(2)]
            self.assertNotEqual(a,b)
            for p in (a,b):
                self.assertEqual(sorted(f.suffix for f in p.iterdir()),[".csv",".html",".md"])
                self.assertEqual((p/"report.html").read_text(encoding="utf8").count("<details "),1)
            with self.assertRaises(LookupError):
                generate(focus="new_gap",year="2020",folder=base)
            self.assertEqual(len(list(base.iterdir())),2)

    def test_offline_field_command(self):
        from v16.cases import templates
        from v17.exercise import build
        policy,bundle = build(next(iter(templates())),"reopen")
        policy.update({"from":int(time())-60, "until":int(time())+300})
        with tempfile.TemporaryDirectory() as dest:
            paths = [Path(dest)/s for s in ("policy.json","bundle.json")]
            for path,doc in zip(paths,(policy,bundle)):
                path.write_bytes(json.dumps(doc).encode())
            before = [p.read_bytes() for p in paths]
            cmd = [sys.executable,"-B","-m","v17.field",*paths,"--pin"]
            ok = json.loads(subprocess.check_output([*cmd,sha256(before[0]).hexdigest()],cwd=c.ROOT/"backend"))
            self.assertTrue(ok["readonly"])
            self.assertFalse(ok["writeback"])
            bad = subprocess.run([*cmd,"0"*64],capture_output=True,cwd=c.ROOT/"backend")
            self.assertNotEqual(bad.returncode,0)
            self.assertFalse(bad.stdout)
            self.assertEqual(before,[p.read_bytes() for p in paths])


if __name__=="__main__":
    unittest.main()
