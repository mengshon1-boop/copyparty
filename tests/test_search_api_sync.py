#!/usr/bin/env python3
# coding: utf-8
from __future__ import print_function, unicode_literals

import json
import os
import shutil
import tempfile
import unittest

from copyparty.__init__ import PY2
from copyparty.authsrv import AuthSrv
from copyparty.httpcli import HttpCli
from copyparty.u2idx import U2idx
from copyparty.up2k import Up2k
from tests import util as tu
from tests.util import Cfg


RCLONE_DELETE = """DELETE /%s HTTP/1.1
Host: 127.0.0.1:3923
User-Agent: rclone/v1.67.0
PW: u1
Referer: http://127.0.0.1:3923/
Accept-Encoding: gzip

"""


class TestSearchApiSync(tu.TC):
    def __init__(self, *a, **ka):
        super(TestSearchApiSync, self).__init__(*a, **ka)
        self.is_dut = True
        self.conn = None
        self.fstab = None

    def setUp(self):
        self.td = tu.get_ramdisk()
        self.conn = None
        self.up2k = None
        self.u2idx = None

    def tearDown(self):
        if self.u2idx:
            self.u2idx.shutdown()
            self.u2idx = None
        if self.up2k:
            self.up2k.shutdown()
            self.up2k = None
        if self.conn:
            self.conn.shutdown()
            self.conn = None
        os.chdir(tempfile.gettempdir())
        shutil.rmtree(self.td, ignore_errors=True)

    def log(self, src, msg, c=0):
        print(msg)

    def req(self, q):
        h, b = q.split("\n\n", 1)
        q = h.replace("\n", "\r\n") + "\r\n\r\n" + b
        conn = self.conn.setbuf(q.encode("utf-8"))
        HttpCli(conn).run()
        return conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)

    def cinit(self):
        if self.conn:
            self.fstab = self.conn.hsrv.hub.up2k.fstab
            self.conn.hsrv.hub.up2k.shutdown()
        self.asrv = AuthSrv(self.args, self.log)
        self.conn = tu.VHttpConn(self.args, self.asrv, self.log, b"", True)
        if self.fstab:
            self.conn.hsrv.hub.up2k.fstab = self.fstab

        self.up2k = Up2k(self)
        self.u2idx = U2idx(self)

    def curl(self, url):
        h = "GET /%s HTTP/1.1\r\nPW: u1\r\nConnection: close\r\n\r\n"
        buf = (h % (url,)).encode("utf-8")
        HttpCli(self.conn.setbuf(buf)).run()
        resp = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        return resp

    def search_results(self, query=""):
        allvols = list(self.asrv.vfs.all_vols.values())
        hits, taglist, trunc = self.u2idx.search("u1", allvols, query, 999)
        return sorted([h["rp"] for h in hits])

    def do_mv(self, src, dst):
        hdr = "POST /%s?move=/%s HTTP/1.1\r\nPW: u1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        buf = (hdr % (src, dst)).encode("utf-8")
        print("MV [%s] => [%s]" % (src, dst))
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("MV <-- ", ret[0][:100] if ret[0] else "")
        self.assertStart("HTTP/1.1 201 Created\r", ret[0])
        return ret

    def do_delete(self, path):
        print("DELETE [%s]" % (path,))
        ret = self.req(RCLONE_DELETE % (path,))
        print("DELETE <-- ", ret[0][:100] if ret[0] else "")
        return ret

    def check_file_accessible(self, path):
        h, b = self.curl(path)
        print("CHECK [%s] => %s" % (path, h[:50] if h else ""))
        return "200" in h

    def test_api_delete_file_search_removes_result(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/report.txt", "wb") as f:
            f.write(b"test report content")
        with open("docs/notes.txt", "wb") as f:
            f.write(b"test notes")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("docs/notes.txt", results)
        self.assertIn("docs/report.txt", results)

        for rp in results:
            self.assertTrue(self.check_file_accessible(rp), "File %s should be accessible" % rp)

        h, b = self.do_delete("docs/report.txt")
        self.assertStart("HTTP/1.1 200 OK\r", h)

        results = self.search_results("")
        self.assertIn("docs/notes.txt", results)
        self.assertNotIn("docs/report.txt", results)

        self.assertTrue(self.check_file_accessible("docs/notes.txt"))
        h, b = self.curl("docs/report.txt")
        self.assertNotIn("200", h)

    def test_api_rename_file_search_updates_path(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/oldname.txt", "wb") as f:
            f.write(b"test content")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("docs/oldname.txt", results)
        self.assertNotIn("docs/newname.txt", results)

        for rp in results:
            self.assertTrue(self.check_file_accessible(rp), "File %s should be accessible" % rp)

        self.do_mv("docs/oldname.txt", "docs/newname.txt")

        results = self.search_results("")
        self.assertNotIn("docs/oldname.txt", results)
        self.assertIn("docs/newname.txt", results)

        self.assertTrue(self.check_file_accessible("docs/newname.txt"))
        h, b = self.curl("docs/oldname.txt")
        self.assertNotIn("200", h)

    def test_api_move_file_search_updates_path(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("src")
        os.mkdir("dst")
        with open("src/file.txt", "wb") as f:
            f.write(b"test content")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("src/file.txt", results)
        self.assertNotIn("dst/file.txt", results)

        for rp in results:
            self.assertTrue(self.check_file_accessible(rp), "File %s should be accessible" % rp)

        self.do_mv("src/file.txt", "dst/file.txt")

        results = self.search_results("")
        self.assertNotIn("src/file.txt", results)
        self.assertIn("dst/file.txt", results)

        self.assertTrue(self.check_file_accessible("dst/file.txt"))
        h, b = self.curl("src/file.txt")
        self.assertNotIn("200", h)

    def test_api_search_with_query_removes_deleted_files(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("docs")
        with open("docs/important_report.txt", "wb") as f:
            f.write(b"important content")
        with open("docs/temporary_note.txt", "wb") as f:
            f.write(b"temporary content")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("name like %report%")
        self.assertIn("docs/important_report.txt", results)

        results = self.search_results("name like %note%")
        self.assertIn("docs/temporary_note.txt", results)

        h, b = self.do_delete("docs/temporary_note.txt")
        self.assertStart("HTTP/1.1 200 OK\r", h)

        results = self.search_results("name like %note%")
        self.assertNotIn("docs/temporary_note.txt", results)
        self.assertEqual(len(results), 0)

        results = self.search_results("name like %report%")
        self.assertIn("docs/important_report.txt", results)
        self.assertTrue(self.check_file_accessible("docs/important_report.txt"))

    def test_search_results_links_return_200(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.mkdir("files")
        with open("files/accessible.txt", "wb") as f:
            f.write(b"accessible content")
        with open("files/another.txt", "wb") as f:
            f.write(b"another file")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("files/accessible.txt", results)
        self.assertIn("files/another.txt", results)

        for rp in results:
            h, b = self.curl(rp)
            self.assertIn("200", h, "Search result path %s should return 200, got: %s" % (rp, h[:50]))

        h, b = self.do_delete("files/accessible.txt")
        self.assertStart("HTTP/1.1 200 OK\r", h)

        results = self.search_results("")
        self.assertNotIn("files/accessible.txt", results)
        self.assertIn("files/another.txt", results)

        self.assertTrue(self.check_file_accessible("files/another.txt"))

    def test_move_folder_search_updates_all_paths(self):
        if PY2:
            raise unittest.SkipTest()

        td = os.path.join(self.td, "vfs")
        os.mkdir(td)
        os.chdir(td)

        os.makedirs("old/sub")
        with open("old/file1.txt", "wb") as f:
            f.write(b"content1")
        with open("old/sub/file2.txt", "wb") as f:
            f.write(b"content2")

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("old/file1.txt", results)
        self.assertIn("old/sub/file2.txt", results)

        for rp in results:
            self.assertTrue(self.check_file_accessible(rp), "File %s should be accessible" % rp)

        self.do_mv("old", "new")

        results = self.search_results("")
        self.assertNotIn("old/file1.txt", results)
        self.assertNotIn("old/sub/file2.txt", results)
        self.assertIn("new/file1.txt", results)
        self.assertIn("new/sub/file2.txt", results)

        self.assertTrue(self.check_file_accessible("new/file1.txt"))
        self.assertTrue(self.check_file_accessible("new/sub/file2.txt"))

    def test_api_delete_multiple_files_search_removes_all(self):
        if PY2:
            raise unittest.SkipTest()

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

        self.args = Cfg(v=["::A"], a=["u1:u1"], e2dsa=True)
        self.cinit()

        results = self.search_results("")
        self.assertIn("docs/file1.txt", results)
        self.assertIn("docs/sub/file2.txt", results)
        self.assertIn("docs/keep.txt", results)

        for rp in results:
            self.assertTrue(self.check_file_accessible(rp), "File %s should be accessible" % rp)

        h, b = self.do_delete("docs/file1.txt")
        self.assertStart("HTTP/1.1 200 OK\r", h)

        h, b = self.do_delete("docs/sub/file2.txt")
        self.assertStart("HTTP/1.1 200 OK\r", h)

        results = self.search_results("")
        self.assertNotIn("docs/file1.txt", results)
        self.assertNotIn("docs/sub/file2.txt", results)
        self.assertIn("docs/keep.txt", results)

        self.assertTrue(self.check_file_accessible("docs/keep.txt"))
