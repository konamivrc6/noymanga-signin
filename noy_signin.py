#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""NoyAcg (noymanga.com) 每日签到脚本。

只用 Python 标准库，不依赖第三方包。流程与网页端一致：
1. 先复用本地 cookies.txt 里的会话试试 /api/v3/userinfo，有效就不重新登录
   （避免每次签到都重新登录，把浏览器里正在用的会话顶掉）。
2. 会话失效时用 config.ini 里的账号密码调 /api/login 登录。
3. 查 /api/v4/signin/record 看今天签没签；没签就调 /api/v4/signin/sign。
4. 签到后再查一次 record 和 userinfo，确认签到结果与当前积分。

用法：
    python noy_signin.py            # 检查并签到
    python noy_signin.py --status   # 只查看今日签到状态，不执行签到
"""

import argparse
import configparser
import datetime
import http.cookiejar
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://noymanga.com"
API_BASE = BASE_URL + "/api"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
TIMEOUT = 30

# 所有状态文件都放在脚本同目录，整个文件夹可以直接拷走
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.ini")
COOKIE_PATH = os.path.join(HERE, "cookies.txt")
LOG_PATH = os.path.join(HERE, "signin.log")

PLACEHOLDER_USER = "你的用户名或邮箱"
PLACEHOLDER_PASS = "你的密码"


class SigninError(Exception):
    """脚本能向用户解释清楚的业务错误。"""


def is_ok(resp):
    """站点成功状态有字符串 ok 和整数 200 两种写法（与前端 No() 的判断一致）。"""
    return resp.get("status") in ("ok", 200, "200")


def now_text():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(line):
    """往 signin.log 追加一行记录，同时打印到终端。日志写失败不影响主流程。"""
    text = "[%s] %s" % (now_text(), line)
    print(text)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fp:
            fp.write(text + "\n")
    except OSError:
        pass


def load_credentials():
    """从 config.ini 读账号密码。用 RawConfigParser 是为了让密码里的 % 不被当成插值。"""
    if not os.path.exists(CONFIG_PATH):
        raise SigninError("找不到 config.ini，请把 config.ini.example 复制为 config.ini 并填写账号密码。")

    parser = configparser.RawConfigParser()
    try:
        # utf-8-sig 是为了兼容记事本保存时可能带上的 BOM
        parser.read(CONFIG_PATH, encoding="utf-8-sig")
    except configparser.Error as exc:
        raise SigninError("config.ini 格式有误：%s" % exc)

    if not parser.has_section("account"):
        raise SigninError("config.ini 缺少 [account] 段。")

    user = parser.get("account", "user", fallback="").strip()
    password = parser.get("account", "pass", fallback="")
    # 密码不做 strip：前后空格也可能是密码的一部分，只判断是不是原样的占位文字
    if not user or user == PLACEHOLDER_USER:
        raise SigninError("请先在 config.ini 里填写 [account] 的 user。")
    if not password.strip() or password == PLACEHOLDER_PASS:
        raise SigninError("请先在 config.ini 里填写 [account] 的 pass。")
    return user, password


class NoyClient:
    """带 Cookie 的极简 HTTP 客户端。站点登录态完全靠 Cookie 维持。"""

    def __init__(self):
        self.jar = http.cookiejar.MozillaCookieJar(COOKIE_PATH)
        if os.path.exists(COOKIE_PATH):
            try:
                self.jar.load(ignore_discard=True, ignore_expires=True)
            except (OSError, http.cookiejar.LoadError):
                # Cookie 文件坏了就当没有，走正常登录流程重新写一份
                self.jar.clear()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.opener.addheaders = [
            ("User-Agent", USER_AGENT),
            ("Accept", "application/json, text/plain, */*"),
            ("Origin", BASE_URL),
            ("Referer", BASE_URL + "/"),
        ]

    def post(self, path, data=None):
        """POST 一个表单接口，返回解析后的 JSON。站点接口全是 POST + x-www-form-urlencoded。"""
        body = urllib.parse.urlencode(data or {}).encode("utf-8")
        request = urllib.request.Request(
            API_BASE + path,
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with self.opener.open(request, timeout=TIMEOUT) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            raise SigninError("请求 %s 失败：HTTP %s" % (path, exc.code))
        except urllib.error.URLError as exc:
            raise SigninError("请求 %s 失败：%s（检查网络或 Clash TUN）" % (path, exc.reason))
        except TimeoutError:
            raise SigninError("请求 %s 超时。" % path)
        try:
            return json.loads(raw)
        except ValueError:
            raise SigninError("接口 %s 返回的不是 JSON：%s" % (path, raw[:120]))

    def save_cookies(self):
        try:
            # ignore_discard 让会话级 Cookie 也落盘，下次就不用重新登录
            self.jar.save(ignore_discard=True, ignore_expires=True)
        except OSError:
            pass


def get_userinfo(client):
    """拿当前登录用户信息；未登录（status == 'login'）时返回 None。"""
    resp = client.post("/v3/userinfo")
    if is_ok(resp):
        info = resp.get("userinfo")
        return info if isinstance(info, dict) else {}
    return None


def login(client, user, password):
    resp = client.post("/login", {"user": user, "pass": password})
    status = resp.get("status")
    if is_ok(resp):
        client.save_cookies()
        return
    if status == "error":
        raise SigninError("登录失败：账户或密码错误。")
    if status == "danger":
        raise SigninError("登录失败：内容包含不允许的字符。")
    if status == "wait":
        raise SigninError("登录失败：请求过于频繁，请稍候再试。")
    raise SigninError("登录失败，返回：%s" % json.dumps(resp, ensure_ascii=False))


def ensure_session(client, user, password):
    """返回 (userinfo, 是否刚刚重新登录过)。优先复用本地 Cookie 里的会话。"""
    info = get_userinfo(client)
    if info is not None:
        return info, False
    login(client, user, password)
    info = get_userinfo(client)
    if info is None:
        # 登录接口说 ok 但会话没带上，通常是 Cookie 没存住，把现象直接报出来
        raise SigninError("登录接口返回成功，但随后 /v3/userinfo 仍显示未登录。")
    return info, True


def describe_user(info):
    name = info.get("Username") or info.get("Email") or "未知用户"
    integral = info.get("Integral")
    if integral is None:
        return str(name)
    return "%s（当前积分 %s）" % (name, integral)


def main():
    # 终端被重定向到非 UTF-8 环境时，避免中文报错直接崩掉
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="NoyAcg 每日签到脚本")
    parser.add_argument(
        "--status",
        action="store_true",
        help="只查询今日签到状态，不执行签到",
    )
    args = parser.parse_args()

    try:
        user, password = load_credentials()
        client = NoyClient()
        info, relogged = ensure_session(client, user, password)
        if relogged:
            log("已重新登录：%s" % describe_user(info))

        record = client.post("/v4/signin/record")
        if not is_ok(record):
            raise SigninError("查询签到记录失败，返回：%s" % json.dumps(record, ensure_ascii=False))

        continuous = record.get("continuous")
        try:
            continuous = int(float(continuous))
        except (TypeError, ValueError):
            continuous = 0
        if continuous < 0:
            continuous = 0
        signed_today = bool(record.get("today"))

        if args.status:
            state = "今日已签到" if signed_today else "今日尚未签到"
            log("%s：%s，连续签到 %d 天。" % (describe_user(info), state, continuous))
            return 0

        if signed_today:
            log("%s：今日已签到，连续签到 %d 天，无需重复操作。" % (describe_user(info), continuous))
            return 0

        resp = client.post("/v4/signin/sign")
        if not is_ok(resp):
            raise SigninError("签到失败，返回：%s" % json.dumps(resp, ensure_ascii=False))

        new_continuous = resp.get("continuous", continuous + 1)
        try:
            new_continuous = max(int(float(new_continuous)), 0)
        except (TypeError, ValueError):
            new_continuous = continuous + 1

        # 积分规则取自网页前端：每连续签到 7 天那一次给 2 分，其余每次 1 分
        points = 2 if new_continuous > 0 and new_continuous % 7 == 0 else 1

        # 再查一次确认今天确实变成已签到，并拿最新积分
        verify = client.post("/v4/signin/record")
        verified = is_ok(verify) and bool(verify.get("today"))
        latest = get_userinfo(client) or info
        name = latest.get("Username") or latest.get("Email") or "未知用户"
        integral = latest.get("Integral")
        tail = "" if integral is None else "，当前积分 %s" % integral
        note = "" if verified else "（注意：复查时 record 未显示今日已签到）"
        log("签到成功：%s，连续签到 %d 天，本次获得 %d 积分%s%s" % (name, new_continuous, points, tail, note))
        return 0
    except SigninError as exc:
        log("失败：%s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
