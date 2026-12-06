"""Barcode scanning (app/shelfblazer_app/scan.py): the code logic, then the pages. A type with "scan_fields" is found by the codes it carries (the browser sends the decoded text to /scan,
a USB reader types it into the home search), and an unknown code leads to a new record with the code filled in."""
import unittest

from shelfblazer_app import scan
from test_app import Base


class Keys(unittest.TestCase):
    def test_gs1_with_brackets_keeps_the_product_not_the_lot(self):
        self.assertEqual(scan.keys("(01)04038917133913(17)250430(10)220590103"), ["04038917133913"])    # Sarstedt
        self.assertEqual(scan.keys("(01)04053252315893(10)R0EB68125(240)MSGVS2210(422)372"), ["04053252315893", "MSGVS2210"])  # Millipore
        self.assertEqual(scan.keys("(91)R1057(10)211479(17)231124"), ["R1057"])                          # Zymo: the catalog number is element 91

    def test_gs1_without_brackets_gives_the_gtin(self):
        self.assertEqual(scan.keys("0104038917133913" + "17250430" + "10220590103"), ["04038917133913"])
        self.assertEqual(scan.keys("0104022495251879\x1d10X"), ["04022495251879"])

    def test_plain_codes_are_themselves(self):
        for code in ("S1111-6701", "0036000055115", "MSGVS2210", "BT1000.96"):
            self.assertEqual(scan.keys(code), [code])
        self.assertEqual(scan.keys("  120637 \n"), ["120637"])
        self.assertEqual(scan.keys(""), [])

    def test_a_plain_code_a_decoder_shows_in_gs1_brackets_is_read_back(self):
        self.assertEqual(scan.keys("(37)17"), ["3717"])                    # Integra part number 3717
        self.assertEqual(scan.keys("(99)003897"), ["99003897"])            # Integra lot-like code, as printed

    def test_a_long_digit_string_starting_01_is_not_taken_for_a_gtin_without_a_next_element(self):
        self.assertEqual(scan.keys("0123456789012345678901"), ["0123456789012345678901"])


class Matching(unittest.TestCase):
    def test_norm_ignores_case_separators_and_leading_zeros_of_long_numbers(self):
        self.assertEqual(scan.norm("0030 073.495"), scan.norm("0030073495"))
        self.assertEqual(scan.norm("S1111-6701"), scan.norm("s11116701"))
        self.assertEqual(scan.norm("036000055115"), scan.norm("0036000055115"))      # UPC-A = EAN-13 with a 0
        self.assertEqual(scan.norm("00036000055115"), scan.norm("036000055115"))     # = GTIN-14
        self.assertNotEqual(scan.norm("123"), scan.norm("0123"))                     # short numbers keep their zeros

    def test_wanted_drops_short_codes(self):
        self.assertEqual(scan.wanted(["1", "120637"]), {"120637"})

    def test_prefill_lists_the_product_keys_once(self):
        self.assertEqual(scan.prefill(["(01)04038917133913(17)250430(10)1", "4038917133913", "S1111-6701", "1"]), "04038917133913, S1111-6701")


class Classify(unittest.TestCase):
    def test_check_digit(self):
        for good in ("4038917133913", "036000055115", "04038917133913", "96385074"):
            self.assertTrue(scan.check_digit_ok(good), good)
        self.assertFalse(scan.check_digit_ok("4038917133914"))

    def test_product_codes_and_possible_lot_numbers(self):
        self.assertEqual(scan.classify("(01)04038917133913(17)250430(10)220590103"), [("04038917133913", True, "product code (GTIN), from a GS1 code")])
        self.assertTrue(scan.classify("0104038917133913" + "17250430")[0][1])
        self.assertEqual(scan.classify("4038917133913")[0][:2], ("4038917133913", True))
        self.assertEqual(scan.classify("4038917133914")[0][:2], ("4038917133914", False))      # wrong check digit: not sure
        self.assertEqual(scan.classify("+$$3123123")[0][1], False)                             # HIBC lot
        self.assertEqual(scan.classify("+H123PROD1")[0][1], True)                              # HIBC product
        self.assertIn("lot number?", scan.classify("220590103")[0][2])
        self.assertEqual(scan.classify("  "), [])

    def test_candidates_tick_only_product_codes_when_there_are_any(self):
        got = scan.candidates(["220590103", "4038917133913", "04038917133913", "1"])
        self.assertEqual([(x["code"], x["keep"]) for x in got], [("220590103", False), ("4038917133913", True)])    # same GTIN once, "1" too short
        self.assertEqual([x["keep"] for x in scan.candidates(["S1111-6701", "220590103"])], [True, True])      # nothing certain: all ticked, checked by the person

    def test_merged_appends_new_codes_once(self):
        self.assertEqual(scan.merged("4038917133913", ["04038917133913", "S1111-6701"]), "4038917133913, S1111-6701")
        self.assertEqual(scan.merged("", ["A-1234"]), "A-1234")
        self.assertEqual(scan.merged("a; b\nc", []), "a, b, c")


class PackSizes(unittest.TestCase):
    """A Sigma-Aldrich catalog number carries the pack size ("A8626-1G"): only the product number identifies the product."""

    def test_the_pack_size_is_recognised_and_left_out(self):
        for code, want in (("A8626-1G", ("A8626", "1G")), ("00160-50G", ("00160", "50G")), ("P4333-100ML", ("P4333", "100ML")),
                           ("r7254-10ku", ("R7254", "10KU")), ("34860-2.5L-R", ("34860", "2.5L")), ("N3014-5VL", ("N3014", "5VL"))):
            self.assertEqual(scan.pack(code), want, code)
        for code in ("S1111-6701", "A-1234", "WXBB4218V", "BT1000.96", "AB-1G", "1-5G", "11668-019"):
            self.assertIsNone(scan.pack(code), code)

    def test_keys_prefill_and_classify_give_the_product_number(self):
        self.assertEqual(scan.keys("A8626-1G"), ["A8626"])
        self.assertEqual(scan.keys("(01)04061838642387(240)05670-25G(10)BCBM0311V"), ["04061838642387", "05670"])
        self.assertEqual(scan.prefill(["A8626-1G", "A8626-5G"]), "A8626")
        code, product, what = scan.classify("A8626-1G")[0]
        self.assertEqual((code, product), ("A8626", True))
        self.assertIn("pack size 1G left out", what)
        self.assertEqual([(x["code"], x["keep"]) for x in scan.candidates(["A8626-1G", "WXBB4218V"])], [("A8626", True), ("WXBB4218V", False)])

    def test_another_pack_size_finds_the_entry(self):
        s = FakeStore([rec("CH-1", barcodes="A8626-1G"), rec("CH-2", n=2, ref="05670"), rec("CH-3", n=3, ref="A86261")])
        found = lambda code: [r["id"] for r in scan.find(s, None, [code])]
        self.assertEqual(found("A8626-5G"), ["CH-1"])                  # the entry carries another size: same product
        self.assertEqual(found("A8626"), ["CH-1"])
        self.assertEqual(found("05670-25G"), ["CH-2"])
        self.assertEqual(found("A8626-1"), ["CH-3"])                   # no unit: an ordinary code, not a pack size

    def test_the_product_number_replaces_the_code_with_a_pack_size(self):
        self.assertEqual(scan.merged("4038917133913, A8626-1G", ["A8626"]), "4038917133913, A8626")
        self.assertEqual(scan.replaced("4038917133913, A8626-1G", ["A8626"]), ["A8626-1G"])
        self.assertEqual(scan.merged("A8626-1G", ["A8626-5G"]), "A8626-1G, A8626-5G")      # typed by hand: kept as it is
        self.assertEqual(scan.replaced("B1234-1G", ["A8626"]), [])


class ConsumableLabels(unittest.TestCase):
    """Codes read from real consumable boxes: the product code is ticked, the lot never, whatever code it hides in."""

    def kinds(self, *codes):
        return [(x["code"], x["kind"], x["keep"]) for x in scan.candidates(codes)]

    def test_a_gs1_code_with_only_a_lot_and_a_serial_is_the_lot(self):
        starlab = ("909102011560KA2011910000003000000001", "(10)000000000000P142476I(21)0000000000", "S1111-6701")
        self.assertEqual(self.kinds(*starlab), [("909102011560KA2011910000003000000001", "long", False), ("P142476I", "lot", False),
                                                ("S1111-6701", "unsure", True)])              # no certain product code: the possible REF is ticked
        self.assertEqual(scan.keys(starlab[1]), [])
        self.assertEqual(scan.prefill(starlab), "S1111-6701")

    def test_the_product_number_of_an_hibc_code(self):
        greiner = ("2367292", "+EGBD6550909/$$9000323260619E220734K$", "4039943019035")
        self.assertEqual(self.kinds(*greiner), [("2367292", "unsure", False), ("655090", "product", True), ("4039943019035", "product", True)])
        self.assertEqual(scan.keys(greiner[1]), ["655090"])
        self.assertEqual(scan.classify("+H284022491563I")[0][:2], ("02249156", True))          # Eppendorf: labeler H284, unit 3, check I

    def test_a_plain_code_equal_to_the_lot_of_a_gs1_code_is_that_lot(self):
        millipore = ("MSGVS2210", "(01)04053252315893(10)R0EB68125(240)MSGVS2210(422)372", "R0EB68125")
        self.assertEqual(self.kinds(*millipore), [("MSGVS2210", "product", True), ("04053252315893", "product", True), ("R0EB68125", "lot", False)])
        self.assertEqual(scan.prefill(millipore), "MSGVS2210, 04053252315893")

    def test_element_91_beside_a_gtin_is_not_a_product_number(self):
        self.assertEqual(scan.keys("(01)04038917338608(17)291130(91)241128002109210407(10)4024821"), ["04038917338608"])   # Sarstedt
        self.assertEqual(scan.keys("(91)R1057(10)211479(17)231124"), ["R1057"])                                            # Zymo

    def test_finding_by_the_product_number_of_an_hibc_code(self):
        s = FakeStore([rec("CS-1", ref="655090")])
        self.assertEqual([r["id"] for r in scan.find(s, None, ["+EGBD6550909/$$9000323260619E220734K$"])], ["CS-1"])


class WhatTheEntryHolds(unittest.TestCase):
    """For an entry already there, its own fields tell a REF from a lot, whoever made the product."""
    SCHEMA = {"fields": [{"key": "name", "label": "Name", "type": "text"}, {"key": "catalog_no", "label": "Manufacturer ref.", "type": "text"},
                         {"key": "barcodes", "label": "Barcodes", "type": "text"}, {"key": "seller_ref", "label": "Seller ref.", "type": "text"},
                         {"key": "batch", "label": "Batch", "type": "text"}, {"key": "notes", "label": "Notes", "type": "longtext"}]}

    def kinds(self, codes, **fields):
        known = scan.known_codes({"fields": fields}, self.SCHEMA)
        return [(x["code"], x["kind"], x["keep"]) for x in scan.candidates(codes, known)]

    def test_known_codes_by_field(self):
        known = scan.known_codes({"fields": {"name": "A8626", "catalog_no": "A8626-1G", "batch": "WXBB4218V", "notes": "BT1000.96"}}, self.SCHEMA)
        self.assertEqual(known, {"a86261g": ("product", "Manufacturer ref."), "a8626": ("product", "Manufacturer ref."), "wxbb4218v": ("lot", "Batch")})

    def test_a_code_in_a_ref_field_is_the_product_and_in_a_lot_field_the_lot(self):
        self.assertEqual(self.kinds(["S1111-6701", "P142476I"], seller_ref="S1111-6701"), [("S1111-6701", "product", True), ("P142476I", "lot", False)])
        self.assertEqual(self.kinds(["211479", "R1057"], batch="211479"), [("211479", "lot", False), ("R1057", "unsure", True)])

    def test_a_second_package_the_codes_the_entry_lacks_are_lots(self):
        self.assertEqual(self.kinds(["(37)17", "(99)025224"], catalog_no="3717"), [("3717", "product", True), ("99025224", "lot", False)])   # Integra
        self.assertEqual(self.kinds(["A8626-5G", "XYZB1234V"], seller_ref="A8626"), [("A8626", "product", True), ("XYZB1234V", "lot", False)])
        self.assertEqual(self.kinds(["243903", "BT1000.96"]), [("243903", "unsure", True), ("BT1000.96", "unsure", True)])          # nothing known yet


class FakeStore:
    schemas = {"item": {"scan_fields": ["barcodes", "ref"]}, "plain": {}, "bad": {"scan_fields": "barcodes"}}

    def __init__(self, recs):
        self.records = {r["id"]: r for r in recs}

    def visible_records(self, viewer):
        return self.records


def rec(rid, type_="item", n=1, archived=False, **fields):
    return dict(id=rid, type=type_, legacy_id=n, archived=archived, fields=fields)


class Find(unittest.TestCase):
    def test_finds_by_any_code_in_any_scan_field_and_by_any_form_of_the_gtin(self):
        s = FakeStore([rec("CO-1", barcodes="4038917133913, S1111-6701"), rec("CO-2", n=2, ref="MSGVS2210"), rec("CO-3", n=3, barcodes="999999999")])
        ids = lambda codes: [r["id"] for r in scan.find(s, None, codes)]
        self.assertEqual(ids(["(01)04038917133913(17)250430(10)220590103"]), ["CO-1"])
        self.assertEqual(ids(["s1111 6701"]), ["CO-1"])
        self.assertEqual(ids(["(01)04053252315893(10)R0EB68125(240)MSGVS2210(422)372"]), ["CO-2"])
        self.assertEqual(ids(["nothing here"]), [])
        self.assertEqual(ids(["1", ""]), [])
        self.assertEqual(sorted(ids(["4038917133913", "999999999"])), ["CO-1", "CO-3"])

    def test_other_fields_types_without_the_setting_and_bad_settings_are_ignored(self):
        s = FakeStore([rec("CO-1", barcodes="S1111-6701"), rec("PL-1", "plain", barcodes="S1111-6701"), rec("BD-1", "bad", barcodes="S1111-6701"),
                       rec("CO-2", n=2, name="S1111-6701")])
        self.assertEqual([r["id"] for r in scan.find(s, None, ["S1111-6701"])], ["CO-1"])

    def test_active_records_come_before_archived_ones(self):
        s = FakeStore([rec("CO-1", archived=True, ref="ABCD1234"), rec("CO-2", n=2, ref="ABCD1234")])
        self.assertEqual([r["id"] for r in scan.find(s, None, ["ABCD1234"])], ["CO-2", "CO-1"])

    def test_a_value_that_is_not_text_is_skipped(self):
        s = FakeStore([rec("CO-1", barcodes=["a", "b"], ref=None)])
        self.assertEqual(scan.find(s, None, ["abcd"]), [])



SARSTEDT = "(01)04038917133913(17)250430(10)220590103"           # GS1: GTIN, expiry, lot


class Helpers(unittest.TestCase):
    def test_prefilled_puts_the_code_in_the_first_scan_field_only_where_the_type_has_them(self):
        self.assertEqual(scan.prefilled({"scan_fields": ["barcodes", "ref"]}, "123456"), {"barcodes": "123456"})
        self.assertEqual(scan.prefilled({"scan_fields": ["barcodes"]}, ""), {})
        self.assertEqual(scan.prefilled({}, "123456"), {})
        self.assertEqual(scan.prefilled({"scan_fields": "barcodes"}, "123456"), {})
        self.assertEqual(len(scan.prefilled({"scan_fields": ["b"]}, "x" * 900)["b"]), 500)

    def test_active_leaves_out_archived_records(self):
        s = FakeStore([rec("CO-1", archived=True, ref="ABCD1234"), rec("CO-2", n=2, ref="ABCD1234")])
        self.assertEqual([r["id"] for r in scan.active(s, None, ["ABCD1234"])], ["CO-2"])


def schema(**extra):
    return {"name": "Consumable", "prefix": "CS", "list_columns": ["id", "name", "supplier"], "scan_fields": ["barcodes", "catalog_no"], "fields": [
        {"key": "name", "label": "Name", "type": "text", "required": True},
        {"key": "supplier", "label": "Supplier", "type": "text"},
        {"key": "catalog_no", "label": "Catalog no.", "type": "text"},
        {"key": "barcodes", "label": "Barcodes", "type": "text"}], **extra}


class Scan(Base):
    def setUp(self):
        super().setUp()
        self.root = self.users.get("root")
        self.store.save_schema("consumable", schema(), self.root, create=True)
        self.alice = self.users.get("alice")
        self.tubes = self.store.create("consumable", self.alice, "PCR tubes", {"supplier": "Sarstedt", "barcodes": "4038917133913"})
        self.tips = self.store.create("consumable", self.alice, "TipOne tips", {"supplier": "Starlab", "catalog_no": "S1111-6701"})
        self.c = self.client("alice")

    def scan(self, *codes):
        return self.c.get("/scan", params=[("c", x) for x in codes])

    def test_one_match_opens_the_record_whatever_the_form_of_the_code(self):
        for code in (SARSTEDT, "4038917133913", "04038917133913", "0104038917133913" + "17250430"):
            r = self.scan(code)
            self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.tubes}"), code)
        self.assertEqual(self.scan("s1111 6701").headers["location"], f"/r/{self.tips}")

    def test_any_of_several_codes_from_one_label_is_enough(self):
        r = self.scan("(91)ignored", "S1111-6701", "1")
        self.assertEqual(r.headers["location"], f"/r/{self.tips}")

    def test_no_match_offers_to_add_the_product_with_the_code_filled_in(self):
        page = self.scan("(01)04022495251879(17)301201(10)25N03C8").text
        self.assertIn("No record carries this code yet", page)
        self.assertIn('href="/t/consumable/new?code=04022495251879"', page)
        self.assertIn("Add as consumable", page)
        self.assertIn('href="/?scan=1"', page)

    def test_a_reference_and_lot_in_one_barcode_is_read_as_the_reference(self):
        label = "R3189S 1033921025122712"
        page = self.scan(label).text
        self.assertIn('href="/t/consumable/new?code=R3189S"', page)
        self.assertEqual([(x["code"], x["keep"]) for x in scan.candidates([label])], [("R3189S", True), ("1033921025122712", False)])
        enzyme = self.store.create("consumable", self.alice, "Enzyme", {"catalog_no": "R3189S"})
        self.assertEqual(self.scan(label).headers["location"], f"/r/{enzyme}")

    def test_without_a_likely_product_code_adding_is_still_offered(self):
        page = self.scan("(10)25N03C8").text
        self.assertIn("Nothing here looks like a product code", page)
        self.assertIn('href="/t/consumable/new"', page)
        self.assertIn('class="scanlink"', page)

    def test_the_new_form_has_the_code_in_the_first_scan_field_and_saving_makes_the_next_scan_find_it(self):
        form = self.c.get("/t/consumable/new", params={"code": "04022495251879, B-9"}).text
        self.assertIn('name="f_barcodes" value="04022495251879, B-9"', form)
        self.assertNotIn('name="f_catalog_no" value="04022495251879', form)
        r = self.post(self.c, "/t/consumable/new", {"name": "Tape", "f_barcodes": "04022495251879, B-9"})
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.scan("(01)04022495251879(17)301201(10)25N03C8").headers["location"], r.headers["location"])

    def test_a_code_in_the_url_is_ignored_by_types_without_scan_fields(self):
        self.assertNotIn("04022495251879", self.c.get("/t/strain/new", params={"code": "04022495251879"}).text)

    def test_several_matches_are_listed_and_archived_ones_marked(self):
        other = self.store.create("consumable", self.alice, "Tubes, other pack", {"barcodes": "4038917133913"})
        page = self.scan("4038917133913").text
        self.assertIn("2 records carry this code", page)
        self.assertIn(f'href="/r/{self.tubes}"', page)
        self.assertIn(f'href="/r/{other}"', page)
        self.post(self.c, f"/r/{other}/archive")
        self.assertEqual(self.scan("4038917133913").headers["location"], f"/r/{self.tubes}")      # an archived duplicate does not hide the one in use
        self.post(self.c, f"/r/{self.tubes}/archive")
        page = self.scan("4038917133913").text                                                      # only archived ones left: listed, not opened
        self.assertIn("2 records carry this code", page)
        self.assertIn('class="badge">archived<', page)

    def test_nothing_read_and_too_short_codes_match_nothing(self):
        self.assertEqual(self.scan().status_code, 200)
        self.assertIn("Nothing was read", self.scan().text)
        self.assertIn("No record carries", self.scan("1").text)

    def test_codes_are_shown_escaped(self):
        page = self.scan("<script>alert(1)</script>").text
        self.assertNotIn("<script>alert(1)</script>", page)

    def test_sign_in_is_required(self):
        r = self.client().get("/scan", params={"c": "S1111-6701"})
        self.assertEqual(r.status_code, 303)
        self.assertIn("/login", r.headers["location"])

    def test_a_hidden_type_is_neither_matched_nor_offered(self):
        self.store.save_schema("consumable", schema(permissions={"read": "admin"}), self.root)
        page = self.scan("S1111-6701").text
        self.assertIn("No record carries", page)
        self.assertNotIn("Add as", page)
        self.assertIn("No record type is set up for scanning", page)
        self.assertEqual(self.client("root").get("/scan", params={"c": "S1111-6701"}).headers["location"], f"/r/{self.tips}")

    def test_only_people_who_may_create_are_offered_to_add(self):
        self.store.save_schema("consumable", schema(permissions={"create": "admin"}), self.root)
        page = self.scan("0000-NEW-CODE").text
        self.assertIn("No record carries", page)
        self.assertNotIn("Add as", page)

    def test_the_home_search_opens_a_record_on_enter_but_not_while_typing(self):
        r = self.c.get("/", params={"q": "04038917133913"})
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.tubes}"))
        live = self.c.get("/", params={"q": "04038917133913"}, headers={"x-live": "1"})
        self.assertEqual(live.status_code, 200)
        self.assertEqual(self.c.get("/", params={"q": "PCR"}).status_code, 200)               # an ordinary word is an ordinary search

    def test_the_scan_button_is_on_the_home_page_only_when_a_type_is_set_up_for_it(self):
        self.assertIn('id="scan-open"', self.c.get("/").text)
        self.store.save_schema("consumable", schema(permissions={"read": "admin"}), self.root)
        self.assertNotIn('id="scan-open"', self.c.get("/").text)
        self.assertIn('id="scan-open"', self.client("root").get("/").text)

    def test_the_header_has_a_scan_button_on_every_page_when_a_type_is_set_up_for_it(self):
        self.assertIn('class="headscan" href="/?scan=1"', self.c.get("/t/strain").text)
        self.assertRegex(self.c.get("/t/strain").text, r'class="headscan" href="/\?scan=1".*?</a><a class="headsearch" href="/".*?</a><button type="button" class="menu-toggle"')   # Scan, Search, Menu: the same on every page
        self.assertRegex(self.c.get("/t/strain").text, r'<nav aria-label="Main">\s*<a class="navsearch" href="/"[^>]*>.*?</a><a class="navscan" href="/\?scan=1"')   # Scan comes right after Search at the top of the sidebar
        self.store.save_schema("consumable", schema(permissions={"read": "admin"}), self.root)
        self.assertNotIn('class="headscan"', self.c.get("/t/strain").text)

    def test_the_scan_fields_of_a_form_have_a_scan_button_that_fills_them(self):
        form = self.c.get("/t/consumable/new").text
        self.assertIn('data-scan-into="f_barcodes"', form)
        self.assertIn('data-scan-into="f_catalog_no"', form)
        self.assertNotIn('data-scan-into="f_supplier"', form)
        self.assertIn('id="scan"', form)
        self.assertNotIn("data-scan-into", self.c.get("/t/strain/new").text)

    def test_the_page_may_run_webassembly_for_the_decoder_and_nothing_else_new(self):
        csp = self.c.get("/").headers["content-security-policy"]
        self.assertIn("script-src 'self' 'wasm-unsafe-eval';", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("'unsafe-eval'", csp.replace("'wasm-unsafe-eval'", ""))

    def test_the_setting_must_list_text_fields_of_the_type(self):
        for bad in (["nope"], "barcodes", [], ["supplier", "nope"]):
            s = schema()
            s["scan_fields"] = bad
            with self.assertRaises(Exception, msg=repr(bad)):
                self.store.save_schema("consumable2", s, self.root, create=True)
        s = schema()
        s["fields"].append({"key": "weight", "label": "Weight", "type": "number"})
        s["scan_fields"] = ["weight"]
        with self.assertRaises(Exception):
            self.store.save_schema("consumable3", s, self.root, create=True)


class LinkToExisting(Base):
    """A code nobody has yet can be added to an entry that is already there: choose it, tick the codes, save."""
    NEW = "(01)04022495251879(17)301201(10)25N03C8"

    def setUp(self):
        super().setUp()
        self.root = self.users.get("root")
        self.store.save_schema("consumable", schema(), self.root, create=True)
        self.alice = self.users.get("alice")
        self.tubes = self.store.create("consumable", self.alice, "PCR tubes", {"barcodes": "4038917133913"})
        self.c = self.client("alice")

    def link(self, rid, *codes, c=None):
        return (c or self.c).get("/scan/link", params=[("rid", rid)] + [("c", x) for x in codes])

    def test_the_not_found_page_offers_to_choose_an_existing_entry(self):
        page = self.c.get("/scan", params={"c": self.NEW}).text
        self.assertIn('<form class="scanlink" method="get" action="/scan/link">', page)
        self.assertIn(f'<input type="hidden" name="c" value="{self.NEW}">', page)
        self.assertIn('data-ref-to="consumable" data-multiple="0"', page)                 # the picker searches the types that can be scanned
        self.assertIn("/static/picker.js", page)
        self.assertNotIn("scanlink", self.c.get("/scan", params={"c": "1"}).text)           # nothing usable read: nothing to add

    def test_the_second_step_shows_the_entry_and_ticks_the_product_code_only(self):
        page = self.link(self.tubes, self.NEW, "25N03C8").text
        self.assertIn(f'href="/r/{self.tubes}"', page)
        self.assertIn("PCR tubes", page)
        self.assertIn('value="04022495251879" checked', page)
        self.assertIn('value="25N03C8"> <code>25N03C8</code> <span class="muted small">lot number: the same as in the other code', page)   # the lot of the GS1 code
        self.assertIn("into <b>Barcodes</b>", page)

    def test_saving_adds_the_code_in_one_commit_and_the_next_scan_opens_the_entry(self):
        r = self.post(self.c, "/scan/link", {"rid": self.tubes, "code": ["04022495251879"]})
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/r/{self.tubes}"))
        self.assertEqual(self.store.records[self.tubes]["fields"]["barcodes"], "4038917133913, 04022495251879")
        self.assertEqual(self.store.git("log", "-1", "--format=%s").strip(), f"{self.tubes}: barcode added from a scan by {self.alice['uid']}")
        self.assertIn("Barcode 04022495251879 added to", self.c.get(f"/r/{self.tubes}").text)
        self.assertEqual(self.c.get("/scan", params={"c": self.NEW}).headers["location"], f"/r/{self.tubes}")

    def test_a_sigma_label_opens_the_entry_of_another_size_and_its_product_number_replaces_the_sized_code(self):
        adenine = self.store.create("consumable", self.alice, "Adenine", {"barcodes": "A8626-1G"})
        self.assertEqual(self.c.get("/scan", params={"c": "A8626-5G"}).headers["location"], f"/r/{adenine}")
        page = self.link(adenine, "A8626-1G", "WXBB4218V").text
        self.assertRegex(page, r'value="A8626" checked> <code>A8626</code> <span class="muted small">product number; pack size 1G left out')
        self.assertIn('value="WXBB4218V"> <code>', page)                                    # the lot number: unticked
        self.post(self.c, "/scan/link", {"rid": adenine, "code": ["A8626"]})
        self.assertEqual(self.store.records[adenine]["fields"]["barcodes"], "A8626")
        self.assertIn(f'Barcode A8626 added to <code class="rid">{adenine}</code>, in place of A8626-1G.', self.c.get(f"/r/{adenine}").text)

    def test_a_second_package_the_code_the_entry_lacks_is_probably_the_lot(self):
        self.store.set_field(self.tubes, self.alice, "catalog_no", "72.737.002", "catalog no.")
        page = self.link(self.tubes, "72.737.002", "1083421").text
        self.assertIn('value="72.737.002" disabled> <code>72.737.002</code> <span class="muted small">already on this entry', page)
        self.assertIn('value="1083421"> <code>1083421</code> <span class="muted small">probably the lot', page)

    def test_a_code_the_entry_already_carries_is_not_added_twice(self):
        page = self.link(self.tubes, "04038917133913").text
        self.assertIn("already carries this code", page)
        self.assertNotIn('action="/scan/link"', page)
        before = self.store.git("rev-parse", "HEAD")
        self.post(self.c, "/scan/link", {"rid": self.tubes, "code": ["04038917133913"]})
        self.assertEqual(self.store.git("rev-parse", "HEAD"), before)

    def test_only_people_who_may_edit_the_entry_can_add_a_code(self):
        bob = self.client("bob")
        page = self.link(self.tubes, self.NEW, c=bob).text
        self.assertIn("can edit", page)
        self.assertNotIn('action="/scan/link"', page)
        self.assertEqual(self.post(bob, "/scan/link", {"rid": self.tubes, "code": ["04022495251879"]}).status_code, 403)
        self.assertEqual(self.store.records[self.tubes]["fields"]["barcodes"], "4038917133913")
        self.assertEqual(self.post(self.client("root"), "/scan/link", {"rid": self.tubes, "code": ["04022495251879"]}).status_code, 303)

    def test_an_entry_without_a_barcode_field_or_unknown_is_refused(self):
        strain = self.create("alice", name="a strain")
        self.assertIn("has no barcode field", self.link(strain, self.NEW).text)
        self.assertEqual(self.post(self.c, "/scan/link", {"rid": strain, "code": ["04022495251879"]}).status_code, 403)
        self.assertIn('There is no entry <code class="rid">CS-999</code>', self.link("CS-999", self.NEW).text)
        self.assertEqual(self.post(self.c, "/scan/link", {"rid": "CS-999", "code": ["04022495251879"]}).status_code, 404)

    def test_the_form_token_is_required(self):
        r = self.post(self.c, "/scan/link", {"rid": self.tubes, "code": ["04022495251879"]}, token=False)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.store.records[self.tubes]["fields"]["barcodes"], "4038917133913")


if __name__ == "__main__":
    unittest.main()
