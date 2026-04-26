#!/usr/bin/env python3
# coding: utf-8
from __future__ import print_function, unicode_literals

import json
import os
import shutil
import tempfile
import unittest

from copyparty.authsrv import AuthSrv
from copyparty.httpcli import HttpCli
from tests import util as tu
from tests.util import Cfg


class TestFilelistSync(tu.TC):
    def setUp(self):
        self.td = tu.get_ramdisk()

    def tearDown(self):
        if self.conn:
            self.conn.shutdown()
        os.chdir(tempfile.gettempdir())
        shutil.rmtree(self.td)

    def reset(self):
        td = os.path.join(self.td, "vfs")
        if os.path.exists(td):
            shutil.rmtree(td)
        os.mkdir(td)
        os.chdir(td)
        return td

    def cinit(self):
        if self.conn:
            self.fstab = self.conn.hsrv.hub.up2k.fstab
            self.conn.hsrv.hub.up2k.shutdown()
        self.asrv = AuthSrv(self.args, self.log)
        self.conn = tu.VHttpConn(self.args, self.asrv, self.log, b"", True)
        if self.fstab:
            self.conn.hsrv.hub.up2k.fstab = self.fstab

    def test_upload_then_list(self):
        """
        Test that after uploading a file, it appears in the file list.
        This tests the server-side behavior - the client-side refresh
        logic is in browser.js and up2k.js.
        """
        print("\n\n\033[0;7m# test_upload_then_list \033[0m")

        self.args = Cfg(v=[".::A"], a=[])
        self.reset()
        self.cinit()

        fn = "testfile.txt"
        data = b"hello world"
        chash = "LPJNul-wow4m6BmQXwKk9Z14sZrjQV9l2g3TphFd9FPE"
        wark = "76r42f"

        hs = self.handshake("", fn, chash, len(data))
        self.assertEqual(hs["wark"], wark)

        self.put_chunk("", wark, chash, data)

        ls_result = self.list_files("")
        files = ls_result.get("files", [])
        filenames = [f["href"] for f in files]

        self.assertIn(fn, filenames, "Uploaded file should appear in file list")

    def test_delete_then_list(self):
        """
        Test that after deleting a file, it no longer appears in the file list.
        """
        print("\n\n\033[0;7m# test_delete_then_list \033[0m")

        self.args = Cfg(v=[".::A"], a=[])
        self.reset()
        self.cinit()

        fn = "file_to_delete.txt"
        data = b"delete me"
        chash = "7J3uwxuA1K9rW5fGZnbhF1pYgixCdJZ8i8vScUj5RJA"
        wark = "76r3sj"

        hs = self.handshake("", fn, chash, len(data))
        self.assertEqual(hs["wark"], wark)
        self.put_chunk("", wark, chash, data)

        ls_result = self.list_files("")
        files = ls_result.get("files", [])
        filenames = [f["href"] for f in files]
        self.assertIn(fn, filenames, "File should exist before deletion")

        self.delete_file(fn)

        ls_result = self.list_files("")
        files = ls_result.get("files", [])
        filenames = [f["href"] for f in files]
        self.assertNotIn(fn, filenames, "File should not exist after deletion")

    def test_rename_then_list(self):
        """
        Test that after renaming a file, the new name appears and old name disappears.
        """
        print("\n\n\033[0;7m# test_rename_then_list \033[0m")

        self.args = Cfg(v=[".::A"], a=[])
        self.reset()
        self.cinit()

        old_fn = "old_name.txt"
        new_fn = "new_name.txt"
        data = b"rename me"
        chash = "7J3uwxuA1K9rW5fGZnbhF1pYgixCdJZ8i8vScUj5RJA"
        wark = "76r3sj"

        hs = self.handshake("", old_fn, chash, len(data))
        self.assertEqual(hs["wark"], wark)
        self.put_chunk("", wark, chash, data)

        ls_result = self.list_files("")
        files = ls_result.get("files", [])
        filenames = [f["href"] for f in files]
        self.assertIn(old_fn, filenames, "Old name should exist before rename")
        self.assertNotIn(new_fn, filenames, "New name should not exist before rename")

        self.rename_file(old_fn, new_fn)

        ls_result = self.list_files("")
        files = ls_result.get("files", [])
        filenames = [f["href"] for f in files]
        self.assertNotIn(old_fn, filenames, "Old name should not exist after rename")
        self.assertIn(new_fn, filenames, "New name should exist after rename")

    def test_multiple_operations(self):
        """
        Test multiple file operations in sequence.
        """
        print("\n\n\033[0;7m# test_multiple_operations \033[0m")

        self.args = Cfg(v=[".::A"], a=[])
        self.reset()
        self.cinit()

        files_to_upload = [
            ("file1.txt", b"content1", "LPJNul-wow4m6BmQXwKk9Z14sZrjQV9l2g3TphFd9FPE", "76r42f"),
            ("file2.txt", b"content2", "7J3uwxuA1K9rW5fGZnbhF1pYgixCdJZ8i8vScUj5RJA", "76r3sj"),
        ]

        for fn, data, chash, wark in files_to_upload:
            hs = self.handshake("", fn, chash, len(data))
            self.put_chunk("", hs["wark"], chash, data)

        ls_result = self.list_files("")
        filenames = [f["href"] for f in ls_result.get("files", [])]
        for fn, _, _, _ in files_to_upload:
            self.assertIn(fn, filenames, f"{fn} should be in list")

        self.delete_file("file1.txt")
        self.rename_file("file2.txt", "file2_renamed.txt")

        ls_result = self.list_files("")
        filenames = [f["href"] for f in ls_result.get("files", [])]
        self.assertNotIn("file1.txt", filenames, "Deleted file should not be in list")
        self.assertNotIn("file2.txt", filenames, "Old name should not be in list")
        self.assertIn("file2_renamed.txt", filenames, "Renamed file should be in list")

    def handshake(self, dn, fn, chash, size):
        hdr = "POST /%s/ HTTP/1.1\r\nConnection: close\r\nContent-Type: text/plain\r\nContent-Length: %d\r\n\r\n"
        msg = {"name": fn, "size": size, "lmod": 1234567890, "life": 0, "hash": [chash]}
        buf = json.dumps(msg).encode("utf-8")
        buf = (hdr % (dn, len(buf))).encode("utf-8") + buf
        print("HS -->", buf[:100])
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("HS <--", ret[0][:80])
        return json.loads(ret[1])

    def put_chunk(self, dn, wark, chash, data):
        msg = [
            "POST /%s/ HTTP/1.1" % (dn,),
            "Connection: close",
            "Content-Type: application/octet-stream",
            "Content-Length: %d" % len(data),
            "X-Up2k-Hash: " + chash,
            "X-Up2k-Wark: " + wark,
            "",
        ]
        buf = "\r\n".join(msg).encode("utf-8") + data
        print("PUT -->", buf[:80])
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("PUT <--", ret)
        self.assertEqual(ret[1], "thank")

    def list_files(self, path):
        if not path.startswith("/"):
            path = "/" + path
        if not path.endswith("/"):
            path = path + "/"

        hdr = "GET %s?ls HTTP/1.1\r\nConnection: close\r\n\r\n"
        buf = (hdr % (path,)).encode("utf-8")
        print("LS -->", buf.strip())
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("LS <-- status:", ret[0][:60])
        return json.loads(ret[1])

    def delete_file(self, fn):
        if not fn.startswith("/"):
            fn = "/" + fn

        hdr = "POST %s?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        buf = (hdr % (fn,)).encode("utf-8")
        print("DEL -->", buf.strip())
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("DEL <--", ret[0][:80])
        self.assertStart("HTTP/1.1 200 ", ret[0])

    def rename_file(self, src, dst):
        if not src.startswith("/"):
            src = "/" + src
        if not dst.startswith("/"):
            dst = "/" + dst

        hdr = "POST %s?move=%s HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        buf = (hdr % (src, dst)).encode("utf-8")
        print("MV -->", buf.strip())
        HttpCli(self.conn.setbuf(buf)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        print("MV <--", ret[0][:80])
        self.assertStart("HTTP/1.1 201 ", ret[0])

    def log(self, src, msg, c=0):
        print(msg)


if __name__ == "__main__":
    unittest.main()
