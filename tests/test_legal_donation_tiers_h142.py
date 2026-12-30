# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""H142 - ``DonationTier`` labels agree with the USD threshold logic.

The enum advertised SILVER as "$50+" and BACKER as "$10+" while the code
assigned them at >=500 and >=100, and PLATINUM had no numeric threshold.  The
labels are now aligned to the real thresholds and both derive from a single
``TIER_THRESHOLDS_USD`` table via ``tier_for_amount()``, with a module
``_selftest()`` guarding the invariant.

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import re
import unittest

from legal.donations import (
    DonationTier,
    DonationsManager,
    TIER_THRESHOLDS_USD,
    _selftest,
    tier_for_amount,
)


class TestDonationTierLabelsH142(unittest.TestCase):
    def test_every_label_matches_threshold_table(self) -> None:
        self.assertEqual(set(TIER_THRESHOLDS_USD), set(DonationTier))
        for tier, minimum in TIER_THRESHOLDS_USD.items():
            with self.subTest(tier=tier.name):
                m = re.search(r"\$+([\d,]+)\+", tier.value)
                self.assertIsNotNone(m, tier.value)
                self.assertEqual(int(m.group(1).replace(",", "")), minimum)
        self.assertTrue(_selftest())

    def test_no_stale_misleading_labels(self) -> None:
        joined = " | ".join(t.value for t in DonationTier)
        self.assertNotIn("$50+", joined)
        self.assertNotIn("$10+", joined)
        self.assertNotIn("No Limites", joined)

    def test_boundary_assignment(self) -> None:
        cases = [
            (0.99, DonationTier.COMMUNITY),
            (1, DonationTier.COMMUNITY),
            (99.99, DonationTier.COMMUNITY),
            (100, DonationTier.BACKER),
            (499.99, DonationTier.BACKER),
            (500, DonationTier.SILVER),
            (2499.99, DonationTier.SILVER),
            (2500, DonationTier.GOLD),
            (9999.99, DonationTier.GOLD),
            (10000, DonationTier.PLATINUM),
        ]
        for amount, expected in cases:
            with self.subTest(amount=amount):
                self.assertEqual(tier_for_amount(amount), expected)

    def test_add_donation_and_sponsor_wall(self) -> None:
        mgr = DonationsManager()
        rec = mgr.add_donation("Test Backer", 120)
        self.assertEqual(rec.tier, DonationTier.BACKER)
        self.assertIn("$100+", rec.tier.value)
        rec2 = mgr.add_donation("Test Silver", 500)
        self.assertEqual(rec2.tier, DonationTier.SILVER)
        self.assertIn("$500+", rec2.tier.value)
        md = mgr.generate_sponsors_md()
        self.assertIn("**Test Backer** [Project Backer ($100+)]", md)
        self.assertIn("**Test Silver** [Silver Sponsor ($500+)]", md)


if __name__ == "__main__":
    unittest.main()
