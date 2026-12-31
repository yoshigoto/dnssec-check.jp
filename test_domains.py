import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse


INDEX_FILE = Path(__file__).with_name("index.html")
ALGORITHMS = {
    "rsasha256": "RSASHA256",
    "ecdsap256sha256": "ECDSAP256SHA256",
    "ed25519": "ED25519",
    "ed448": "ED448",
    "mldsa44": "ML-DSA-44",
    "mtlmldsa44": "MTL-ML-DSA-44",
}
EXPECTED_PATTERNS = (
    "success",
    "keytag.ds.error",
    "hash.ds.error",
    "sign.ds.error",
    "sign.dnskey.error",
    "expire.dnskey.error",
)
BASE_DOMAIN = "dnssec-check.jp"
NSEC_ALGORITHM = "rsasha256"


class TableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = ""
        self.in_heading = False
        self.in_tbody = False
        self.current_row = None
        self.current_cell = None
        self.current_cell_links = []
        self.tables = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "table":
            self.tables.append({"heading": self.heading, "rows": []})
        elif tag == "h2":
            self.heading = ""
            self.in_heading = True
        elif tag == "tbody":
            self.in_tbody = True
        elif tag == "tr" and self.in_tbody:
            self.current_row = []
        elif tag == "td" and self.current_row is not None:
            self.current_cell = ""
            self.current_cell_links = []
        elif tag == "a" and self.current_cell is not None:
            href = attributes.get("href")
            if href:
                self.current_cell_links.append(href)
        elif tag == "br" and self.current_cell is not None:
            self.current_cell += "\n"

    def handle_data(self, data):
        if self.in_heading:
            self.heading += data
        if self.current_cell is not None:
            self.current_cell += data

    def handle_endtag(self, tag):
        if tag == "h2":
            self.in_heading = False
        elif tag == "td" and self.current_cell is not None:
            self.current_row.append(
                {
                    "text": " ".join(self.current_cell.split()),
                    "links": self.current_cell_links,
                }
            )
            self.current_cell = None
            self.current_cell_links = []
        elif tag == "tr" and self.current_row is not None:
            self.tables[-1]["rows"].append(self.current_row)
            self.current_row = None
        elif tag == "tbody":
            self.in_tbody = False


def parse_tables():
    parser = TableParser()
    parser.feed(INDEX_FILE.read_text(encoding="utf-8"))
    return parser.tables


def domains_in_cell(cell):
    return re.findall(r"[A-Za-z0-9.-]+\.dnssec-check\.jp", cell["text"])


class DomainNamingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = parse_tables()

    def assert_link_domain_matches_display(self, cell):
        linked_domains = [
            domain
            for link in cell["links"]
            for domain in parse_qs(urlparse(link).query).get("domain", [])
        ]
        displayed_domains = re.findall(
            r"[A-Za-z0-9.-]+\.dnssec-check\.jp", cell["text"]
        )
        self.assertEqual(linked_domains, displayed_domains, cell["text"])

    def test_algorithm_tables_have_consistent_domain_patterns(self):
        algorithm_tables = [
            table for table in self.tables if table["heading"] in ALGORITHMS.values()
        ]
        self.assertEqual(len(algorithm_tables), len(ALGORITHMS))
        for table, algorithm in zip(algorithm_tables, ALGORITHMS):
            self.assertEqual(table["heading"], ALGORITHMS[algorithm])
            self.assertEqual(len(table["rows"]), len(EXPECTED_PATTERNS))
            for row, pattern in zip(table["rows"], EXPECTED_PATTERNS):
                self.assertEqual(len(row), 4)
                chain_cell, a_record_cell = row[2], row[3]
                self.assert_link_domain_matches_display(chain_cell)
                self.assert_link_domain_matches_display(a_record_cell)

                expected_domain = f"{pattern}.{algorithm}.{BASE_DOMAIN}"
                self.assertEqual(domains_in_cell(chain_cell), [expected_domain])
                expected_a_domain = f"www.{expected_domain}"
                self.assertEqual(domains_in_cell(a_record_cell), [expected_a_domain])

    def test_a_record_signature_table_uses_corrupted_domains(self):
        table = next(table for table in self.tables if table["heading"] == "Aレコード署名検証")
        self.assertEqual(len(table["rows"]), len(ALGORITHMS))
        for row, algorithm in zip(table["rows"], ALGORITHMS):
            self.assertEqual(len(row), 4)
            self.assertEqual(row[1]["text"], ALGORITHMS[algorithm])
            self.assertEqual(row[2]["text"], "A RRset署名（RRSIG）破損")
            self.assert_link_domain_matches_display(row[3])
            expected_domain = f"corrupted.sign.a.error.{algorithm}.{BASE_DOMAIN}"
            self.assertEqual(domains_in_cell(row[3]), [expected_domain])

    def test_algorithm_navigation_matches_heading_order(self):
        html = INDEX_FILE.read_text(encoding="utf-8")
        expected = list(ALGORITHMS.items())
        headings = re.findall(r'<h2 id="([^"]+)">([^<]+)</h2>', html)
        self.assertEqual(headings[:len(expected)], expected)
        navigation = re.findall(r'<a href="#([^"]+)">([^<]+)</a>', html)
        self.assertEqual(navigation[:len(expected)], expected)

    def test_nsec_tables_use_consistent_names_and_links(self):
        nsec_tables = [table for table in self.tables if table["heading"] in ("NSEC", "NSEC3")]
        self.assertEqual(len(nsec_tables), 2)
        expected_domains = (
            "target.type.mx.mismatch.nsec.rsasha256.dnssec-check.jp",
            "target.type.txt.mismatch.nsec.rsasha256.dnssec-check.jp",
            "missing.cover.mismatch.nsec.rsasha256.dnssec-check.jp",
            "target.type.mismatch.nsec.rsasha256.dnssec-check.jp",
            "target.type.mx.mismatch.nsec3.rsasha256.dnssec-check.jp",
            "target.type.txt.mismatch.nsec3.rsasha256.dnssec-check.jp",
            "missing.cover.mismatch.nsec3.iter0.nosalt.rsasha256.dnssec-check.jp",
            "target.type.mismatch.nsec3.iter0.nosalt.rsasha256.dnssec-check.jp",
            "unsigned.optout.mismatch.nsec3.iter0.nosalt.rsasha256.dnssec-check.jp",
            "missing.cover.mismatch.nsec3.iter0.saltA1B2.rsasha256.dnssec-check.jp",
            "target.type.mismatch.nsec3.iter0.saltA1B2.rsasha256.dnssec-check.jp",
            "unsigned.optout.mismatch.nsec3.iter0.saltA1B2.rsasha256.dnssec-check.jp",
            "missing.cover.mismatch.nsec3.iter1.nosalt.rsasha256.dnssec-check.jp",
            "target.type.mismatch.nsec3.iter1.nosalt.rsasha256.dnssec-check.jp",
            "unsigned.optout.mismatch.nsec3.iter1.nosalt.rsasha256.dnssec-check.jp",
            "missing.cover.mismatch.nsec3.iter1.saltA1B2.rsasha256.dnssec-check.jp",
            "target.type.mismatch.nsec3.iter1.saltA1B2.rsasha256.dnssec-check.jp",
            "unsigned.optout.mismatch.nsec3.iter1.saltA1B2.rsasha256.dnssec-check.jp",
        )
        actual_domains = []
        for table in nsec_tables:
            for row in table["rows"]:
                self.assertEqual(len(row), 3)
                self.assert_link_domain_matches_display(row[2])
                domains = domains_in_cell(row[2])
                self.assertTrue(domains)
                for domain in domains:
                    self.assertIn(f".{NSEC_ALGORITHM}.{BASE_DOMAIN}", domain)
                actual_domains.extend(domains)
        self.assertEqual(actual_domains, list(expected_domains))


if __name__ == "__main__":
    unittest.main()
