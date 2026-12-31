from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from v16.cases import templates
from .clocks import asynchronous
from .ledger import classify,number
from .inputs import WORK,read
from .exercise import build,FAULTS
from .field import load,verify


class Evidence(unittest.TestCase):
    def test_missing_is_not_zero(self):
        self.assertEqual(classify([None,50,50,50,0,50],0,1)["initial"],"unknown")
        self.assertIsNone(number("-"))

    def test_zeros_count_when_explicit(self):
        self.assertEqual(classify([0,2,2,0,0,0],D(-2),-1)["result"],"new_gap")

    def test_bad_total(self):
        self.assertEqual(classify([D(2),0,D(1),1,0,1],D(0),1)["result"],"arithmetic")

    def test_opposite_headers(self):
        for sign in (-1,1):
            self.assertEqual(classify([D(5),0,D(5),2,0,2],D(3*sign),sign)["result"],"residual")

    def test_no_decision_from_missing_final(self):
        self.assertEqual(classify([2,None,2,None,None,None],None,1)["result"],"incomplete")

    def test_totals(self):
        d=read("reconciliation.json")
        for year,total in d["years"].items():
            a=[r for r in d["items"] if str(r["year"])==year]
            self.assertEqual(total["active"],len(a))
            self.assertEqual(len(a)+total["empty_or_zero"],total["lines"])
            self.assertEqual(total["sheets"],total["sum_match"])
            self.assertEqual(total["summary_fields_differ"],0)
            self.assertEqual(sum(x["final"]=="different" for x in a),total["final_gap"])

    def test_no_identifiers(self):
        rows=read("reconciliation.json")["items"]
        self.assertEqual(len(set(x["ref"][:8] for x in rows)),len(rows))
        for x in rows:
            self.assertEqual(set(x),set("ref year initial final result company_adjusted agency_adjusted annotated".split()))

    def test_clock_extremes(self):
        x=asynchronous([-300000000,0,300000000])
        self.assertEqual(x["edge"]["visible"],3)
        self.assertEqual(x["wire"]["rejected"],3)
        self.assertEqual(x["settlement"]["rejected"],3)

    def test_coverage(self):
        d=read("clock.json")
        self.assertEqual(sum(x["n"] for x in d["logs"]),d["ptpd"])
        self.assertEqual(sum(x["excluded"] for x in d["logs"]),d["excluded"])
        self.assertEqual(sum(x["n"] for x in d["synthetic"].values()),d["ptpd"]*4)


class Approval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case=next(templates())

    def test_nominal(self):
        result=verify(*build(self.case,"two_person"),150)
        self.assertEqual(result["history"][-1]["review"],"closed")
        self.assertFalse(result["writeback"])

    def test_reopen(self):
        for name in ("revoke","reopen"):
            result=verify(*build(self.case,name),150)
            self.assertEqual(result["history"][-1]["review"],"open")
            self.assertTrue(result["history"][-1]["withdraw"])

    def test_invalid(self):
        for fault in FAULTS:
            with self.subTest(fault=fault):
                with self.assertRaises((ValueError,KeyError)):
                    verify(*build(self.case,"reopen",fault),150)

    def test_expiry_not_inclusive(self):
        with self.assertRaises(ValueError):
            verify(*build(self.case,"reopen"),200)

    def test_no_future_grant(self):
        with self.assertRaises(ValueError):
            verify(*build(self.case,"reopen"),99)

    def test_read_pinned(self):
        p,b=build(self.case,"reopen")
        p.update({"from":int(time())-10,"until":int(time())+60})
        WORK.mkdir(exist_ok=True,parents=True)
        with TemporaryDirectory(dir=WORK) as d:
            policy,receipt=Path(d)/"policy.json",Path(d)/"release.json"
            policy.write_text(json.dumps(p))
            receipt.write_text(json.dumps(b))
            pin=sha256(policy.read_bytes()).hexdigest()
            self.assertEqual(load(policy,receipt,pin)["handoffs"],1)
            with self.assertRaises(ValueError):
                load(policy,receipt,"f"*64)
            receipt.write_text('{"doc":{}, "doc":{}}')
            with self.assertRaises(ValueError):
                load(policy,receipt,pin)
