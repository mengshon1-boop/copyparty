#!/usr/bin/env python3
# coding: utf-8
from __future__ import print_function, unicode_literals

import os
import shutil
import tempfile
import unittest

from copyparty.authsrv import AuthSrv
from copyparty.u2idx import U2idx
from copyparty.up2k import Up2k
from tests import util as tu
from tests.util import Cfg


class TestSearchSync(unittest.TestCase):
    def __init__(self, *a, **ka):
        super(TestSearchSync, self).__init__(*a, **ka)
        self.is_dut = True
        self.up2k = None
        self.u2idx = None

    def setUp(self):
        self.td = tu.get_ramdisk()

    def tearDown(self):
        if self.u2idx:
            self.u2idx.shutdown()
            self.u2idx = None
        if self.up2k:
            self.up2k.shutdown()
            self.up2k = None
        os.chdir(tempfile.gettempdir())
        import time
        time.sleep(0.1)
        shutil.rmtree(self.td, ignore_errors=True)

    def log(self, src, msg, c=0):
        print(msg, "\033[0m")

    def _search_results(self, u2idx, vols, query=""):
        results = u2idx.search("u1", list(vols), query, 999)
        return sorted([x["rp"] for x in results[0]])

    def test_delete_file_search_removes_result(self):
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/report.txt", "wb") as f:
            f.write(b"test report content")
        with open("docs/notes.txt", "wb") as f:
            f.write(b"test notes")

        vcfg = [".::r.,u1:g,e2dsa"]
        self.args = Cfg(v=vcfg, a=["u1:u1"])
        self.asrv = AuthSrv(self.args, self.log)

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)
        allvols = list(self.asrv.vfs.all_vols.values())

        results = self._search_results(self.u2idx, allvols)
        self.assertIn("docs/notes.txt", results)
        self.assertIn("docs/report.txt", results)

        os.remove("docs/report.txt")

        results = self._search_results(self.u2idx, allvols)
        self.assertIn("docs/notes.txt", results)
        self.assertNotIn("docs/report.txt", results)

    def test_rename_file_search_updates_path(self):
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/oldname.txt", "wb") as f:
            f.write(b"test content")

        vcfg = [".::r.,u1:g,e2dsa"]
        self.args = Cfg(v=vcfg, a=["u1:u1"])
        self.asrv = AuthSrv(self.args, self.log)

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)
        allvols = list(self.asrv.vfs.all_vols.values())

        results = self._search_results(self.u2idx, allvols)
        self.assertIn("docs/oldname.txt", results)
        self.assertNotIn("docs/newname.txt", results)

        os.rename("docs/oldname.txt", "docs/newname.txt")

        results = self._search_results(self.u2idx, allvols)
        self.assertNotIn("docs/oldname.txt", results)
        self.assertIn("docs/newname.txt", results)

    def test_move_file_search_updates_path(self):
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("src")
        os.mkdir("dst")
        with open("src/file.txt", "wb") as f:
            f.write(b"test content")

        vcfg = [".::r.,u1:g,e2dsa"]
        self.args = Cfg(v=vcfg, a=["u1:u1"])
        self.asrv = AuthSrv(self.args, self.log)

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)
        allvols = list(self.asrv.vfs.all_vols.values())

        results = self._search_results(self.u2idx, allvols)
        self.assertIn("src/file.txt", results)
        self.assertNotIn("dst/file.txt", results)

        shutil.move("src/file.txt", "dst/file.txt")

        results = self._search_results(self.u2idx, allvols)
        self.assertNotIn("src/file.txt", results)
        self.assertIn("dst/file.txt", results)

    def test_search_with_query_removes_deleted_files(self):
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/important_report.txt", "wb") as f:
            f.write(b"important content")
        with open("docs/temporary_note.txt", "wb") as f:
            f.write(b"temporary content")

        vcfg = [".::r.,u1:g,e2dsa"]
        self.args = Cfg(v=vcfg, a=["u1:u1"])
        self.asrv = AuthSrv(self.args, self.log)

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)
        allvols = list(self.asrv.vfs.all_vols.values())

        results = self._search_results(self.u2idx, allvols, "name like report")
        self.assertIn("docs/important_report.txt", results)

        results = self._search_results(self.u2idx, allvols, "name like note")
        self.assertIn("docs/temporary_note.txt", results)

        os.remove("docs/temporary_note.txt")

        results = self._search_results(self.u2idx, allvols, "name like note")
        self.assertNotIn("docs/temporary_note.txt", results)
        self.assertEqual(len(results), 0)

        results = self._search_results(self.u2idx, allvols, "name like report")
        self.assertIn("docs/important_report.txt", results)

    def test_delete_multiple_files_search_removes_all(self):
        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.makedirs("docs/sub")
        with open("docs/file1.txt", "wb") as f:
            f.write(b"content1")
        with open("docs/sub/file2.txt", "wb") as f:
            f.write(b"content2")
        with open("docs/keep.txt", "wb") as f:
            f.write(b"keep this")

        vcfg = [".::r.,u1:g,e2dsa"]
        self.args = Cfg(v=vcfg, a=["u1:u1"])
        self.asrv = AuthSrv(self.args, self.log)

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)
        allvols = list(self.asrv.vfs.all_vols.values())

        results = self._search_results(self.u2idx, allvols)
        self.assertIn("docs/file1.txt", results)
        self.assertIn("docs/sub/file2.txt", results)
        self.assertIn("docs/keep.txt", results)

        os.remove("docs/file1.txt")
        os.remove("docs/sub/file2.txt")

        results = self._search_results(self.u2idx, allvols)
        self.assertNotIn("docs/file1.txt", results)
        self.assertNotIn("docs/sub/file2.txt", results)
        self.assertIn("docs/keep.txt", results)
