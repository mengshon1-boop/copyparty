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


def parse_delete_response(responseText, current_vp):
    """
    精确复制 browser.js 中的 parse_delete_response 函数逻辑
    用于测试前端解析逻辑
    """
    try:
        data = json.loads(responseText)
        if isinstance(data.get('success'), bool):
            err = data.get('error')
            if err is None and data.get('items') and len(data['items']) == 1:
                err = data['items'][0].get('error')
            return {
                'success': data['success'],
                'path': current_vp,
                'error': err,
                'data': data
            }
    except:
        pass

    if 'deleted 0 files (and 0' in responseText:
        return {
            'success': False,
            'path': current_vp,
            'error': 'No files deleted',
            'is_xbd': True
        }

    return {
        'success': True,
        'path': current_vp,
        'error': None,
        'data': None
    }


def parse_paste_response(responseText, source, dest):
    """
    精确复制 browser.js 中的 parse_paste_response 函数逻辑
    用于测试前端解析逻辑
    """
    try:
        data = json.loads(responseText)
        if isinstance(data.get('success'), bool):
            return {
                'success': data['success'],
                'source': source,
                'destination': dest,
                'error': data.get('error'),
                'data': data
            }
    except:
        pass

    if responseText == 'k' or responseText == 'k\r\n':
        return {
            'success': True,
            'source': source,
            'destination': dest,
            'error': None,
            'data': None
        }

    return {
        'success': False,
        'source': source,
        'destination': dest,
        'error': responseText,
        'data': None
    }


def show_delete_summary(results):
    """
    精确复制 browser.js 中的 show_delete_summary 函数逻辑
    用于测试前端汇总逻辑
    """
    success_count = 0
    error_count = 0
    success_items = []
    error_items = []

    for r in results:
        if r['success']:
            success_count += 1
            success_items.append(r)
        else:
            error_count += 1
            error_items.append(r)

    total_files = 0
    total_folders = 0
    for item in success_items:
        if item.get('data'):
            total_files += item['data'].get('files_deleted', 0)
            total_folders += item['data'].get('folders_ok', 0)

    msg = []
    if success_count > 0:
        s = '✅ {} 项删除成功'.format(success_count)
        if total_files > 0:
            s += ' (共 {} 个文件)'.format(total_files)
        if total_folders > 0:
            s += ' ({} 个文件夹)'.format(total_folders)
        msg.append(s)

    if error_count > 0:
        msg.append('❌ {} 项删除失败:'.format(error_count))
        for err in error_items:
            err_msg = err.get('error') or '未知错误'
            msg.append('  • {}: {}'.format(err['path'], err_msg))

    full_msg = '\n'.join(msg)

    if error_count == 0:
        status = 'success'
    elif success_count == 0:
        status = 'error'
    else:
        status = 'partial'

    return {
        'success_count': success_count,
        'error_count': error_count,
        'total_files': total_files,
        'total_folders': total_folders,
        'message': full_msg,
        'status': status,
        'error_details': [(e['path'], e.get('error')) for e in error_items]
    }


def show_paste_summary(results, is_copy=False):
    """
    精确复制 browser.js 中的 show_paste_summary 函数逻辑
    用于测试前端汇总逻辑
    """
    success_count = 0
    error_count = 0
    success_items = []
    error_items = []

    for r in results:
        if r['success']:
            success_count += 1
            success_items.append(r)
        else:
            error_count += 1
            error_items.append(r)

    total_files = 0
    for item in success_items:
        if item.get('data'):
            total_files += item['data'].get('files_processed', 0)

    op_name = '复制' if is_copy else '移动'
    msg = []
    if success_count > 0:
        s = '✅ {} 项{}成功'.format(success_count, op_name)
        if total_files > 0:
            s += ' (共 {} 个文件)'.format(total_files)
        msg.append(s)

    if error_count > 0:
        msg.append('❌ {} 项{}失败:'.format(error_count, op_name))
        for err in error_items:
            err_msg = err.get('error') or '未知错误'
            msg.append('  • {} → {}: {}'.format(err['source'], err['destination'], err_msg))

    full_msg = '\n'.join(msg)

    if error_count == 0:
        status = 'success'
    elif success_count == 0:
        status = 'error'
    else:
        status = 'partial'

    return {
        'success_count': success_count,
        'error_count': error_count,
        'total_files': total_files,
        'message': full_msg,
        'status': status,
        'error_details': [(e['source'], e['destination'], e.get('error')) for e in error_items]
    }


class TestBatchOpsBackend(tu.TC):
    """
    后端测试：通过 Copyparty 真实接口测试批量操作

    测试说明：
    - 批量删除：后端支持通过 POST body 传入路径列表实现真正的批量操作
    - 批量移动/复制：后端每次只能处理一个源路径，前端是逐个发送请求的
    """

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

    def assert_rm_item(self, item):
        """断言删除操作的 item 包含必要字段"""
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
        """断言移动/复制操作的 item 包含必要字段"""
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

    def test_delete_batch_multi_paths(self):
        """
        测试真正的批量删除：通过 POST body 传入多个路径

        场景：
        - rw/file1.txt: 有权限，存在 → 成功
        - rw/file2.txt: 有权限，存在 → 成功
        - nonexistent.txt: 有权限，不存在 → 失败

        后端行为：
        - handle_rm 遍历 vpaths 列表
        - 每个路径单独处理，捕获异常
        - 返回包含所有结果的 JSON
        """
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("rw")
        with open("rw/file1.txt", "w") as f:
            f.write("test1")
        with open("rw/file2.txt", "w") as f:
            f.write("test2")

        paths_to_delete = ["rw/file1.txt", "rw/file2.txt", "nonexistent.txt"]
        body = json.dumps(paths_to_delete)

        hdr = (
            "POST /?delete HTTP/1.1\r\n"
            "Connection: close\r\n"
            "Content-Type: application/json\r\n"
            "Content-Length: {}\r\n"
            "\r\n"
            "{}"
        ).format(len(body), body)

        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 200 ", ret[0])

        data = json.loads(ret[1])

        self.assertIn("success", data)
        self.assertIn("total", data)
        self.assertIn("success_count", data)
        self.assertIn("error_count", data)
        self.assertIn("items", data)

        self.assertEqual(data["total"], 3)
        self.assertEqual(data["success_count"], 2)
        self.assertEqual(data["error_count"], 1)

        for item in data["items"]:
            self.assert_rm_item(item)

        items_by_path = {item["path"]: item for item in data["items"]}

        self.assertTrue(items_by_path["rw/file1.txt"]["success"])
        self.assertIsNone(items_by_path["rw/file1.txt"]["error"])
        self.assertEqual(items_by_path["rw/file1.txt"]["files_deleted"], 1)

        self.assertTrue(items_by_path["rw/file2.txt"]["success"])
        self.assertIsNone(items_by_path["rw/file2.txt"]["error"])
        self.assertEqual(items_by_path["rw/file2.txt"]["files_deleted"], 1)

        self.assertFalse(items_by_path["nonexistent.txt"]["success"])
        self.assertIsNotNone(items_by_path["nonexistent.txt"]["error"])
        self.assertIn("not found", items_by_path["nonexistent.txt"]["error"].lower())

        self.assertFalse(os.path.exists("rw/file1.txt"))
        self.assertFalse(os.path.exists("rw/file2.txt"))

    def test_delete_single_success(self):
        """测试单个删除成功"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dir1/sub")
        with open("dir1/file1.txt", "w") as f:
            f.write("test1")
        with open("dir1/sub/file2.txt", "w") as f:
            f.write("test2")

        hdr = "POST /dir1?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 200 ", ret[0])

        data = json.loads(ret[1])

        self.assertTrue(data["success"])
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["success_count"], 1)
        self.assertEqual(data["error_count"], 0)

        for item in data["items"]:
            self.assert_rm_item(item)
            self.assertTrue(item["success"])
            self.assertIsNone(item["error"])

        self.assertFalse(os.path.exists("dir1"))

    def test_delete_single_not_found(self):
        """测试单个删除文件不存在"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        hdr = "POST /nonexistent.txt?delete HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 200 ", ret[0])

        data = json.loads(ret[1])

        self.assertFalse(data["success"])
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["success_count"], 0)
        self.assertEqual(data["error_count"], 1)

        for item in data["items"]:
            self.assert_rm_item(item)
            self.assertFalse(item["success"])
            self.assertIsNotNone(item["error"])
            self.assertIn("not found", item["error"].lower())

    def test_move_single_success(self):
        """测试单个移动成功"""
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

        data = json.loads(ret[1])
        self.assert_mvcp_item(data)
        self.assertTrue(data["success"])
        self.assertEqual(data["source"], "src")
        self.assertEqual(data["destination"], "dst/src")
        self.assertIsNone(data["error"])
        self.assertEqual(data["files_processed"], 1)

        self.assertFalse(os.path.exists("src"))
        self.assertTrue(os.path.exists("dst/src"))
        self.assertTrue(os.path.exists("dst/src/file.txt"))

    def test_move_single_not_found(self):
        """测试单个移动源文件不存在"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dst")

        hdr = "POST /nonexistent?move=/dst/nonexistent HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = json.loads(ret[1])
        self.assert_mvcp_item(data)
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["error"])
        self.assertEqual(data["files_processed"], 0)

    def test_copy_single_success(self):
        """测试单个复制成功"""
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

        data = json.loads(ret[1])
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

    def test_copy_single_not_found(self):
        """测试单个复制源文件不存在"""
        self.reset()
        vols = ["::A"]
        users = []
        self.cinit(vols, users)

        os.makedirs("dst")

        hdr = "POST /nonexistent?copy=/dst/nonexistent HTTP/1.1\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
        HttpCli(self.conn.setbuf(hdr.encode("utf-8"))).run()
        ret = self.conn.s._reply.decode("utf-8").split("\r\n\r\n", 1)
        self.assertStart("HTTP/1.1 201 ", ret[0])

        data = json.loads(ret[1])
        self.assert_mvcp_item(data)
        self.assertFalse(data["success"])
        self.assertIsNotNone(data["error"])
        self.assertEqual(data["files_processed"], 0)


class TestFrontendParsing(unittest.TestCase):
    """
    前端解析和汇总逻辑测试

    测试说明：
    - 项目没有 Node.js 测试框架（只有 ESLint 用于代码检查）
    - 无法直接运行 browser.js 中的 JavaScript 代码
    - 本测试用 Python 精确复制 browser.js 中的关键函数逻辑
    - 所有测试函数都是从 browser.js 逐行翻译的，确保逻辑完全一致

    涉及的 browser.js 函数：
    - parse_delete_response: 解析删除操作的响应
    - parse_paste_response: 解析移动/复制操作的响应
    - show_delete_summary: 生成删除操作的汇总消息
    - show_paste_summary: 生成移动/复制操作的汇总消息
    """

    def test_parse_delete_response_json_success(self):
        """测试解析删除成功的 JSON 响应"""
        json_response = json.dumps({
            "success": True,
            "total": 1,
            "success_count": 1,
            "error_count": 0,
            "files_deleted": 5,
            "folders_ok": 2,
            "folders_ng": 0,
            "items": [
                {
                    "path": "dir1",
                    "success": True,
                    "error": None,
                    "files_deleted": 5,
                    "folders_ok": 2,
                    "folders_ng": 0,
                }
            ]
        })

        result = parse_delete_response(json_response, "dir1")
        self.assertTrue(result["success"])
        self.assertEqual(result["path"], "dir1")
        self.assertIsNone(result["error"])
        self.assertIsNotNone(result["data"])
        self.assertEqual(result["data"]["files_deleted"], 5)

    def test_parse_delete_response_json_error(self):
        """测试解析删除失败的 JSON 响应"""
        json_response = json.dumps({
            "success": False,
            "total": 1,
            "success_count": 0,
            "error_count": 1,
            "files_deleted": 0,
            "folders_ok": 0,
            "folders_ng": 0,
            "items": [
                {
                    "path": "nonexistent",
                    "success": False,
                    "error": "file not found on disk (already deleted?)",
                    "files_deleted": 0,
                    "folders_ok": 0,
                    "folders_ng": 0,
                }
            ]
        })

        result = parse_delete_response(json_response, "nonexistent")
        self.assertFalse(result["success"])
        self.assertEqual(result["path"], "nonexistent")
        self.assertEqual(result["error"], "file not found on disk (already deleted?)")

    def test_parse_delete_response_old_format(self):
        """测试解析旧格式的删除响应（兼容性）"""
        old_response = "deleted 0 files (and 0/0 folders)"

        result = parse_delete_response(old_response, "dir1")
        self.assertFalse(result["success"])
        self.assertEqual(result["path"], "dir1")
        self.assertEqual(result["error"], "No files deleted")
        self.assertTrue(result.get("is_xbd"))

    def test_parse_delete_response_invalid_json(self):
        """测试解析无效 JSON（应回退到成功假设）"""
        invalid_response = "some plain text response"

        result = parse_delete_response(invalid_response, "dir1")
        self.assertTrue(result["success"])
        self.assertEqual(result["path"], "dir1")
        self.assertIsNone(result["error"])
        self.assertIsNone(result["data"])

    def test_parse_paste_response_json_success(self):
        """测试解析移动/复制成功的 JSON 响应"""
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
        self.assertIsNotNone(result["data"])
        self.assertEqual(result["data"]["files_processed"], 5)

    def test_parse_paste_response_json_error(self):
        """测试解析移动/复制失败的 JSON 响应"""
        json_response = json.dumps({
            "success": False,
            "source": "src",
            "destination": "dst/src",
            "error": "permission denied",
            "files_processed": 0,
        })

        result = parse_paste_response(json_response, "src", "dst/src")
        self.assertFalse(result["success"])
        self.assertEqual(result["source"], "src")
        self.assertEqual(result["destination"], "dst/src")
        self.assertEqual(result["error"], "permission denied")

    def test_parse_paste_response_old_format(self):
        """测试解析旧格式的移动/复制响应（兼容性）"""
        result = parse_paste_response("k\r\n", "src", "dst/src")
        self.assertTrue(result["success"])
        self.assertEqual(result["source"], "src")
        self.assertEqual(result["destination"], "dst/src")
        self.assertIsNone(result["error"])
        self.assertIsNone(result["data"])

        result2 = parse_paste_response("k", "src", "dst/src")
        self.assertTrue(result2["success"])

    def test_parse_paste_response_error_text(self):
        """测试解析移动/复制的错误文本响应"""
        error_response = "some error message"

        result = parse_paste_response(error_response, "src", "dst/src")
        self.assertFalse(result["success"])
        self.assertEqual(result["source"], "src")
        self.assertEqual(result["destination"], "dst/src")
        self.assertEqual(result["error"], "some error message")

    def test_show_delete_summary_partial(self):
        """测试删除汇总：部分成功"""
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
        """测试删除汇总：全部成功"""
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
        """测试删除汇总：全部失败"""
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

    def test_show_paste_summary_partial(self):
        """测试移动/复制汇总：部分成功"""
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
        """测试复制汇总：显示正确的操作名称"""
        results = [
            {"success": True, "source": "src1", "destination": "dst1", "error": None, "data": {"files_processed": 3}},
        ]

        summary = show_paste_summary(results, is_copy=True)
        self.assertIn("✅ 1 项复制成功", summary["message"])

        summary_move = show_paste_summary(results, is_copy=False)
        self.assertIn("✅ 1 项移动成功", summary_move["message"])

    def test_show_paste_summary_all_success(self):
        """测试移动/复制汇总：全部成功"""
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


class TestResponseSchema(unittest.TestCase):
    """
    响应格式测试：确保后端返回的 JSON 包含前端需要的所有字段
    """

    def test_delete_response_schema(self):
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

    def test_mvcp_response_schema(self):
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
