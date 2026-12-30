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

"""H272 - protocol config sinks reject unvalidated interpolation.

Drift-recon: the row named NFS/Samba generators.  The same module also fed
``module_name``/``comment`` into rsyncd.conf (and the config filename), plus
``vhost_domain``/``repo_name`` into filesystem paths.  All now go through
strict validators; comments reject newlines and Samba/rsync metacharacters.
"""
from __future__ import annotations

import pathlib
import tempfile
import unittest

from srv import protocols
from srv.protocols import (
    GitServiceHandler,
    RsyncServiceHandler,
    SambaNfsServiceHandler,
    WWWServiceHandler,
)


class TestValidConfigGeneration(unittest.TestCase):

    def test_nfs_export_line_accepts_known_clients_and_options(self):
        line = SambaNfsServiceHandler.generate_nfs_export_line("/srv/nfs/exports")
        self.assertTrue(line.endswith(" *(rw,sync,no_subtree_check)\n"), line)
        self.assertEqual(line.count("\n"), 1)
        for client in ("192.0.2.10", "192.0.2.0/24", "host.example.com", "*"):
            result = SambaNfsServiceHandler.generate_nfs_export_line("/srv/nfs/exports", client, "ro,sync")
            self.assertIn(f"{client}(ro,sync)", result)
            self.assertEqual(result.count("\n"), 1)

    def test_samba_section_is_a_single_sanitised_section(self):
        section = SambaNfsServiceHandler.generate_samba_share_section(
            "public", "/srv/samba/public", "Public share"
        )
        self.assertTrue(section.startswith("[public]\n"))
        self.assertEqual(section.count("["), 1)
        self.assertIn("comment = Public share", section)
        self.assertEqual(section.count("\n"), 7)

    def test_rsync_conf_and_git_and_vhost_still_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            conf = RsyncServiceHandler.generate_rsyncd_conf(base, "packages")
            self.assertIn("[packages]", conf)
            self.assertTrue((base / "conf" / "packages.conf").exists())
            repo = GitServiceHandler.create_bare_repository(base, "demo")
            self.assertEqual(repo.name, "demo.git")
            vhost = WWWServiceHandler.setup_vhost(base, "example.com")
            self.assertTrue((vhost["document_root"] / "index.html").exists())


class TestConfigInjectionRefused(unittest.TestCase):

    def test_nfs_client_injection_refused(self):
        bad_clients = (
            "(rw,no_root_squash)",
            "* /evil *(rw)",
            "10.0.0.0/24\n/evil *(rw)",
            "host.example.com;rm -rf /",
            "host..example.com",
        )
        for client in bad_clients:
            with self.subTest(client=client), self.assertRaises(ValueError):
                SambaNfsServiceHandler.generate_nfs_export_line("/srv/nfs/exports", client)

    def test_nfs_options_injection_refused(self):
        for options in ("", "rw;touch /tmp/x", "rw,no_root_squash),/evil *(rw", "rw\n/tmp *(rw)"):
            with self.subTest(options=options), self.assertRaises(ValueError):
                SambaNfsServiceHandler.generate_nfs_export_line("/srv/nfs/exports", "*", options)

    def test_samba_section_name_injection_refused(self):
        for name in ("pub]\n[evil", "../evil", "a b", "share\npath=/etc", "a\\b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                SambaNfsServiceHandler.generate_samba_share_section(name, "/srv/samba/x")

    def test_samba_comment_injection_refused(self):
        for comment in ("ok\n[evil]\npath=/etc", "%S", "a\\b", "x\r\n[evil]"):
            with self.subTest(comment=comment), self.assertRaises(ValueError):
                SambaNfsServiceHandler.generate_samba_share_section("public", "/srv/samba/x", comment)

    def test_rsync_module_and_comment_injection_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = pathlib.Path(tmp)
            base = parent / "srv"
            base.mkdir()
            for name in ("packages]\n[evil", "../../etc", "a b"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    RsyncServiceHandler.generate_rsyncd_conf(base, name)
            for comment in ("ok\n[evil]", "%S"):
                with self.subTest(comment=comment), self.assertRaises(ValueError):
                    RsyncServiceHandler.generate_rsyncd_conf(base, "packages", comment)
            # A rejected "../../etc" module must not materialise outside base.
            self.assertFalse((parent / "etc").exists())

    def test_vhost_and_repo_name_traversal_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            for bad in ("../../etc", "a/b", "<script>", "."):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        WWWServiceHandler.setup_vhost(base, bad)
                    with self.assertRaises(ValueError):
                        GitServiceHandler.create_bare_repository(base, bad)
            self.assertEqual(list(base.iterdir()), [])

    def test_helpers_reject_dangerous_input_directly(self):
        with self.assertRaises(ValueError):
            protocols._validate_config_text("ok\n[evil]", "comment")
        with self.assertRaises(ValueError):
            protocols._validate_config_name("x]y", "name")
        with self.assertRaises(ValueError):
            protocols._validate_nfs_client("(rw)")
        with self.assertRaises(ValueError):
            protocols._validate_nfs_options("rw,evil")


if __name__ == "__main__":
    unittest.main()
