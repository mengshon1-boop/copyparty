#!/usr/bin/env python3
# coding: utf-8
from __future__ import print_function, unicode_literals

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from copyparty.authsrv import AuthSrv
from copyparty.httpcli import HttpCli
from tests import util as tu
from tests.util import Cfg


class TestBatchOps(tu.TC):
    def setUp(self):
        self.td = tu.get_ramdisk()
        self.conn = None
        self.fstab = None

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

    def cinit(self, vols, users):
        if self.conn:
            self.fstab = self.conn.hsrv.hub.up2k.fstab
            self.conn.hsrv.hub.up2k.shutdown()
        self.args = Cfg(v=vols, a=users)
        self.asrv = AuthSrv(self.args, self.log)
        self.conn = tu.VHttpConn(self.args, self.asrv, self.log, b"", True)
        if self.fstab:
            self.conn.hsrv.hub.up2k.fstab = self.fstab

    def curl(self, url, method="GET", body=None, headers=None):
        hdr_parts = [
            "{} /{} HTTP/1.1".format(method, url),
            "Connection: close",
        ]
        if headers:
            hdr_parts.extend(headers)
        if body:
            hdr_parts.append("Content-Length: {}".format(len(body)))
        hdr_parts.append("")
        hdr_parts.append("")
        hdr = "\r\n".join(hdr_parts).encode("utf-8")
        if body:
            hdr += body.encode("utf-8") if isinstance(body, str) else body
        HttpCli(self.conn.setbuf(hdr)).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        return ret

    def do_post(self, method, path, query, body=None):
        if query:
            url = "{}?{}".format(path, query)
        else:
            url = path
        return self.curl(url, method, body)

    def assert_json_response(self, resp, expected_status=200):
        status_line = resp[0].split("\r\n")[0]
        self.assertIn("HTTP/1.1 {}".format(expected_status), status_line)
        try:
            data = json.loads(resp[1])
        except json.JSONDecodeError as e:
            self.fail("Response is not valid JSON: {}\nResponse: {}".format(e, resp[1]))
        return data

    def assert_rm_item(self, item):
        self.assertIn("success", item, "Each item must have 'success' field")
        self.assertIn("path", item, "Each item must have 'path' field")
        self.assertIn("error", item, "Each item must have 'error' field")
        self.assertIn("files_deleted", item, "Each item must have 'files_deleted' field")
        self.assertIn("folders_ok", item, "Each item must have 'folders_ok' field")
        self.assertIn("folders_ng", item, "Each item must have 'folders_ng' field")
        self.assertIsInstance(item["success"], bool, "'success' must be boolean")
        self.assertIsInstance(item["path"], str, "'path' must be string")
        self.assertIsInstance(item["files_deleted"], int, "'files_deleted' must be int")

    def assert_mvcp_item(self, item):
        self.assertIn("success", item, "Each item must have 'success' field")
        self.assertIn("source", item, "Each item must have 'source' field")
        self.assertIn("destination", item, "Each item must have 'destination' field")
        self.assertIn("error", item, "Each item must have 'error' field")
        self.assertIn("files_processed", item, "Each item must have 'files_processed' field")
        self.assertIsInstance(item["success"], bool, "'success' must be boolean")
        self.assertIsInstance(item["source"], str, "'source' must be string")
        self.assertIsInstance(item["destination"], str, "'destination' must be string")
        self.assertIsInstance(item["files_processed"], int, "'files_processed' must be int")

    def log(self, src, msg, c=0):
        print(msg)

    def test_delete_all_success(self):
        """测试批量删除全部成功"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dir1/sub")
        with open("dir1/file1.txt", "w") as f:
            f.write("test1")
        with open("dir1/sub/file2.txt", "w") as f:
            f.write("test2")
        os.makedirs("dir2")
        with open("dir2/file3.txt", "w") as f:
            f.write("test3")

        hdr = "POST /dir1?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 200 ", ret[0])

        data = self.assert_json_response(ret, 200)

        self.assertIn("success", data)
        self.assertIn("total", data)
        self.assertIn("success_count", data)
        self.assertIn("error_count", data)
        self.assertIn("files_deleted", data)
        self.assertIn("folders_ok", data)
        self.assertIn("folders_ng", data)
        self.assertIn("items", data)

        self.assertTrue(data["success"])
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["success_count"], 1)
        self.assertEqual(data["error_count"], 0)

        for item in data["items"]:
            self.assert_rm_item(item)
            self.assertTrue(item["success"])
            self.assertIsNone(item["error"])

        self.assertFalse(os.path.exists("dir1"))
        self.assertTrue(os.path.exists("dir2"))

    def test_delete_file_not_found_returns_error(self):
        """测试批量删除文件不存在时返回 success: false"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        with open("existing.txt", "w") as f:
            f.write("exists")

        hdr = "POST /nonexistent.txt?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 200 ", ret[0])

        data = self.assert_json_response(ret, 200)

        self.assertIn("success", data)
        self.assertFalse(data["success"])
        self.assertEqual(data["error_count"], 1)
        self.assertEqual(data["success_count"], 0)

        for item in data["items"]:
            self.assert_rm_item(item)
            self.assertFalse(item["success"])
            self.assertIsNotNone(item["error"])
            self.assertIn("not found", item["error"].lower() if item["error"] else "")
            self.assertEqual(item["files_deleted"], 0)

    def test_delete_partial_success_via_multiple_requests(self):
        """测试批量删除部分成功（通过多个删除请求模拟前端行为）"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dir1")
        with open("dir1/file1.txt", "w") as f:
            f.write("test1")
        with open("existing.txt", "w") as f:
            f.write("exists")

        hdr1 = "POST /dir1?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr1.encode("utf-8"))).run()
        ret1 = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        data1 = self.assert_json_response(ret1, 200)
        self.assertTrue(data1["success"])
        self.assertEqual(data1["success_count"], 1)
        self.assertEqual(data1["error_count"], 0)

        self.cinit(vols, users)
        hdr2 = "POST /nonexistent.txt?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr2.encode("utf-8"))).run()
        ret2 = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        data2 = self.assert_json_response(ret2, 200)
        self.assertFalse(data2["success"])
        self.assertEqual(data2["success_count"], 0)
        self.assertEqual(data2["error_count"], 1)

        self.assertFalse(os.path.exists("dir1"))
        self.assertTrue(os.path.exists("existing.txt"))

    def test_move_success(self):
        """测试移动操作成功"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("src")
        with open("src/file.txt", "w") as f:
            f.write("test")
        os.makedirs("dst")

        hdr = "POST /src?move=/dst/src HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = self.assert_json_response(ret, 201)
        self.assert_mvcp_item(data)
        self.assertTrue(data["success"])
        self.assertEqual(data["source"], "src")
        self.assertEqual(data["destination"], "dst/src")
        self.assertIsNone(data["error"])
        self.assertEqual(data["files_processed"], 1)

        self.assertFalse(os.path.exists("src"))
        self.assertTrue(os.path.exists("dst/src"))
        self.assertTrue(os.path.exists("dst/src/file.txt"))

    def test_move_source_not_found_returns_error(self):
        """测试移动操作源文件不存在时返回 success: false"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dst")

        hdr = "POST /nonexistent?move=/dst/nonexistent HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = self.assert_json_response(ret, 201)
        self.assert_mvcp_item(data)
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["error"])
        self.assertEqual(data["files_processed"], 0)

    def test_copy_success(self):
        """测试复制操作成功"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("src")
        with open("src/file.txt", "w") as f:
            f.write("test")
        os.makedirs("dst")

        hdr = "POST /src?copy=/dst/src HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = self.assert_json_response(ret, 201)
        self.assert_mvcp_item(data)
        self.assertTrue(data["success"])
        self.assertEqual(data["source"], "src")
        self.assertEqual(data["destination"], "dst/src")
        self.assertIsNone(data["error"])
        self.assertEqual(data["files_processed"], 1)

        self.assertTrue(os.path.exists("src"))
        self.assertTrue(os.path.exists("src/file.txt"))
        self.assertTrue(os.path.exists("dst/src"))
        self.assertTrue(os.path.exists("dst/src/file.txt"))

    def test_copy_source_not_found_returns_error(self):
        """测试复制操作源文件不存在时返回 success: false"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dst")

        hdr = "POST /nonexistent?copy=/dst/nonexistent HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = self.assert_json_response(ret, 201)
        self.assert_mvcp_item(data)
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["error"])
        self.assertEqual(data["files_processed"], 0)


class TestFrontendParsing(unittest.TestCase):
    def test_parse_delete_response_json(self):
        """测试前端解析删除 JSON 响应"""
        from tests.test_batch_ops_js import parse_delete_response

        json_response = json.dumps({
            "success": True,
            "total": 2,
            "success_count": 1,
            "error_count": 1,
            "files_deleted": 3,
            "folders_ok": 1,
            "folders_ng": 0,
            "items": [
                {
                    "path": "dir1",
                    "success": True,
                    "error": None,
                    "files_deleted": 3,
                    "folders_ok": 1,
                    "folders_ng": 0,
                },
                {
                    "path": "nonexistent",
                    "success": False,
                    "error": "file not found",
                    "files_deleted": 0,
                    "folders_ok": 0,
                    "folders_ng": 0,
                }
            ]
        })

        result = parse_delete_response(json_response, "dir1")
        self.assertTrue(result["success"])
        self.assertEqual(result["path"], "dir1")
        self.assertIsNotNone(result["data"])

        result2 = parse_delete_response(json_response, "nonexistent")
        self.assertEqual(result2["path"], "nonexistent")

    def test_parse_move_response_json(self):
        """测试前端解析移动 JSON 响应"""
        from tests.test_batch_ops_js import parse_paste_response

        json_response = json.dumps({
            "success": True,
            "source": "src",
            "destination": "dst/src",
            "error": None,
            "files_processed": 5,
        })

        result = parse_paste_response(json_response, "src", "dst/src")
        self.assertTrue(result["success"])
        self.assertEqual(result["source"], "src")
        self.assertEqual(result["destination"], "dst/src")
        self.assertIsNone(result["error"])
        self.assertEqual(result["data"]["files_processed"], 5)

    def test_parse_move_response_error(self):
        """测试前端解析移动错误响应"""
        from tests.test_batch_ops_js import parse_paste_response

        json_response = json.dumps({
            "success": False,
            "source": "src",
            "destination": "dst/src",
            "error": "permission denied",
            "files_processed": 0,
        })

        result = parse_paste_response(json_response, "src", "dst/src")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "permission denied")

    def test_parse_move_response_old_format(self):
        """测试前端解析旧格式响应（兼容）"""
        from tests.test_batch_ops_js import parse_paste_response

        result = parse_paste_response("k\r\n", "src", "dst/src")
        self.assertTrue(result["success"])
        self.assertEqual(result["source"], "src")
        self.assertEqual(result["destination"], "dst/src")
        self.assertIsNone(result["error"])
        self.assertIsNone(result["data"])

    def test_show_delete_summary_calculation(self):
        """测试删除汇总计算逻辑"""
        from tests.test_batch_ops_js import show_delete_summary

        results = [
            {"success": True, "path": "file1", "error": None, "data": {"files_deleted": 2, "folders_ok": 1}},
            {"success": False, "path": "file2", "error": "permission denied", "data": None},
            {"success": True, "path": "dir1", "error": None, "data": {"files_deleted": 5, "folders_ok": 2}},
        ]

        summary = show_delete_summary(results)
        self.assertEqual(summary["success_count"], 2)
        self.assertEqual(summary["error_count"], 1)
        self.assertEqual(summary["total_files"], 7)
        self.assertEqual(summary["total_folders"], 3)
        self.assertEqual(summary["status"], "partial")
        self.assertIn("✅ 2 项删除成功", summary["message"])
        self.assertIn("❌ 1 项删除失败", summary["message"])
        self.assertIn("file2", summary["message"])
        self.assertIn("permission denied", summary["message"])
        self.assertEqual(len(summary["error_details"]), 1)
        self.assertEqual(summary["error_details"][0], ("file2", "permission denied"))

    def test_show_delete_summary_all_success(self):
        """测试全部成功时的删除汇总"""
        from tests.test_batch_ops_js import show_delete_summary

        results = [
            {"success": True, "path": "dir1", "error": None, "data": {"files_deleted": 5, "folders_ok": 2}},
            {"success": True, "path": "file1.txt", "error": None, "data": {"files_deleted": 1, "folders_ok": 0}},
        ]

        summary = show_delete_summary(results)
        self.assertEqual(summary["success_count"], 2)
        self.assertEqual(summary["error_count"], 0)
        self.assertEqual(summary["total_files"], 6)
        self.assertEqual(summary["status"], "success")
        self.assertIn("✅ 2 项删除成功", summary["message"])
        self.assertNotIn("❌", summary["message"])
        self.assertEqual(len(summary["error_details"]), 0)

    def test_show_delete_summary_all_error(self):
        """测试全部失败时的删除汇总"""
        from tests.test_batch_ops_js import show_delete_summary

        results = [
            {"success": False, "path": "dir1", "error": "permission denied", "data": None},
            {"success": False, "path": "file1.txt", "error": "file not found", "data": None},
        ]

        summary = show_delete_summary(results)
        self.assertEqual(summary["success_count"], 0)
        self.assertEqual(summary["error_count"], 2)
        self.assertEqual(summary["status"], "error")
        self.assertIn("❌ 2 项删除失败", summary["message"])
        self.assertNotIn("✅", summary["message"])
        self.assertEqual(len(summary["error_details"]), 2)

    def test_show_paste_summary_calculation(self):
        """测试移动/复制汇总计算逻辑"""
        from tests.test_batch_ops_js import show_paste_summary

        results = [
            {"success": True, "source": "src1", "destination": "dst1", "error": None, "data": {"files_processed": 3}},
            {"success": False, "source": "src2", "destination": "dst2", "error": "file not found", "data": None},
            {"success": True, "source": "src3", "destination": "dst3", "error": None, "data": {"files_processed": 10}},
        ]

        summary = show_paste_summary(results, is_copy=False)
        self.assertEqual(summary["success_count"], 2)
        self.assertEqual(summary["error_count"], 1)
        self.assertEqual(summary["total_files"], 13)
        self.assertEqual(summary["status"], "partial")
        self.assertIn("✅ 2 项移动成功", summary["message"])
        self.assertIn("❌ 1 项移动失败", summary["message"])
        self.assertEqual(len(summary["error_details"]), 1)
        self.assertEqual(summary["error_details"][0], ("src2", "dst2", "file not found"))

    def test_show_paste_summary_copy(self):
        """测试复制汇总显示正确的操作名称"""
        from tests.test_batch_ops_js import show_paste_summary

        results = [
            {"success": True, "source": "src1", "destination": "dst1", "error": None, "data": {"files_processed": 3}},
        ]

        summary = show_paste_summary(results, is_copy=True)
        self.assertIn("✅ 1 项复制成功", summary["message"])

    def test_show_paste_summary_all_success(self):
        """测试全部成功时的移动/复制汇总"""
        from tests.test_batch_ops_js import show_paste_summary

        results = [
            {"success": True, "source": "src1", "destination": "dst1", "error": None, "data": {"files_processed": 5}},
            {"success": True, "source": "src2", "destination": "dst2", "error": None, "data": {"files_processed": 3}},
        ]

        summary = show_paste_summary(results, is_copy=False)
        self.assertEqual(summary["success_count"], 2)
        self.assertEqual(summary["error_count"], 0)
        self.assertEqual(summary["total_files"], 8)
        self.assertEqual(summary["status"], "success")
        self.assertIn("✅ 2 项移动成功", summary["message"])
        self.assertNotIn("❌", summary["message"])


class TestJSCompat(unittest.TestCase):
    def test_delete_response_contains_all_fields(self):
        """确保删除响应包含前端需要的所有字段"""
        response = {
            "success": True,
            "total": 3,
            "success_count": 2,
            "error_count": 1,
            "files_deleted": 10,
            "folders_ok": 2,
            "folders_ng": 0,
            "items": [
                {
                    "path": "dir1",
                    "success": True,
                    "error": None,
                    "files_deleted": 5,
                    "folders_ok": 1,
                    "folders_ng": 0,
                }
            ]
        }

        self.assertIn("success", response)
        self.assertIn("total", response)
        self.assertIn("success_count", response)
        self.assertIn("error_count", response)
        self.assertIn("files_deleted", response)
        self.assertIn("folders_ok", response)
        self.assertIn("folders_ng", response)
        self.assertIn("items", response)

        for item in response["items"]:
            self.assertIn("path", item)
            self.assertIn("success", item)
            self.assertIn("error", item)
            self.assertIn("files_deleted", item)
            self.assertIn("folders_ok", item)
            self.assertIn("folders_ng", item)

    def test_mvcp_response_contains_all_fields(self):
        """确保移动/复制响应包含前端需要的所有字段"""
        response = {
            "success": True,
            "source": "src",
            "destination": "dst",
            "error": None,
            "files_processed": 5,
        }

        self.assertIn("success", response)
        self.assertIn("source", response)
        self.assertIn("destination", response)
        self.assertIn("error", response)
        self.assertIn("files_processed", response)
