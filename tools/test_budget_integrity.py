# -*- coding: utf-8 -*-
"""Offline budget delivery regression."""
import copy
import unittest

from pricing import format_budget_range
from gen_roadbook import r_cost

from budget_integrity import notes_issues, ticket_budget_issues, visible_budget_issue


class BudgetIntegrityTest(unittest.TestCase):
    def setUp(self):
        self.d = {
            "tickets": [{"id": "t001"}],
            "days": [{"slots": [{"id": "d1s1", "type": "spot", "ref": "t001"},
                                {"id": "d1s2", "type": "spot"},
                                {"id": "d1s3", "type": "meal"}]}],
            "expenses": [{"id": "e001", "ref": "t001", "tier": "主选",
                          "category": "门票", "verify_status": "estimated"}],
        }
        self.summary = {"total": [2000, 2000], "quote": "JPY"}

    def test_main_must_still_exist(self):
        self.assertEqual(ticket_budget_issues(self.d), [])
        self.d["days"][0]["slots"][0].pop("ref")
        self.assertIn("未挂接", ticket_budget_issues(self.d)[0][1])
        self.d["expenses"][0].pop("ref")
        self.assertIn("关联", ticket_budget_issues(self.d)[0][1])

    def test_optional_conflict_and_noncounted_rows(self):
        self.d["tickets"][0]["billing"] = {"optional": True, "reason": "可能替换"}
        self.assertIn("可选", ticket_budget_issues(self.d)[0][1])
        for overrides in ({"tier": "备选"}, {"tier": "可选"}, {"verify_status": "pending"},
                          {"inclusion": {"included_in": "e002"}}):
            d = copy.deepcopy(self.d)
            d["expenses"][0].update(overrides)
            self.assertEqual(ticket_budget_issues(d), [])

    def test_combo_covers_real_main_spots(self):
        self.d["days"][0]["slots"][0].pop("ref")
        ticket = self.d["tickets"][0]
        ticket["covered_slot_ids"] = ["d1s1", "d1s2"]
        ticket["applicability"] = {"combo": "两个景点的当天联票"}
        self.assertEqual(ticket_budget_issues(self.d), [])
        for bad_ref in ("d1s3", "d9s1"):
            ticket["covered_slot_ids"].append(bad_ref)
            self.assertTrue(ticket_budget_issues(self.d))
            ticket["covered_slot_ids"].pop()

    def html(self, n, c, extra=""):
        card = ('<div class="stat"><div class="n">%s</div><div class="l">'
                '合计 %s（2 人分摊）</div></div>' % (n, c))
        return '<main><section id="cost">' + card + extra + '</section></main>'

    def test_fixed_and_variable_amounts(self):
        for lo, hi, expected in [(580, 580, "580"), (0, 0, "0"), (5.5, 5.50, "5.5"),
                                 (0.1 + 0.2, 0.3, "0.3"), (0, 18, "0~18"),
                                 (10.49, 10.51, "10.49~10.51"), (726, 942, "726~942")]:
            with self.subTest(lo=lo, hi=hi):
                self.assertEqual(format_budget_range(lo, hi), expected)

    def test_budget_cards_in_both_languages(self):
        for lang, category in [("zh", "住宿"), ("en", "Lodging")]:
            for low, high, total, per in [(580, 580, "580", "290"),
                                           (101, 101, "101", "50.5"),
                                           (100, 100.4, "100~100.4", "50~50.2")]:
                with self.subTest(lang=lang, total=total):
                    row = dict(tier="主选", category="住宿", amount_min=low, amount_max=high,
                               currency="CNY", unit="每晚", label="Room", verify_status="estimated")
                    book = {"meta": {"lang": lang, "pax": {"adults": 2}},
                            "expenses": [row, dict(row, tier="备选", amount_min=35, amount_max=35)]}
                    html = r_cost(book)
                    for value in (total, per):
                        self.assertIn('<div class="n">%s</div>' % value, html)
                    self.assertIn(category + " " + total + " ", html)
                    self.assertIn("<td>" + total + "</td>", html)
                    self.assertIn("35 CNY", html)
                    self.assertNotIn("35~35", html)

    def test_visible_amount_currency_and_decimal(self):
        self.assertIsNone(visible_budget_issue(self.summary, self.html("2000", "JPY")))
        for amount, cur in (("3200", "JPY"), ("2000", "CNY"), ("2000~2000", "JPY")):
            self.assertIn("不一致", visible_budget_issue(self.summary, self.html(amount, cur)))
        frac = {"total": [10.49, 11.01], "quote": "USD"}
        self.assertIsNone(visible_budget_issue(frac, self.html("10.49~11.01", "USD")))

    def test_missing_duplicate_or_outside_cost_are_not_pass(self):
        outside = self.html("2000", "JPY").replace('id="cost"', 'id="overview"')
        self.assertIn("仅有一张", visible_budget_issue(self.summary, outside))
        duplicate = self.html("2000", "JPY", '<div class="stat"><div class="n">3200</div>'
                                                  '<div class="l">合计 JPY</div></div>')
        self.assertIn("实际 2 张", visible_budget_issue(self.summary, duplicate))


    def test_free_text_footer_cannot_supply_amount(self):
        for key in ("budget_tail_note", "optional_note"):
            for bad in ("总计 6,800 JPY", "６，８００日元", "六千八百日元", "六千八百",
                        "小计 6800", "金额 &#54; &yen;", "<b>合计</b>", 6800):
                with self.subTest(key=key, bad=bad):
                    self.assertEqual(notes_issues({"meta": {key: bad}})[0][0], "meta."+key)
        self.assertEqual(notes_issues({"meta": {"budget_tail_note":
                        "这里只计两张成人常设票；车费、餐饮和住宿未计。[S4]"}}), [])

    def test_visible_budget_rejects_second_amount_anywhere_in_cost(self):
        base = self.html("2000", "JPY", "<p>只计常设票；其余另核。</p>")
        expected = base.split('<section id="cost">', 1)[1].split("</section>", 1)[0]
        self.assertIsNone(visible_budget_issue(self.summary, base, expected))
        for tampered in (
            base.replace("</section>", "<p>两人实际合计 6,800 JPY。</p></section>"),
            base.replace("只计常设票；其余另核。", "合计六千八百日元"),
            base.replace("只计常设票；其余另核。", ""),
        ):
            self.assertIn("不是已验收", visible_budget_issue(self.summary, tampered, expected))


if __name__ == "__main__":
    unittest.main(verbosity=2)
