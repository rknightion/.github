"""Tests for vended/privacy/sweep, run against throwaway git repositories.

    uv run --locked python -m unittest discover -s scripts/privacy -p 'test_*.py'

Identifiers are assembled at run time so this file never holds one the sweep would report.
PRIVACY_SWEEP_SCRIPT points the suite at another copy of the sweep (used to show a test red).
"""

import codecs
import gzip
import importlib.machinery
import importlib.util
import json
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SWEEP = Path(os.environ.get("PRIVACY_SWEEP_SCRIPT") or ROOT / "vended" / "privacy" / "sweep")

AT, DOT = "@", "."
EMAIL = "someone" + AT + "corp-mail" + DOT + "io"
PUBLIC_IP = DOT.join(["8", "8", "4", "4"])
LAN_IP = DOT.join(["192", "168", "1", "20"])
TOKEN = "gh" + "p_" + "A" * 36
PEM = "-----BEG" + "IN "
CERTIFICATE = PEM + "CERTIFICATE-----"
CRL = PEM + "X509 CRL-----"
PRIVATE_KEY = PEM + "PRIVATE KEY-----"
PEM_RULE = "pattern:identifier-patterns.txt:37"
MAILBOX = "someone" + AT + "gma" + "il" + DOT + "com"
WORKFLOW = ROOT / ".github" / "workflows" / "privacy-sweep.yml"
EXEMPT = ".github/privacy/exempt.txt"
SPEC = "spec/openapi.json.gz"
ALL_CLASSES = "email,address,public-pem"
F = "finding: "  # every finding line starts with this


class Repo:
    """A throwaway repository with one base commit on main."""

    def __init__(self, scratch):
        self.path = Path(scratch) / "repo"
        self.path.mkdir()
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "PRIVACY_SWEEP_GH": str(Path(scratch) / "no-gh"),
        }
        self.git("init", "-q", "-b", "main")
        self.write("README.md", "hello\n")
        self.commit("base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        done = subprocess.run(
            [
                "git",
                "-c",
                "user.name=export",
                "-c",
                "user.email=export" + AT + "example.com",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=self.path,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if done.returncode != 0:
            raise AssertionError(f"git {args} failed: {done.stderr}")
        return done.stdout

    def write(self, name, content):
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        (target.write_bytes if isinstance(content, bytes) else target.write_text)(content)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def sweep(self, *args, script=SWEEP):
        done = subprocess.run(
            [sys.executable, "-I", str(script), *args],
            cwd=self.path,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        return done.returncode, done.stdout, done.stderr


def load_sweep(name):
    loader = importlib.machinery.SourceFileLoader(name, str(SWEEP))
    # The 3.15 stub's LoaderProtocol still requires the removed load_module method.
    spec = importlib.util.spec_from_loader(name, loader)  # ty: ignore[invalid-argument-type]
    if spec is None:
        raise ImportError("cannot load the standalone sweep fixture target")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class SweepCase(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.scratch)
        self.repo = Repo(self.scratch)

    def branch_sweep(self, *extra):
        return self.repo.sweep("--base", self.repo.base, *extra)


class SweepTest(SweepCase):
    def assert_finding(self, result, path, rule, secret):
        code, out, err = result
        self.assertEqual(code, 1, out + err)
        self.assertTrue(
            any(
                line.startswith(F + path + ":") and line.endswith(": " + rule)
                for line in out.splitlines()
            ),
            out,
        )
        self.assertNotIn(secret, out + err)

    def test_clean_diff_passes(self):
        self.repo.write(
            "notes.md", "a plain line\nmail admin" + AT + "example.com about 192.0.2.10\n"
        )
        self.repo.commit("clean")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 0, out + err)
        self.assertEqual(out, "")

    def test_python_314_cannot_sweep(self):
        # Hosted tests run on 3.15. Set the reported version only in the CLI subprocess.
        launcher = "old-python.py"
        self.repo.write(
            launcher,
            "import runpy, sys\n"
            "sys.version_info = (3, 14, 0, 'final', 0)\n"
            f"runpy.run_path({str(SWEEP)!r}, run_name='__main__')\n",
        )
        code, out, err = self.repo.sweep("--files", "README.md", script=self.repo.path / launcher)
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("Python 3.15 or newer is required; nothing was swept", err)

    def test_email_found_with_position(self):
        self.repo.write("notes.md", "first\ncontact " + EMAIL + "\n")
        self.repo.commit("email")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + "notes.md:2:9: email")
        self.assertNotIn(EMAIL, out + err)

    def test_email_after_nul_byte_found(self):
        self.repo.write("blob.dat", b"head\x00tail " + EMAIL.encode() + b"\n")
        self.repo.commit("nul")
        self.assert_finding(self.branch_sweep(), "blob.dat", "email", EMAIL)

    def test_email_in_minus_diff_file_found(self):
        self.repo.write(".gitattributes", "*.txt -diff\n")
        self.repo.write("hidden.txt", "reach " + EMAIL + "\n")
        self.repo.commit("attribute and file in one change")
        self.assert_finding(self.branch_sweep(), "hidden.txt", "email", EMAIL)

    def test_public_address_found_private_only_when_strict(self):
        self.repo.write("net.md", "dns " + PUBLIC_IP + "\nlan " + LAN_IP + "\n")
        self.repo.commit("addresses")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + "net.md:1:5: address")
        code, out, err = self.branch_sweep("--strict-addresses")
        self.assertEqual(
            out.strip().splitlines(), [F + "net.md:1:5: address", F + "net.md:2:5: address"]
        )
        self.assertNotIn(PUBLIC_IP, out + err)
        self.assertNotIn(LAN_IP, out + err)

    def test_version_strings_not_addresses(self):
        self.repo.write(
            "deps.txt", f"pkg=={PUBLIC_IP}\nv{PUBLIC_IP}\nversion: {PUBLIC_IP}\n{PUBLIC_IP}.1\n"
        )
        self.repo.commit("versions")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 0, out + err)

    def test_repo_allowlist_suppresses(self):
        self.repo.write("net.md", "modem default " + PUBLIC_IP + " and " + EMAIL + "\n")
        self.repo.commit("documented defaults")
        self.assertEqual(self.branch_sweep()[0], 1)
        self.repo.write(
            ".github/privacy/allow.txt",
            "# documented vendor defaults\n" + PUBLIC_IP + "\n" + EMAIL.upper() + "\n",
        )
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 0, out + err)
        # --no-repo-files ignores the working tree's allow file, as CI does.
        self.assertEqual(self.branch_sweep("--no-repo-files")[0], 1)

    def test_explicit_allow_file(self):
        self.repo.write("net.md", "dns " + PUBLIC_IP + "\n")
        self.repo.commit("public")
        allow = Path(self.scratch) / "allow.txt"
        allow.write_text(PUBLIC_IP + "\n")
        code, out, err = self.branch_sweep("--no-repo-files", "--allow", str(allow))
        self.assertEqual(code, 0, out + err)

    def test_allow_spans_hold_when_lowercasing_changes_length(self):
        # "\u0130".lower() is two characters, so spans taken from lowercased text drift.
        self.repo.write("net.md", "\u0130\u0130\u0130 dns " + PUBLIC_IP + "\n")
        self.repo.commit("dotted capitals")
        allow = Path(self.scratch) / "allow.txt"
        allow.write_text(PUBLIC_IP + "\n")
        code, out, err = self.branch_sweep("--no-repo-files", "--allow", str(allow))
        self.assertEqual(code, 0, out + err)

    def allow_sweep(self, content, allow_bytes):
        if (
            not (self.repo.path / "net.md").is_file()
            or (self.repo.path / "net.md").read_text() != content
        ):
            self.repo.write("net.md", content)
            self.repo.commit("allow probe")
        allow = Path(self.scratch) / "allow.txt"
        allow.write_bytes(allow_bytes)
        return self.branch_sweep("--no-repo-files", "--allow", str(allow))

    def test_allow_entry_hidden_behind_a_line_separator_cannot_sweep(self):
        # str.splitlines() also breaks on \v, \f, \x1c-\x1e, \x85 and U+2028/2029, so one visible line
        # carried a second, unseen allow entry.
        for separator in ("\v", "\f", "\x1c", "\x85", "\u2028"):
            code, out, err = self.allow_sweep(
                "dns " + PUBLIC_IP + "\n",
                ("vendor default" + separator + PUBLIC_IP + "\n").encode(),
            )
            self.assertEqual(code, 2, (repr(separator), out, err))
            self.assertIn("allow", err)

    def test_allow_carriage_return_inside_a_line_cannot_sweep(self):
        cr, lf = bytes([13]), bytes([10])
        entry = PUBLIC_IP.encode()
        bad = {
            "a second entry": b"vendor default" + cr + entry + lf,
            "after a comment": b"# note" + cr + entry + lf,
            "before CRLF": entry + cr + cr + lf,
            "at the end of the file": entry + cr,
        }
        for label, data in bad.items():
            with self.subTest(label):
                code, out, err = self.allow_sweep("dns " + PUBLIC_IP + "\n", data)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("allow", err)
                self.assertIn("carriage return", err)
        # CRLF line endings stay valid.
        code, out, err = self.allow_sweep(
            "dns " + PUBLIC_IP + "\n", b"# note" + cr + lf + entry + cr + lf
        )
        self.assertEqual((code, out), (0, ""), err)

    def test_indented_comment_in_allow_file_cannot_sweep(self):
        code, out, err = self.allow_sweep(
            "dns " + PUBLIC_IP + "\n", ("  # note\n" + PUBLIC_IP + "\n").encode()
        )
        self.assertEqual(code, 2, out + err)

    def test_allow_folds_ascii_case_only(self):
        # Unicode case folding reads U+017F (long s) as s, so the allowed address matched text holding a
        # different address, one letter shorter, and hid it.
        code, out, err = self.allow_sweep(
            "contact \u017f" + EMAIL[1:] + "\n", (EMAIL + "\n").encode()
        )
        self.assertEqual((code, out.strip()), (1, F + "net.md:1:10: email"), err)
        code, out, err = self.allow_sweep(
            "contact " + EMAIL.upper() + "\n", (EMAIL + "\n").encode()
        )
        self.assertEqual(code, 0, out + err)

    def test_overlapping_allow_entries_never_combine(self):
        # Each finding must lie inside one occurrence of one entry; two entries that overlap or touch and
        # together cover the finding do not suppress it.
        half, rest = EMAIL[:12], EMAIL[8:]
        code, out, err = self.allow_sweep(
            "contact " + EMAIL + "\n", (half + "\n" + rest + "\n").encode()
        )
        self.assertEqual((code, out.strip()), (1, F + "net.md:1:9: email"), err)

    def test_overlapping_occurrences_of_one_entry_each_allow(self):
        # An entry that occurs twice, overlapping, allows a finding inside the second occurrence too.
        entry = EMAIL + " " + EMAIL
        code, out, err = self.allow_sweep(
            "x " + entry + " " + EMAIL + "\n", (entry + "\n").encode()
        )
        self.assertEqual((code, out.strip()), (0, ""), out + err)

    def test_repo_patterns_file_applied(self):
        self.repo.write(".github/privacy/patterns.txt", "# local names\nwidget-hos[t]-[0-9]+\n")
        self.repo.commit("patterns")
        base = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.write("inventory.md", "runs on WIDGET-host-42\n")
        self.repo.commit("host")
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + "inventory.md:1:9: pattern:patterns.txt:2")
        self.assertNotIn("host-42", (out + err).lower())

    def test_extra_patterns_flag_applied(self):
        extra = Path(self.scratch) / "extra.txt"
        extra.write_text("internal-nam[e]\n")
        self.repo.write("a.md", "an internal-name here\n")
        self.repo.commit("name")
        self.assertEqual(self.branch_sweep("--patterns", str(extra))[0], 1)

    def test_credential_shape_found(self):
        self.repo.write("config.env", "TOKEN=" + TOKEN + "\n")
        self.repo.commit("token")
        self.assert_finding(
            self.branch_sweep(),
            "config.env",
            "pattern:identifier-patterns.txt:" + self.default_line("gh[pousr]_"),
            TOKEN,
        )

    def default_line(self, prefix):
        lines = (SWEEP.parent / "identifier-patterns.txt").read_text().splitlines()
        return str(next(n for n, line in enumerate(lines, 1) if line.startswith(prefix)))

    def test_staged(self):
        self.repo.write("staged.md", "x " + EMAIL + "\n")
        self.repo.git("add", "staged.md")
        self.assert_finding(self.repo.sweep("--staged"), "staged.md", "email", EMAIL)

    def test_files_reads_binary(self):
        self.repo.write("blob.bin", b"\x00\xff\xfe " + EMAIL.encode() + b"\n")
        self.assert_finding(self.repo.sweep("--files", "blob.bin"), "blob.bin", "email", EMAIL)

    # File names (a), UTF-16 and NUL-heavy content (b), underscore boundary (c) ---------------------

    def test_added_file_name_is_swept(self):
        name = "hosts-" + PUBLIC_IP + ".md"
        self.repo.write(name, "nothing here\n")
        self.repo.commit("named")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + name + ":0:0: address (file name)")

    def test_control_characters_in_a_path_are_escaped(self):
        name = "x\n::error::y-" + PUBLIC_IP + ".md"
        self.repo.write(name, "nothing here\n")
        self.repo.commit("crafted")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.count("\n"), 1, out)
        self.assertIn("x\\x0a::error::y-", out)

    def test_no_finding_line_starts_a_workflow_command(self):
        name = "::error::y-" + PUBLIC_IP + ".md"
        self.repo.write(name, "contact " + EMAIL + "\n")
        self.repo.commit("crafted")
        for result in (self.branch_sweep(), self.repo.sweep("--files", name)):
            code, out, err = result
            self.assertEqual(code, 1, out + err)
            self.assertTrue(out.strip(), out)
            self.assertFalse(
                any(line.lstrip().startswith("::") for line in (out + err).splitlines()), out + err
            )

    def test_empty_added_file_name_is_swept(self):
        name = "contact-" + EMAIL + ".txt"
        self.repo.write(name, "")
        self.repo.commit("empty")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + name + ":0:0: email (file name)")

    def test_renamed_to_file_name_is_swept(self):
        self.repo.git("mv", "README.md", "notes-" + PUBLIC_IP + ".md")
        self.repo.commit("rename")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertIn(":0:0: address (file name)", out)
        self.repo.git("mv", "notes-" + PUBLIC_IP + ".md", "README.md")
        self.assertEqual(self.repo.sweep("--staged")[0], 0)

    def test_modified_file_name_is_not_a_new_finding(self):
        name = "hosts-" + PUBLIC_IP + ".md"
        self.repo.write(name, "one\n")
        self.repo.commit("named")
        base = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.write(name, "one\ntwo\n")
        self.repo.commit("edit")
        self.assertEqual(self.repo.sweep("--base", base)[0], 0)

    def test_utf16_with_bom_is_decoded_and_swept(self):
        self.repo.write("notes.txt", ("first\ncontact " + EMAIL + "\n").encode("utf-16"))
        self.repo.commit("utf-16")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 1, out + err)
        self.assertEqual(out.strip(), F + "notes.txt:2:9: email")
        self.assertNotIn(EMAIL, out + err)
        code, out, err = self.repo.sweep("--files", "notes.txt")
        self.assertEqual((code, out.strip()), (1, F + "notes.txt:2:9: email"), err)

    def test_utf16_bom_over_utf8_bytes_is_swept_raw_too(self):
        # A UTF-16 byte order mark in front of UTF-8 bytes of even length decodes without error into
        # unrelated CJK text, so the decoded view alone sweeps clean; the raw bytes still carry the email.
        for bom in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
            content = bom + ("first\ncontact " + EMAIL + "!\n").encode()
            self.assertEqual(len(content) % 2, 0)
            content.decode("utf-16")  # proves the crafted bytes decode, so the BOM path is taken
            self.repo.write("crafted.txt", content)
            self.repo.commit("crafted " + bom.hex())
            for result in (self.branch_sweep(), self.repo.sweep("--files", "crafted.txt")):
                code, out, err = result
                self.assertEqual(code, 1, out + err)
                self.assertEqual(out.strip().splitlines(), [F + "crafted.txt:2:9: email"], out)
                self.assertNotIn(EMAIL, out + err)

    def test_nul_heavy_without_bom_is_swept_with_nuls_stripped(self):
        self.repo.write("notes.txt", ("contact " + EMAIL + "\n").encode("utf-16-le"))
        self.repo.commit("utf-16 no bom")
        for result in (self.branch_sweep(), self.repo.sweep("--files", "notes.txt")):
            code, out, err = result
            self.assertEqual(code, 1, out + err)
            self.assertIn("notes.txt:1:", out)
            self.assertIn(": email", out)
            self.assertNotIn(EMAIL, out + err)

    def test_edit_to_utf16_bom_file_with_few_nul_added_bytes_is_decoded(self):
        # The added rows are mostly CJK (no NUL bytes), so they alone are far under the NUL threshold
        # and carry no byte order mark; only the blob says this is UTF-16.
        self.repo.write("notes.txt", codecs.BOM_UTF16_LE + ("first line\n" * 3).encode("utf-16-le"))
        self.repo.commit("utf-16 base")
        base = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.write(
            "notes.txt",
            codecs.BOM_UTF16_LE
            + ("first line\n" * 3 + "中文" * 200 + " " + EMAIL + "\n").encode("utf-16-le"),
        )
        self.repo.commit("append cjk and an email")
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual((code, out.strip()), (1, F + "notes.txt:4:402: email"), err)
        self.assertNotIn(EMAIL, out + err)

    def test_reserved_names_are_allowed(self):
        for host in ("host.test", "host.invalid", "host.localhost", "a.b.test"):
            self.repo.write("reserved.txt", "mail a" + AT + host + "\n")
            self.repo.commit("reserved " + host)
            self.assertEqual(self.branch_sweep()[0], 0, host)

    def test_a_name_that_only_starts_like_a_reserved_one_is_found(self):
        self.repo.write("reserved.txt", "mail a" + AT + "host.testing\n")
        self.repo.commit("not reserved")
        self.assert_finding(self.branch_sweep(), "reserved.txt", "email", "a" + AT + "host.testing")

    def gz(self, text):
        return gzip.compress(text.encode(), mtime=0)

    def test_gzip_files_mode_is_decompressed_and_swept(self):
        self.repo.write("snap.sql.gz", self.gz("first\ncontact " + EMAIL + "\n"))
        self.repo.commit("gz")
        code, out, err = self.repo.sweep("--files", "snap.sql.gz")
        self.assertEqual((code, out.strip()), (1, F + "snap.sql.gz:2:9: email"), err)
        self.assertNotIn(EMAIL, out + err)

    def test_gzip_of_clean_text_passes(self):
        self.repo.write("snap.sql.gz", self.gz("create table t (id int);\n" * 200))
        self.repo.commit("clean gz")
        for result in (self.branch_sweep(), self.repo.sweep("--files", "snap.sql.gz")):
            self.assertEqual(result[0], 0, result)

    def test_gzip_is_judged_by_content_not_by_file_name(self):
        self.repo.write("plain.gz", "contact " + EMAIL + "\n")
        self.repo.commit("text named gz")
        self.assertEqual(self.repo.sweep("--files", "plain.gz")[0], 1)

    def test_gzip_with_a_later_member_is_swept(self):
        self.repo.write("two.gz", self.gz("clean\n") + self.gz("contact " + EMAIL + "\n"))
        self.repo.commit("two members")
        self.assertEqual(self.repo.sweep("--files", "two.gz")[0], 1)

    def test_truncated_gzip_cannot_sweep(self):
        whole = self.gz("a long line of text " * 500)
        self.repo.write("cut.gz", whole[: len(whole) // 2])
        self.repo.commit("cut")
        for result in (self.branch_sweep(), self.repo.sweep("--files", "cut.gz")):
            self.assertEqual(result[0], 2, result)
            self.assertIn("not readable gzip", result[2])

    def test_gzip_followed_by_garbage_cannot_sweep(self):
        self.repo.write("junk.gz", self.gz("clean\n") + b"garbage")
        self.repo.commit("junk")
        self.assertEqual(self.repo.sweep("--files", "junk.gz")[0], 2)

    def test_gzip_over_the_cap_cannot_sweep(self):
        module = load_sweep("sweep_under_test")
        self.enterContext(mock.patch.object(module, "GZIP_CAP", 100))
        with self.assertRaises(module.CannotSweep):
            module.line_views(self.gz("x" * 101), "big.gz")
        module.line_views(self.gz("x" * 100), "fits.gz")

    def gz_fields(self, payload, name=b"", comment=b"", extra=b""):
        """One gzip member with FNAME, FCOMMENT and FEXTRA as asked."""
        flags = (4 if extra else 0) | (8 if name else 0) | (16 if comment else 0)
        head = b"\x1f\x8b\x08" + bytes([flags]) + b"\0\0\0\0\x02\xff"
        if extra:
            head += len(extra).to_bytes(2, "little") + extra
        if name:
            head += name + b"\0"
        if comment:
            head += comment + b"\0"
        return head + self.gz(payload)[10:]

    def test_gzip_header_fields_are_swept(self):
        secret = EMAIL.encode()
        for blob in (
            self.gz_fields("clean\n", name=secret),
            self.gz_fields("clean\n", comment=secret),
            self.gz_fields("clean\n", extra=secret),
            self.gz("clean\n") + self.gz_fields("clean\n", name=secret),
        ):
            self.repo.write("dump.gz", blob)
            self.repo.git("add", "-A")
            for result in (self.repo.sweep("--files", "dump.gz"), self.repo.sweep("--staged")):
                self.assertEqual(result[0], 1, result)
                self.assertNotIn(EMAIL, result[1] + result[2])

    def test_gzip_with_a_header_field_checksum_is_read(self):
        blob = bytearray(self.gz_fields("contact " + EMAIL + "\n", name=b"n"))
        blob[3] |= 2  # FHCRC: two checksum bytes follow the fields
        end = blob.index(b"n\0") + 2
        crc = zlib.crc32(bytes(blob[:end])) & 0xFFFF
        self.repo.write("crc.gz", bytes(blob[:end]) + crc.to_bytes(2, "little") + bytes(blob[end:]))
        self.assertEqual(self.repo.sweep("--files", "crc.gz")[0], 1)

    def test_diff_gzip_hunk_without_header_is_swept_whole(self):
        # Only the middle line of the header comment changes, so the added row holds neither the magic
        # nor a NUL; the email is in the payload, which no added row holds.
        def blob(middle):
            return self.gz_fields("contact " + EMAIL + "\n", comment=b"a\n" + middle + b"\nb")

        self.repo.write("snap.gz", blob(b"one"))
        self.repo.commit("gz base")
        base = self.repo.git("rev-parse", "HEAD").strip()
        self.repo.write("snap.gz", blob(b"two"))
        self.repo.commit("edit a comment line")
        added = subprocess.run(
            ["git", "diff", "--text", "--unified=0", base, "HEAD"],
            cwd=self.repo.path,
            capture_output=True,
            check=False,
        ).stdout
        self.assertEqual(
            [r for r in added.split(b"\n") if r.startswith(b"+") and not r.startswith(b"+++")],
            [b"+two"],
        )
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual(code, 1, out + err)
        self.assertNotIn(EMAIL, out + err)

    def test_path_alias_does_not_pick_another_blob(self):
        # Two names that read the same once undecodable bytes are replaced; the gzip must not stand in for the text.
        self.repo.write("notes" + chr(0xFFFD) + ".txt", self.gz("clean\n"))
        self.repo.commit("base with the gzip")
        base = self.repo.git("rev-parse", "HEAD").strip()
        try:
            (self.repo.path / os.fsdecode(b"notes\xff.txt")).write_text("contact " + EMAIL + "\n")
        except OSError:
            self.skipTest("the file system refuses a non-UTF-8 name")
        self.repo.commit("text at the other name")
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual(code, 1, out + err)

    def test_staged_stage_like_path_does_not_pick_another_blob(self):
        self.repo.write("notes.txt", self.gz("clean\n"))
        self.repo.write("0:notes.txt", "first\ncontact " + EMAIL + "\n")
        self.repo.git("add", "-A")
        code, out, err = self.repo.sweep("--staged")
        self.assertEqual(code, 1, out + err)
        self.assertIn("0:notes.txt:2:9: email", out)

    def test_reserved_label_counts_only_before_a_known_end(self):
        goes_on = [
            ".xn--p1ai",
            "_y.com",
            ".1com",
            chr(0xE9) + ".com",
            "e" + chr(0x301) + ".com",
            chr(0x200D) + ".com",
            chr(0xAD) + ".com",
            chr(0x3002) + "com",
            chr(0xFF0E) + "com",
            chr(92) + ".corp-mail.io",
            "[.]corp-mail.io",
            "%2ecorp-mail.io",
            "&#46;corp-mail.io",
            "&period;com",
            "." * 9 + "com",
            chr(0x7F) + ".corp-mail.io",
            AT + "mail.corp-mail.io",
        ]
        for label in ("test", "invalid", "localhost"):
            for tail in goes_on:
                self.repo.write(
                    "mail.txt", ("mail a" + AT + "corp." + label + tail + "\n").encode()
                )
                self.assertEqual(self.repo.sweep("--files", "mail.txt")[0], 1, (label, tail))
            self.repo.write(
                "mail.txt", b"mail a" + AT.encode() + b"corp." + label.encode() + b"\xe9.com\n"
            )
            self.assertEqual(self.repo.sweep("--files", "mail.txt")[0], 1, "latin-1")
        ends = [
            "",
            ".",
            ", next",
            ")",
            '"',
            "'",
            chr(96),
            "<br>",
            ">",
            ";",
            ":5432/db",
            "/path",
            chr(92) + 'n"',
            "]",
            "}",
            "|",
            "*",
            "!",
            "?x=1",
            ". Next",
            "." + chr(9) + "x",
        ]
        for tail in ends:
            self.repo.write("mail.txt", "mail a" + AT + "corp.test" + tail + "\n")
            self.assertEqual(self.repo.sweep("--files", "mail.txt")[0], 0, tail)

    def nul_row(self):
        return b"clean line\n" * 80 + ("x" + EMAIL + " y").encode("utf-16-le") + b"\n"

    def test_gzip_payload_row_holding_nuls_gets_both_views(self):
        for blob in (
            gzip.compress(self.nul_row(), compresslevel=0, mtime=0),
            gzip.compress(self.nul_row(), mtime=0),
        ):
            self.repo.write("n.gz", blob)
            self.repo.git("add", "-A")
            for result in (self.repo.sweep("--files", "n.gz"), self.repo.sweep("--staged")):
                self.assertEqual(result[0], 1, result)
                self.assertIn("n.gz:81:", result[1])
        self.repo.write("plain.txt", self.nul_row())
        self.assertEqual(self.repo.sweep("--files", "plain.txt")[0], 1)

    def test_gzip_raw_header_bytes_are_swept(self):
        fixed = bytearray(self.gz_fields("clean\n"))
        fixed[4:10] = b"a" + AT.encode() + b"b.io"
        split = self.gz_fields("clean\n", name=b"someone", comment=AT.encode() + b"corp-mail.io")
        for blob in (bytes(fixed), split):
            self.repo.write("h.gz", blob)
            self.assertEqual(self.repo.sweep("--files", "h.gz")[0], 1)

    def test_gzip_with_too_many_lines_or_members_cannot_sweep(self):
        module = load_sweep("sweep_caps")
        self.enterContext(mock.patch.multiple(module, GZIP_LINES=10, GZIP_MEMBERS=3))
        module.line_views(self.gz("x\n" * 9), "fits.gz")
        for blob in (self.gz("x\n" * 11), self.gz("x") * 4):
            with self.assertRaises(module.CannotSweep):
                module.line_views(blob, "big.gz")

    def test_many_changed_files_need_few_git_processes(self):
        for i in range(300):
            self.repo.write(f"many/{i}.txt", "plain\n")
        self.repo.commit("many files")
        calls = Path(self.scratch) / "calls"
        shim = Path(self.scratch) / "bin"
        shim.mkdir()
        real = shutil.which("git")
        (shim / "git").write_text(f'#!/bin/sh\necho x >> {calls}\nexec {real} "$@"\n')
        (shim / "git").chmod(0o755)
        self.repo.env["PATH"] = f"{shim}{os.pathsep}{os.environ['PATH']}"
        self.assertEqual(self.branch_sweep()[0], 0)
        self.assertLess(len(calls.read_text().splitlines()), 12)

    def test_diff_gzip_staged_is_swept_whole(self):
        self.repo.write("snap.sql.gz", self.gz("contact " + EMAIL + "\n"))
        self.repo.git("add", "-A")
        code, out, err = self.repo.sweep("--staged")
        self.assertEqual(code, 1, out + err)

    def test_diff_of_a_submodule_pointer_still_sweeps(self):
        self.repo.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",sub")
        self.repo.git("commit", "-q", "-m", "pointer")
        self.assertEqual(self.branch_sweep()[0], 0)

    def test_nul_next_to_a_letter_does_not_hide_an_address(self):
        # Stripping NULs glues A to the address (A8.8.4.4, a version-like token); a NUL read as a
        # line break keeps it apart. An email both views see is reported once.
        self.repo.write(
            "blob.dat",
            b"\0" * 100
            + b"A\0"
            + PUBLIC_IP.encode()
            + b"\n"
            + b"\0" * 50
            + b" "
            + EMAIL.encode()
            + b"\n",
        )
        self.repo.commit("probe")
        for result in (self.branch_sweep(), self.repo.sweep("--files", "blob.dat")):
            code, out, err = result
            self.assertEqual(code, 1, out + err)
            found = out.strip().splitlines()
            self.assertEqual(len(found), 2, out)
            self.assertTrue(
                found[0].startswith(F + "blob.dat:1:") and found[0].endswith(": address"), out
            )
            self.assertTrue(
                found[1].startswith(F + "blob.dat:2:") and found[1].endswith(": email"), out
            )
            self.assertNotIn(PUBLIC_IP, out + err)

    def test_nul_heavy_rows_in_a_text_file_are_swept(self):
        # A plain text file gains a UTF-16 line without a byte order mark: the blob is not NUL-heavy,
        # the added row is.
        self.repo.write("notes.txt", "plain line\n" * 200)
        self.repo.commit("text base")
        base = self.repo.git("rev-parse", "HEAD").strip()
        with open(self.repo.path / "notes.txt", "ab") as handle:
            handle.write(("contact " + EMAIL).encode("utf-16-le") + b"\n")
        self.repo.commit("append utf-16")
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual(code, 1, out + err)
        self.assertIn("notes.txt:201:", out)

    def test_cannot_sweep_message_escapes_the_path(self):
        name = "evil\n::error::injected"
        self.repo.write(name, codecs.BOM_UTF16_LE + b"A")  # an odd byte after the mark: not UTF-16
        self.repo.commit("undecodable")
        for result in (self.branch_sweep(), self.repo.sweep("--files", name)):
            code, out, err = result
            self.assertEqual(code, 2, out + err)
            self.assertIn("evil\\x0a::error::injected", err)
            self.assertFalse(any(line.startswith("::") for line in err.splitlines()), err)

    def test_binary_without_identifiers_passes(self):
        self.repo.write("icon.bin", bytes([0, 1, 0, 2, 0, 0, 0, 255, 0, 10]) * 50)
        self.repo.commit("binary")
        for result in (self.branch_sweep(), self.repo.sweep("--files", "icon.bin")):
            code, out, err = result
            self.assertEqual(code, 0, out + err)

    def test_underscore_before_address_is_a_boundary(self):
        self.repo.write("net.md", "ip_" + PUBLIC_IP + "\n")
        self.repo.commit("underscore")
        code, out, err = self.branch_sweep()
        self.assertEqual((code, out.strip()), (1, F + "net.md:1:4: address"), err)

    def test_empty_default_patterns_cannot_sweep(self):
        copy = Path(self.scratch) / "copy"
        copy.mkdir()
        shutil.copy(SWEEP, copy / "sweep")
        (copy / "identifier-patterns.txt").write_text("# nothing but comments\n\n")
        code, out, err = self.repo.sweep("--staged", script=copy / "sweep")
        self.assertEqual(code, 2, out + err)
        self.assertIn("holds no patterns", err)
        (copy / "identifier-patterns.txt").unlink()
        self.assertEqual(self.repo.sweep("--staged", script=copy / "sweep")[0], 2)

    def test_bad_repo_pattern_cannot_sweep(self):
        self.repo.write(".github/privacy/patterns.txt", "a(b\n")
        self.assertEqual(self.repo.sweep("--staged")[0], 2)

    def test_unknown_ref_cannot_sweep(self):
        code, out, err = self.repo.sweep("--base", "no-such-ref")
        self.assertEqual(code, 2, out + err)
        self.assertIn("does not name a commit", err)

    # Default base resolution -------------------------------------------------------------------

    def add_remote(self, name, url):
        self.repo.git("remote", "add", name, url)
        self.repo.git("update-ref", f"refs/remotes/{name}/main", self.repo.base)
        self.repo.git("symbolic-ref", f"refs/remotes/{name}/HEAD", f"refs/remotes/{name}/main")

    def fake_gh(self, is_fork):
        gh = Path(self.scratch) / "gh"
        gh.write_text("#!/bin/sh\necho '" + json.dumps({"isFork": is_fork}) + "'\n")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.repo.env["PRIVACY_SWEEP_GH"] = str(gh)

    def commit_email(self):
        self.repo.write("notes.md", "contact " + EMAIL + "\n")
        self.repo.commit("email")

    def test_default_base_prefers_upstream(self):
        self.add_remote("origin", "https://github.com/example-fork/project.git")
        self.add_remote("upstream", "https://github.com/example-owner/project.git")
        self.commit_email()
        code, out, err = self.repo.sweep()
        self.assertEqual(code, 1, out + err)
        self.assertIn("base upstream/HEAD", err)

    def test_fork_origin_refuses(self):
        self.add_remote("origin", "https://github.com/example-fork/project.git")
        self.fake_gh(True)
        self.commit_email()
        code, out, err = self.repo.sweep()
        self.assertEqual(code, 2, out + err)
        self.assertIn("origin is a fork, so its default branch is not the base", err)
        self.assertEqual(out, "")

    def test_unknown_origin_refuses(self):
        self.add_remote("origin", "https://github.com/example-owner/project.git")
        self.commit_email()
        code, out, err = self.repo.sweep()
        self.assertEqual(code, 2, out + err)
        self.assertIn("cannot tell whether origin is a fork", err)

    def test_non_fork_origin_used(self):
        self.add_remote("origin", "git" + AT + "github.com:example-owner/project.git")
        self.fake_gh(False)
        self.commit_email()
        code, out, err = self.repo.sweep()
        self.assertEqual(code, 1, out + err)
        self.assertIn("base origin/HEAD", err)

    def test_upstream_without_head_refuses(self):
        self.repo.git("remote", "add", "upstream", "https://github.com/example-owner/project.git")
        code, out, err = self.repo.sweep()
        self.assertEqual(code, 2, out + err)
        self.assertIn("set-head upstream", err)


class ExemptTest(SweepCase):
    """.github/privacy/exempt.txt: named rule classes switched off for one vendored public file."""

    # One line each: an email, a public address, a certificate header and a revocation list header.
    PUBLIC = "contact " + EMAIL + "\ndns " + PUBLIC_IP + "\n" + CERTIFICATE + "\n" + CRL + "\n"

    def exempt_on_base(self, text):
        self.repo.write(EXEMPT, text)
        self.repo.commit("exemption")
        self.repo.base = self.repo.git("rev-parse", "HEAD").strip()

    def add(self, path, text):
        self.repo.write(
            path, gzip.compress(text.encode(), mtime=0) if path.endswith(".gz") else text
        )
        self.repo.commit("add " + path)

    def rules(self, result, path=SPEC):
        code, out, err = result
        self.assertIn(code, (0, 1), out + err)
        return [
            line.rsplit(": ", 1)[1] for line in out.splitlines() if line.startswith(F + path + ":")
        ]

    def workflow_step(self, *, metadata=False, path=None, strict_addresses=False):
        """Run either pinned sweep entry point beside a throwaway checkout."""
        if metadata:
            script = (ROOT / "scripts/pr-metadata/privacy.sh").read_text()
        else:
            lines = WORKFLOW.read_text().splitlines()
            start = lines.index("      - name: Sweep the lines this pull request adds")
            start = lines.index("        run: |", start) + 1
            script = "\n".join(line[10:] for line in lines[start:])
        judge = Path(self.scratch) / "judge" / "vended" / "privacy"
        judge.mkdir(parents=True, exist_ok=True)
        shutil.copy(SWEEP, judge / "sweep")
        shutil.copy(SWEEP.parent / "identifier-patterns.txt", judge / "identifier-patterns.txt")
        runner = tempfile.mkdtemp(dir=self.scratch)
        env = {
            **self.repo.env,
            "BASE_SHA": self.repo.base,
            "HEAD_SHA": self.repo.git("rev-parse", "HEAD").strip(),
            "STRICT_ADDRESSES": "true" if strict_addresses else "false",
            "RUNNER_TEMP": runner,
        }
        if path is not None:
            env["PATH"] = str(path)
        bash = shutil.which("bash")
        if bash is None:
            raise RuntimeError("the sweep shell fixture needs bash")
        done = subprocess.run(
            [bash, "-c", script],
            cwd=self.repo.path,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        return done.returncode, done.stdout, done.stderr

    def test_listed_classes_are_not_reported_in_the_exempt_file(self):
        self.exempt_on_base("# vendored public spec\n" + ALL_CLASSES + " " + SPEC + "\n")
        self.add(SPEC, self.PUBLIC)
        for result in (self.branch_sweep(), self.workflow_step()):
            self.assertEqual(result[0], 0, result)

    def test_staged_sweep_honours_the_exemption(self):
        self.exempt_on_base(ALL_CLASSES + " " + SPEC + "\n")
        self.repo.write(SPEC, gzip.compress(self.PUBLIC.encode(), mtime=0))
        self.repo.git("add", "-A")
        code, out, err = self.repo.sweep("--staged")
        self.assertEqual(code, 0, out + err)

    def test_other_paths_are_still_reported(self):
        self.exempt_on_base(ALL_CLASSES + " " + SPEC + "\n")
        others = [
            "other.json.gz",
            "spec/other.json.gz",
            "x/" + SPEC,
            SPEC + ".bak",
            "openapi.json.gz",
        ]
        for path in others:
            self.add(path, self.PUBLIC)
        self.add(SPEC, self.PUBLIC)
        result = self.branch_sweep()
        self.assertEqual(self.rules(result), [])
        for path in others:
            self.assertEqual(
                self.rules(result, path), ["email", "address", PEM_RULE, PEM_RULE], path
            )

    def test_only_the_listed_classes_are_switched_off(self):
        self.exempt_on_base("email " + SPEC + "\n")
        self.add(SPEC, self.PUBLIC)
        self.assertEqual(self.rules(self.branch_sweep()), ["address", PEM_RULE, PEM_RULE])

    def test_credentials_are_still_reported_in_the_exempt_file(self):
        self.exempt_on_base(ALL_CLASSES + " " + SPEC + "\n")
        self.add(
            SPEC,
            TOKEN
            + "\n"
            + PRIVATE_KEY
            + "\n"
            + CERTIFICATE
            + " "
            + PRIVATE_KEY
            + "\n"
            + MAILBOX
            + "\n"
            + PEM
            + "CERTIFICATE REQUEST KEY-----\n",
        )
        code, out, err = self.branch_sweep()
        found = [line.split(":")[2] for line in out.splitlines()]
        self.assertEqual((code, found), (1, ["1", "2", "3", "4", "5"]), out + err)
        self.assertNotIn(TOKEN, out + err)

    def test_an_exemption_added_by_the_pull_request_is_ignored_in_ci(self):
        self.add(EXEMPT, ALL_CLASSES + " " + SPEC + "\n")
        self.add(SPEC, self.PUBLIC)
        code, out, err = self.workflow_step()
        self.assertEqual((code, len(self.rules((code, out, err)))), (1, 4), out + err)
        self.assertEqual(
            self.rules(self.branch_sweep("--no-repo-files")),
            ["email", "address", PEM_RULE, PEM_RULE],
        )

    def test_without_an_exempt_file_ci_reports_everything(self):
        self.add(SPEC, self.PUBLIC)
        self.assertEqual(self.rules(self.workflow_step()), ["email", "address", PEM_RULE, PEM_RULE])

    def test_exempt_flag_names_the_file(self):
        self.add(SPEC, self.PUBLIC)
        given = Path(self.scratch) / "exempt.txt"
        given.write_bytes((ALL_CLASSES + " " + SPEC).encode() + bytes([13, 10]))
        code, out, err = self.branch_sweep("--no-repo-files", "--exempt", str(given))
        self.assertEqual(code, 0, out + err)
        self.assertEqual(
            self.branch_sweep("--exempt", str(Path(self.scratch) / "absent.txt"))[0], 2
        )

    def test_files_mode_is_not_exempted(self):
        self.exempt_on_base(ALL_CLASSES + " " + SPEC + "\n")
        self.add(SPEC, self.PUBLIC)
        self.assertEqual(
            self.rules(self.repo.sweep("--files", SPEC)), ["email", "address", PEM_RULE, PEM_RULE]
        )

    def test_a_malformed_entry_cannot_sweep(self):
        bad = {
            "unknown class": "email,secrets " + SPEC,
            "the whole pattern rule": "pattern " + SPEC,
            "a rule name": PEM_RULE + " " + SPEC,
            "every rule": "all " + SPEC,
            "empty class": "email, " + SPEC,
            "no path": "email",
            "no class": SPEC,
            "glob": "email spec/*.gz",
            "question glob": "email spec/openapi.json.g?",
            "bracket glob": "email spec/openapi.json.g[z]",
            "directory": "email spec/",
            "rooted": "email /" + SPEC,
            "dot segment": "email ./" + SPEC,
            "parent segment": "email spec/../" + SPEC,
            "empty segment": "email spec//openapi.json.gz",
            "backslash": "email spec" + chr(92) + "openapi.json.gz",
            "two spaces": "email  " + SPEC,
            "indented": "  email " + SPEC,
            "indented comment": "  # note",
            "separator character": "email " + SPEC + chr(0x2028) + "email other",
            "path listed twice": "email " + SPEC + "\naddress " + SPEC,
        }
        self.add("notes.md", "a plain line\n")
        for label, text in bad.items():
            with self.subTest(label):
                self.repo.write(EXEMPT, text + "\n")
                code, out, err = self.branch_sweep()
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("exempt", err)

    def test_a_carriage_return_inside_a_line_cannot_sweep(self):
        cr, lf = bytes([13]), bytes([10])
        entry = (ALL_CLASSES + " " + SPEC).encode()
        bad = {
            "a second entry": entry + cr + b"address other" + lf,
            "after a comment": b"# note" + cr + entry + lf,
            "before CRLF": entry + cr + cr + lf,
            "at the end of the file": entry + cr,
        }
        self.add("notes.md", "a plain line" + chr(10))
        (self.repo.path / EXEMPT).parent.mkdir(parents=True)
        for label, data in bad.items():
            with self.subTest(label):
                self.repo.write(EXEMPT, data)
                code, out, err = self.branch_sweep()
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("carriage return", err)

    def test_public_pem_covers_only_a_match_of_the_pem_opening(self):
        # A repository pattern that starts on a certificate header but matches other text than the PEM
        # opening. The portable syntax has no space, so such a match can only be shorter, never longer.
        self.repo.write(".github/privacy/patterns.txt", "-----BEG" + chr(10))
        self.repo.commit("patterns")
        self.exempt_on_base("public-pem " + SPEC + chr(10))
        self.add(SPEC, CERTIFICATE + chr(10))
        self.assertEqual(self.rules(self.branch_sweep()), ["pattern:patterns.txt:1"])

    def test_a_malformed_entry_on_the_base_fails_ci(self):
        self.exempt_on_base("all " + SPEC + "\n")
        self.add("notes.md", "a plain line\n")
        code, out, err = self.workflow_step()
        self.assertEqual(code, 2, out + err)

    def test_an_exempt_symlink_on_the_base_fails_ci(self):
        (self.repo.path / ".github" / "privacy").mkdir(parents=True)
        (self.repo.path / EXEMPT).symlink_to("../../README.md")
        self.repo.commit("symlink")
        self.repo.base = self.repo.git("rev-parse", "HEAD").strip()
        self.add("notes.md", "a plain line\n")
        code, out, err = self.workflow_step()
        self.assertEqual(code, 1, out + err)
        self.assertIn("not a regular file", out)

    def test_missing_python_cannot_sweep(self):
        self.add("notes.md", "a plain line\n")
        tools = Path(self.scratch) / "bin"
        tools.mkdir()
        for name in ("git", "cut", "mkdir", "mktemp"):
            executable = shutil.which(name)
            if executable is None:
                raise RuntimeError(f"the sweep shell fixture needs {name}")
            (tools / name).symlink_to(executable)

        python = tools / "python3"
        for metadata in (False, True):
            with self.subTest(metadata=metadata):
                python.symlink_to(sys.executable)
                try:
                    code, out, err = self.workflow_step(metadata=metadata, path=tools)
                    self.assertEqual(code, 0, out + err)
                finally:
                    python.unlink()
                code, out, err = self.workflow_step(metadata=metadata, path=tools)
                self.assertEqual(code, 1, out + err)
                self.assertTrue(out.startswith("::error "), out + err)

    def test_pr_metadata_matches_privacy_sweep_workflow(self):
        orig_scratch, orig_repo = self.scratch, self.repo

        def run_both(setup_fn, *, strict=False):
            with tempfile.TemporaryDirectory() as tmp:
                self.scratch = tmp
                self.repo = Repo(tmp)
                setup_fn()
                return (
                    self.workflow_step(metadata=False, strict_addresses=strict),
                    self.workflow_step(metadata=True, strict_addresses=strict),
                )

        try:
            with self.subTest("base exempt suppresses listed classes"):
                expected, actual = run_both(
                    lambda: (
                        self.exempt_on_base("# vendored spec\n" + ALL_CLASSES + " " + SPEC + "\n"),
                        self.add(SPEC, self.PUBLIC),
                    )
                )
                self.assertEqual(actual, expected)
                self.assertEqual(actual[0], 0, actual)

            with self.subTest("base exempt keeps unlisted classes and strict addresses"):
                expected, actual = run_both(
                    lambda: (
                        self.exempt_on_base("email " + SPEC + "\n"),
                        self.add(SPEC, self.PUBLIC + "lan " + LAN_IP + "\n"),
                    ),
                    strict=True,
                )
                self.assertEqual(actual, expected)
                self.assertEqual(
                    self.rules(actual), ["address", PEM_RULE, PEM_RULE, "address"], actual
                )

            with self.subTest("base patterns and allow combine with exempt"):

                def setup_rules():
                    self.repo.write(".github/privacy/patterns.txt", "sec[r]et-[0-9]+\n")
                    self.repo.write(".github/privacy/allow.txt", "allowed-" + EMAIL + "\n")
                    self.exempt_on_base("email " + SPEC + "\n")
                    self.add(
                        SPEC,
                        "ok allowed-" + EMAIL + "\nbad " + EMAIL + "\ntoken secret-42\n",
                    )

                expected, actual = run_both(setup_rules)
                self.assertEqual(actual, expected)
                self.assertEqual(self.rules(actual), ["pattern:patterns.txt:1"], actual)

            with self.subTest("pr exempt is ignored"):
                expected, actual = run_both(
                    lambda: (
                        self.add(EXEMPT, ALL_CLASSES + " " + SPEC + "\n"),
                        self.add(SPEC, self.PUBLIC),
                    )
                )
                self.assertEqual(actual, expected)
                self.assertEqual(actual[0], 1, actual)

            with self.subTest("malformed base exempt fails"):
                expected, actual = run_both(
                    lambda: (
                        self.exempt_on_base("all " + SPEC + "\n"),
                        self.add("notes.md", "plain text\n"),
                    )
                )
                self.assertEqual(actual[:2], expected[:2])
                self.assertEqual(actual[0], 2, actual)
                self.assertIn("exempt", actual[2])

            for rule_name in ("patterns.txt", "allow.txt", "exempt.txt"):
                with self.subTest("non-regular base rule file fails", rule_name=rule_name):

                    def setup_symlink(target_name=rule_name):
                        (self.repo.path / ".github" / "privacy").mkdir(parents=True)
                        (self.repo.path / ".github" / "privacy" / target_name).symlink_to(
                            "../../README.md"
                        )
                        self.repo.commit("symlink " + target_name)
                        self.repo.base = self.repo.git("rev-parse", "HEAD").strip()
                        self.add("notes.md", "plain text\n")

                    expected, actual = run_both(setup_symlink)
                    self.assertEqual(actual, expected)
                    self.assertEqual(actual[0], 1, actual)
                    self.assertIn("not a regular file", actual[1])
        finally:
            self.scratch, self.repo = orig_scratch, orig_repo


class PngTest(SweepCase):
    """PNG chunk parsing: skip valid IDAT payloads, sweep text chunks and trailing bytes."""

    PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

    @staticmethod
    def chunk(chunk_type, data):
        crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

    @classmethod
    def make_png(cls, width, height, idat_payload, extra_chunks=(), trailing=b""):
        ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        parts = [cls.PNG_MAGIC, cls.chunk(b"IHDR", ihdr)]
        parts.extend(cls.chunk(ctype, cdata) for ctype, cdata in extra_chunks)
        parts.append(cls.chunk(b"IDAT", idat_payload))
        parts.append(cls.chunk(b"IEND", b""))
        if trailing:
            parts.append(trailing)
        return b"".join(parts)

    @classmethod
    def decode_idat(cls, png_bytes):
        offset = len(cls.PNG_MAGIC)
        idat = bytearray()
        while offset < len(png_bytes):
            length = struct.unpack_from(">I", png_bytes, offset)[0]
            ctype = png_bytes[offset + 4 : offset + 8]
            cdata = png_bytes[offset + 8 : offset + 8 + length]
            if ctype == b"IDAT":
                idat.extend(cdata)
            offset += 12 + length
            if ctype == b"IEND":
                break
        return zlib.decompress(bytes(idat))

    def assert_email_finding(self, result, path):
        code, out, err = result
        self.assertEqual(code, 1, out + err)
        self.assertTrue(
            any(
                line.startswith(F + path + ":") and line.endswith(": email")
                for line in out.splitlines()
            ),
            out,
        )
        self.assertNotIn(EMAIL, out + err)

    def test_png_identical_pixels_with_email_bytes_in_idat_passes(self):
        # 8 RGB pixels = 24 bytes per scanline; filter byte 0 + spaces around the email bytes.
        scanline = b"\x00 " + EMAIL.encode() + b"   "
        self.assertEqual(len(scanline), 1 + 8 * 3)
        raw_pixels = scanline * 10
        stored_png = self.make_png(8, 10, zlib.compress(raw_pixels, level=0))
        compressed_png = self.make_png(8, 10, zlib.compress(raw_pixels, level=9))

        # Both PNGs decode to identical pixel scanlines, while only one embeds the email bytes in IDAT.
        self.assertEqual(self.decode_idat(stored_png), raw_pixels)
        self.assertEqual(self.decode_idat(compressed_png), raw_pixels)
        self.assertIn(EMAIL.encode(), stored_png)
        self.assertNotIn(EMAIL.encode(), compressed_png)

        for name, blob in (("compressed.png", compressed_png), ("stored.png", stored_png)):
            self.repo.write(name, blob)
            self.repo.git("add", name)
            for mode, result in (
                ("--files", self.repo.sweep("--files", name)),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(name=name, mode=mode):
                    self.assertEqual(result[0], 0, result)
            self.repo.git("reset", "-q")
        self.repo.git("add", "compressed.png", "stored.png")
        self.repo.commit("add identical-pixel pngs")
        code, out, err = self.branch_sweep()
        self.assertEqual(code, 0, out + err)

    def test_png_text_chunk_is_swept(self):
        raw_pixels = b"\x00\x01\x02\x03"
        png = self.make_png(
            1,
            1,
            zlib.compress(raw_pixels, level=9),
            extra_chunks=[(b"tEXt", b"Author\x00contact " + EMAIL.encode())],
        )
        self.repo.write("meta.png", png)
        self.repo.commit("text chunk")
        for result in (self.repo.sweep("--files", "meta.png"), self.branch_sweep()):
            self.assert_email_finding(result, "meta.png")

    def test_png_ztxt_chunk_is_inflated_and_swept(self):
        raw_pixels = b"\x00\x01\x02\x03"
        ztxt_body = b"Comment\x00\x00" + zlib.compress(b"contact " + EMAIL.encode())
        ztxt_kw = EMAIL.encode() + b"\x00\x00" + zlib.compress(b"clean")
        for label, payload in (("text", ztxt_body), ("keyword", ztxt_kw)):
            png = self.make_png(
                1,
                1,
                zlib.compress(raw_pixels, level=9),
                extra_chunks=[(b"zTXt", payload)],
            )
            self.repo.write("z.png", png)
            self.repo.git("add", "z.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "z.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "z.png")
        self.repo.commit("ztxt")
        self.assert_email_finding(self.branch_sweep(), "z.png")

    def test_png_itxt_chunk_is_swept(self):
        raw_pixels = b"\x00\x01\x02\x03"
        uncompressed = b"Comment\x00\x00\x00en\x00Note\x00contact " + EMAIL.encode()
        compressed = b"Comment\x00\x01\x00en\x00Note\x00" + zlib.compress(
            b"contact " + EMAIL.encode()
        )
        translated = b"Comment\x00\x01\x00en\x00" + EMAIL.encode() + b"\x00" + zlib.compress(b"ok")
        for label, payload in (
            ("uncompressed", uncompressed),
            ("compressed", compressed),
            ("translated_keyword", translated),
        ):
            png = self.make_png(
                1,
                1,
                zlib.compress(raw_pixels, level=9),
                extra_chunks=[(b"iTXt", payload)],
            )
            self.repo.write("i.png", png)
            self.repo.git("add", "i.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "i.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "i.png")

    def test_png_other_chunks_and_trailing_bytes_after_iend_are_swept(self):
        raw_pixels = b"\x00\x01\x02\x03"
        exif_png = self.make_png(
            1,
            1,
            zlib.compress(raw_pixels, level=9),
            extra_chunks=[(b"eXIf", b"Exif\x00\x00owner " + EMAIL.encode())],
        )
        self.repo.write("exif.png", exif_png)
        self.assert_email_finding(self.repo.sweep("--files", "exif.png"), "exif.png")

        for label, tail in (
            ("plain trailing", b"\ncontact " + EMAIL.encode() + b"\n"),
            ("forged IDAT after IEND", self.chunk(b"IDAT", b" " + EMAIL.encode() + b" ")),
        ):
            trailing_png = self.make_png(1, 1, zlib.compress(raw_pixels, level=9), trailing=tail)
            self.repo.write("tail.png", trailing_png)
            self.repo.git("add", "tail.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "tail.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "tail.png")
        self.repo.commit("trailing")
        self.assert_email_finding(self.branch_sweep(), "tail.png")

    def test_malformed_png_falls_back_to_raw_byte_sweep(self):
        scanline = b"\x00 " + EMAIL.encode() + b"   "
        valid = self.make_png(8, 1, zlib.compress(scanline, level=0))

        # 1. Corrupt CRC32 on IDAT.
        bad_crc = bytearray(valid)
        bad_crc[-13] ^= 0xFF

        # 2. Truncated PNG missing IEND.
        missing_iend = valid[:-12]

        # 3. First chunk is not IHDR.
        ihdr = struct.pack(">IIBBBBB", 8, 1, 8, 2, 0, 0, 0)
        not_ihdr_first = (
            self.PNG_MAGIC
            + self.chunk(b"tEXt", b"a\x00b")
            + self.chunk(b"IHDR", ihdr)
            + self.chunk(b"IDAT", zlib.compress(scanline, level=0))
            + self.chunk(b"IEND", b"")
        )

        # 4. Non-consecutive IDAT chunks.
        non_consec_idat = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr)
            + self.chunk(b"IDAT", zlib.compress(scanline, level=0))
            + self.chunk(b"tEXt", b"a\x00b")
            + self.chunk(b"IDAT", zlib.compress(b"\x00\x01\x02\x03", level=9))
            + self.chunk(b"IEND", b"")
        )

        for label, blob in (
            ("bad_crc", bytes(bad_crc)),
            ("missing_iend", missing_iend),
            ("not_ihdr_first", not_ihdr_first),
            ("non_consecutive_idat", non_consec_idat),
        ):
            self.repo.write("bad.png", blob)
            self.repo.git("add", "bad.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "bad.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "bad.png")

    def test_png_diff_modification_without_nul_in_added_row_parses_whole_png(self):
        # Base PNG has an IDAT chunk; second commit adds email bytes on a \n-separated row inside IDAT
        # with no NUL bytes in that row, so only whole-blob PNG parsing avoids a false positive.
        clean = self.make_png(1, 1, zlib.compress(b"\x00\x01\x02\x03", level=9))
        self.repo.write("img.png", clean)
        self.repo.commit("base png")
        base = self.repo.git("rev-parse", "HEAD").strip()

        scanline = b"\x00\n " + EMAIL.encode() + b" \n   "
        self.assertEqual(len(scanline), 1 + 9 * 3)
        modified = self.make_png(9, 1, zlib.compress(scanline, level=0))
        self.repo.write("img.png", modified)
        self.repo.commit("update idat")
        code, out, err = self.repo.sweep("--base", base)
        self.assertEqual(code, 0, out + err)

        # Updating zTXt on the same PNG still catches the compressed metadata in branch diff mode.
        with_ztxt = self.make_png(
            9,
            1,
            zlib.compress(scanline, level=0),
            extra_chunks=[(b"zTXt", b"Note\x00\x00" + zlib.compress(b"reach " + EMAIL.encode()))],
        )
        self.repo.write("img.png", with_ztxt)
        self.repo.commit("add ztxt")
        self.assert_email_finding(self.repo.sweep("--base", base), "img.png")

    def test_png_ztxt_and_itxt_zip_bomb_and_corrupt_zlib_cannot_sweep(self):
        module = load_sweep("sweep_png_caps")
        clean_idat = zlib.compress(b"\x00\x01\x02\x03", level=9)
        self.enterContext(mock.patch.object(module, "PNG_TEXT_CAP", 100))

        fits_ztxt = self.make_png(
            1,
            1,
            clean_idat,
            extra_chunks=[(b"zTXt", b"k\x00\x00" + zlib.compress(b"x" * 100))],
        )
        module.png_views(fits_ztxt, "fits.png")

        bomb_ztxt = self.make_png(
            1,
            1,
            clean_idat,
            extra_chunks=[(b"zTXt", b"k\x00\x00" + zlib.compress(b"x" * 101))],
        )
        bomb_itxt = self.make_png(
            1,
            1,
            clean_idat,
            extra_chunks=[(b"iTXt", b"k\x00\x01\x00en\x00\x00" + zlib.compress(b"x" * 101))],
        )
        for label, blob in (("zTXt bomb", bomb_ztxt), ("iTXt bomb", bomb_itxt)):
            with self.subTest(label=label), self.assertRaises(module.CannotSweep):
                module.line_views(blob, label + ".png")

        bad_chunks = (
            ("corrupt zTXt zlib", (b"zTXt", b"k\x00\x00not-zlib")),
            ("bad zTXt method", (b"zTXt", b"k\x00\x01" + zlib.compress(b"ok"))),
            ("bad iTXt flag", (b"iTXt", b"k\x00\x02\x00en\x00\x00ok")),
            ("bad iTXt method", (b"iTXt", b"k\x00\x01\x01en\x00\x00" + zlib.compress(b"ok"))),
            ("truncated iTXt", (b"iTXt", b"k\x00\x01\x00en")),
        )
        for label, chunk in bad_chunks:
            blob = self.make_png(1, 1, clean_idat, extra_chunks=[chunk])
            self.repo.write("badmeta.png", blob)
            code, out, err = self.repo.sweep("--files", "badmeta.png")
            with self.subTest(label=label):
                self.assertEqual((code, out), (2, ""), err)

    def test_png_plte_starting_with_utf16_bom_bytes_does_not_fail(self):
        # 1 palette entry (3 bytes) starting with UTF-16 LE BOM bytes must not be misread as UTF-16.
        clean_idat = zlib.compress(b"\x00\x00", level=9)
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 3, 0, 0, 0)
        plte = b"\xff\xfe\x00"
        png = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr)
            + self.chunk(b"PLTE", plte)
            + self.chunk(b"IDAT", clean_idat)
            + self.chunk(b"IEND", b"")
        )
        self.repo.write("palette.png", png)
        code, out, err = self.repo.sweep("--files", "palette.png")
        self.assertEqual(code, 0, out + err)

    def test_png_malformed_after_valid_ztxt_still_catches_ztxt_email(self):
        clean_idat = zlib.compress(b"\x00\x01\x02\x03", level=9)
        valid = self.make_png(
            1,
            1,
            clean_idat,
            extra_chunks=[(b"zTXt", b"Note\x00\x00" + zlib.compress(b"contact " + EMAIL.encode()))],
        )
        truncated = valid[:-12]  # strip IEND so PNG is malformed
        self.repo.write("trunc.png", truncated)
        self.assert_email_finding(self.repo.sweep("--files", "trunc.png"), "trunc.png")

    def test_png_invalid_or_trailing_idat_stream_falls_back_to_raw_sweep(self):
        ihdr_1x1 = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        valid_zlib = zlib.compress(b"\x00\x01\x02\x03", level=9)
        tail = b" contact " + EMAIL.encode() + b" "

        # 1. Plaintext inside CRC-correct IDAT (not a zlib stream).
        plaintext_idat = self.make_png(1, 1, tail)
        # 2. Valid zlib stream followed by plaintext in the same IDAT chunk (unused_data).
        trailing_same_idat = self.make_png(1, 1, valid_zlib + tail)
        # 3. Valid zlib stream in first IDAT chunk, plaintext in second IDAT chunk after EOF.
        trailing_next_idat = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr_1x1)
            + self.chunk(b"IDAT", valid_zlib)
            + self.chunk(b"IDAT", tail)
            + self.chunk(b"IEND", b"")
        )
        # 4. Truncated zlib stream (never reaches EOF) followed by plaintext.
        truncated_zlib = self.make_png(1, 1, valid_zlib[:-4] + tail)
        # 5. Valid level-0 zlib stream whose length disagrees with 1x1 IHDR (4 bytes expected).
        wrong_len_idat = self.make_png(1, 1, zlib.compress(tail, level=0))

        for label, blob in (
            ("plaintext_idat", plaintext_idat),
            ("trailing_same_idat", trailing_same_idat),
            ("trailing_next_idat", trailing_next_idat),
            ("truncated_zlib", truncated_zlib),
            ("wrong_len_idat", wrong_len_idat),
        ):
            self.repo.write("bad_idat.png", blob)
            self.repo.git("add", "bad_idat.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "bad_idat.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "bad_idat.png")
            self.repo.git("reset", "-q")
        self.repo.git("add", "bad_idat.png")
        self.repo.commit("bad idat")
        self.assert_email_finding(self.branch_sweep(), "bad_idat.png")

    def test_png_multi_idat_and_adam7_interlaced_pass(self):
        # Multi-IDAT split mid-stream across 3 chunks using level=0 (email bytes inside IDAT).
        scanline = b"\x00 " + EMAIL.encode() + b"   "
        ihdr = struct.pack(">IIBBBBB", 8, 4, 8, 2, 0, 0, 0)
        idat_bytes = zlib.compress(scanline * 4, level=0)
        cut1, cut2 = len(idat_bytes) // 3, (2 * len(idat_bytes)) // 3
        multi_idat = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr)
            + self.chunk(b"IDAT", idat_bytes[:cut1])
            + self.chunk(b"IDAT", idat_bytes[cut1:cut2])
            + self.chunk(b"IDAT", idat_bytes[cut2:])
            + self.chunk(b"IEND", b"")
        )
        self.repo.write("multi.png", multi_idat)
        self.assertEqual(self.repo.sweep("--files", "multi.png")[0], 0)

        # Valid 2x2 RGB Adam7 interlaced PNG: passes 1 (1x1 -> 4B), 4 (1x1 -> 4B), 6 (2x1 -> 7B) = 15B.
        ihdr_adam7 = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 1)
        adam7_pixels = b"\x00\x01\x02\x03" + b"\x00\x04\x05\x06" + b"\x00\x07\x08\x09\x0a\x0b\x0c"
        adam7_png = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr_adam7)
            + self.chunk(b"IDAT", zlib.compress(adam7_pixels, level=9))
            + self.chunk(b"IEND", b"")
        )
        self.repo.write("adam7.png", adam7_png)
        self.assertEqual(self.repo.sweep("--files", "adam7.png")[0], 0)

    def test_png_idat_over_cap_cannot_sweep(self):
        module = load_sweep("sweep_idat_cap")
        self.enterContext(mock.patch.object(module, "PNG_IDAT_CAP", 100))
        # 5x5 RGBA (color_type=6): 5 * (1 + 5*4) = 105 bytes; 4x5 RGBA: 5 * (1 + 4*4) = 85 bytes.
        fits_ihdr = struct.pack(">IIBBBBB", 4, 5, 8, 6, 0, 0, 0)
        fits_png = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", fits_ihdr)
            + self.chunk(b"IDAT", zlib.compress(b"\x00" * 85, level=9))
            + self.chunk(b"IEND", b"")
        )
        module.png_views(fits_png, "fits.png")

        big_ihdr = struct.pack(">IIBBBBB", 5, 5, 8, 6, 0, 0, 0)
        big_png = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", big_ihdr)
            + self.chunk(b"IDAT", zlib.compress(b"\x00" * 105, level=9))
            + self.chunk(b"IEND", b"")
        )
        with self.assertRaises(module.CannotSweep):
            module.line_views(big_png, "big.png")

    def test_png_invalid_scanline_filter_falls_back_to_raw_sweep(self):
        # 1. Codex reproduction: 8x1 RGB stored zlib with filter 0xff.
        bad_row_1 = self.make_png(8, 1, zlib.compress(b"\xff " + EMAIL.encode() + b"   ", level=0))
        # 2. Row 1 valid (filter 0), row 2 invalid (filter 5).
        bad_row_2 = self.make_png(
            8,
            2,
            zlib.compress(b"\x00" + b"A" * 24 + b"\x05 " + EMAIL.encode() + b"   ", level=0),
        )
        # 3. 16x2 RGB Adam7 interlaced: passes 1 (7B), 2 (7B), 4 (13B) valid (filter 0); pass 6 (25B) has filter 0xff.
        ihdr_adam7 = struct.pack(">IIBBBBB", 16, 2, 8, 2, 0, 0, 1)
        pass1 = b"\x00" + b"A" * 6  # x0=0,dx=8,y0=0,dy=8 -> 2x1 (7B)
        pass2 = b"\x00" + b"B" * 6  # x0=4,dx=8,y0=0,dy=8 -> 2x1 (7B)
        pass4 = b"\x00" + b"C" * 12  # x0=2,dx=4,y0=0,dy=4 -> 4x1 (13B)
        pass6 = b"\xff " + EMAIL.encode() + b"   "  # x0=1,dx=2,y0=0,dy=2 -> 8x1 (25B)
        pass7 = b"\x00" + b"D" * 48  # x0=0,dx=1,y0=1,dy=2 -> 16x1 (49B)
        good_adam7 = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr_adam7)
            + self.chunk(
                b"IDAT",
                zlib.compress(pass1 + pass2 + pass4 + (b"\x00" + pass6[1:]) + pass7, level=0),
            )
            + self.chunk(b"IEND", b"")
        )
        self.repo.write("good_adam7.png", good_adam7)
        self.assertEqual(self.repo.sweep("--files", "good_adam7.png")[0], 0)
        bad_adam7 = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", ihdr_adam7)
            + self.chunk(
                b"IDAT",
                zlib.compress(pass1 + pass2 + pass4 + pass6 + pass7, level=0),
            )
            + self.chunk(b"IEND", b"")
        )
        # 4. Indexed color (color_type=3) without required PLTE before IDAT.
        missing_plte = (
            self.PNG_MAGIC
            + self.chunk(b"IHDR", struct.pack(">IIBBBBB", 24, 1, 8, 3, 0, 0, 0))
            + self.chunk(b"IDAT", zlib.compress(b"\x00 " + EMAIL.encode() + b"  ", level=0))
            + self.chunk(b"IEND", b"")
        )

        for label, blob in (
            ("filter_0xff_row1", bad_row_1),
            ("filter_5_row2", bad_row_2),
            ("filter_0xff_adam7_pass6", bad_adam7),
            ("missing_plte", missing_plte),
        ):
            self.repo.write("bad_filter.png", blob)
            self.repo.git("add", "bad_filter.png")
            for mode, result in (
                ("--files", self.repo.sweep("--files", "bad_filter.png")),
                ("--staged", self.repo.sweep("--staged")),
            ):
                with self.subTest(label=label, mode=mode):
                    self.assert_email_finding(result, "bad_filter.png")
            self.repo.git("reset", "-q")
        self.repo.git("add", "bad_filter.png")
        self.repo.commit("bad filter")
        self.assert_email_finding(self.branch_sweep(), "bad_filter.png")

    def test_png_valid_filters_0_to_4_and_multi_slice_pass(self):
        # All 5 valid filter types (0..4) across 5 rows with level=0 email bytes in pixels.
        rows = b"".join(bytes([f]) + b" " + EMAIL.encode() + b"   " for f in range(5))
        valid_filters = self.make_png(8, 5, zlib.compress(rows, level=0))
        self.repo.write("filters.png", valid_filters)
        self.assertEqual(self.repo.sweep("--files", "filters.png")[0], 0)

        # Exceed the 64 KiB decompression slice boundary across 3000 rows of 8x3000 RGB (75,000 bytes).
        good_row = b"\x04 " + EMAIL.encode() + b"   "
        big_valid = self.make_png(8, 3000, zlib.compress(good_row * 3000, level=0))
        self.repo.write("big_valid.png", big_valid)
        self.assertEqual(self.repo.sweep("--files", "big_valid.png")[0], 0)

        # Invalid filter byte appearing in the second 64 KiB slice (row 2999).
        bad_last = good_row * 2999 + b"\x05 " + EMAIL.encode() + b"   "
        big_bad = self.make_png(8, 3000, zlib.compress(bad_last, level=0))
        self.repo.write("big_bad.png", big_bad)
        self.assert_email_finding(self.repo.sweep("--files", "big_bad.png"), "big_bad.png")


if __name__ == "__main__":
    unittest.main()
