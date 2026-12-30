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

"""H143 - ``ContributorRole`` is a real Enum; disclaimer wording artifact gone.

Drift-recon found ``legal/contributors.py`` declared ``ContributorRole(str)``:
a plain ``str`` subclass used as a namespace of constants (not enumerable, not
iterable, no ``.value``, instances are just strings).  It is now a genuine
``str, enum.Enum`` (the same shape as ``RiskLevel``/``DonationTier``), with the
roster and the ``add_contributor`` default emitting plain string values.

``legal/disclaimer.py``'s master liability waiver named "DEEPMIND AI
ASSISTANTS" — a copy-paste leftover with no relationship to UmerOS.  It now
reads "AI ASSISTANTS".

Author:  Umer OS Project
License: GPL-3.0 (GNU General Public License v3)
"""
from __future__ import annotations

import ast
import enum
import json
import unittest
from pathlib import Path

from legal.contributors import (
    CANONICAL_CONTRIBUTORS,
    ContributorRecord,
    ContributorRegistry,
    ContributorRole,
)
from legal.disclaimer import (
    UMEROS_MASTER_DISCLAIMER_TEXT,
    DisclaimerRegistry,
    RiskLevel,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRIB_SRC = ROOT / "legal" / "contributors.py"
DISCLAIMER_SRC = ROOT / "legal" / "disclaimer.py"


class TestContributorRoleIsEnumH143(unittest.TestCase):
    def test_is_a_real_enum_subclass(self) -> None:
        self.assertTrue(issubclass(ContributorRole, enum.Enum))
        self.assertIsNot(ContributorRole, str)
        self.assertTrue(issubclass(ContributorRole, str))

    def test_members_are_enumerable_and_typed(self) -> None:
        members = list(ContributorRole)
        self.assertEqual(len(members), 6)
        self.assertTrue(all(isinstance(m, ContributorRole) for m in members))
        self.assertIn(ContributorRole.FOUNDER_AUTHOR, members)
        self.assertEqual(ContributorRole.COMMUNITY.value, "Community Contributor")
        self.assertEqual(ContributorRole.COMMUNITY.name, "COMMUNITY")

    def test_lookup_by_value_and_member_are_identity_equal(self) -> None:
        role = ContributorRole("Documentation & Standards")
        self.assertIs(role, ContributorRole.DOCUMENTATION)
        self.assertIs(ContributorRole["AI_PAIRING"], ContributorRole.AI_PAIRING)

    def test_str_mixin_keeps_json_payloads_plain(self) -> None:
        payload = json.dumps({"role": ContributorRole.COMMUNITY.value})
        json.loads(payload)
        self.assertEqual(json.loads(payload), {"role": "Community Contributor"})

    def test_no_member_value_is_silently_missing(self) -> None:
        for member in ContributorRole:
            self.assertTrue(member.value)
            self.assertEqual(ContributorRole(member.value), member)


class TestRosterEmitsPlainStringsH143(unittest.TestCase):
    def test_canonical_roster_roles_are_plain_str(self) -> None:
        reg = ContributorRegistry()
        roster = reg.list_contributors()
        self.assertGreaterEqual(len(roster), 3)
        for rec in roster:
            self.assertIs(type(rec.role), str, rec.name)
            self.assertTrue(rec.role)

    def test_roster_contains_known_role_values(self) -> None:
        values = {c.role for c in CANONICAL_CONTRIBUTORS}
        self.assertIn(ContributorRole.FOUNDER_AUTHOR.value, values)
        self.assertIn(ContributorRole.DOCUMENTATION.value, values)

    def test_add_contributor_default_is_plain_str(self) -> None:
        reg = ContributorRegistry()
        rec = reg.add_contributor("Default Role")
        self.assertIs(type(rec.role), str)
        self.assertEqual(rec.role, ContributorRole.COMMUNITY.value)

    def test_record_accepts_enum_member_or_plain_value(self) -> None:
        rec = ContributorRecord(
            name="X",
            role=ContributorRole.COMMUNITY.value,
            email_or_handle="",
            organization="I",
        )
        self.assertEqual(rec.role, "Community Contributor")
        self.assertIs(type(rec.role), str)

    def test_acknowledgements_render_role_values(self) -> None:
        md = ContributorRegistry().generate_acknowledgements_md()
        self.assertIn("- **Role:** Founder & Chief Architect", md)
        self.assertIn("- **Role:** Documentation & Standards", md)


class TestDisclaimerWordingH143(unittest.TestCase):
    def test_no_deepmind_artifact_in_master_text(self) -> None:
        self.assertNotIn("DEEPMIND", UMEROS_MASTER_DISCLAIMER_TEXT.upper())

    def test_ai_assistants_still_named_in_liability_clause(self) -> None:
        self.assertIn("AI ASSISTANTS", UMEROS_MASTER_DISCLAIMER_TEXT)
        line = next(
            l for l in UMEROS_MASTER_DISCLAIMER_TEXT.splitlines() if "ASSISTANTS" in l
        )
        self.assertIn("AUTHORS", line)
        self.assertIn("COPYRIGHT HOLDERS", line)

    def test_general_notice_carries_the_corrected_wording(self) -> None:
        general = DisclaimerRegistry.get_notice("general")
        self.assertNotIn("DEEPMIND", general.full_text.upper())
        self.assertIn("AI ASSISTANTS", general.full_text)

    def test_source_has_no_deepmind_literal(self) -> None:
        src = DISCLAIMER_SRC.read_bytes().decode("utf-8").upper()
        self.assertNotIn("DEEPMIND", src)


class TestSourceInvariantsH143(unittest.TestCase):
    def test_contributor_role_declared_as_str_enum_via_ast(self) -> None:
        tree = ast.parse(CONTRIB_SRC.read_bytes().decode("utf-8"))
        cls = next(
            n for n in tree.body
            if isinstance(n, ast.ClassDef) and n.name == "ContributorRole"
        )
        bases = [ast.unparse(b) for b in cls.bases]
        self.assertIn("enum.Enum", bases)
        self.assertIn("str", bases)

    def test_contributors_imports_enum(self) -> None:
        tree = ast.parse(CONTRIB_SRC.read_bytes().decode("utf-8"))
        imported = {
            a.name
            for n in tree.body if isinstance(n, ast.Import)
            for a in n.names
        }
        self.assertIn("enum", imported)

    def test_risklevel_still_a_str_enum(self) -> None:
        self.assertTrue(issubclass(RiskLevel, enum.Enum))
        self.assertEqual(RiskLevel.CRITICAL.value, "critical")


if __name__ == "__main__":
    unittest.main(verbosity=2)
