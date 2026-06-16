#!/usr/bin/env python3
"""
ブラウザ内容監視 → Discord 転送ツール（バックグラウンド常駐対応）

常駐起動:
  pythonw browser_to_discord.py        ← コンソールなしで裏で動く
  （同梱の start.vbs をダブルクリックでもOK）

停止:
  ・停止ホットキー [Ctrl+Alt+Q] を押す（推奨）
  ・同梱の stop.bat をダブルクリック（PIDを読んで終了させる）
  ・PowerShell:  taskkill /PID (Get-Content browser_to_discord.pid) /F

コンソールが無い時は print 出力を browser_to_discord.log に保存する。

必要なもの:
  pip install playwright requests keyboard
  ※ pywin32 は active モード / ホットキー送信先特定にのみ使用
"""

import io
import os
import re
import sys
import time
import atexit
import difflib
import threading
import requests
from playwright.sync_api import sync_playwright

# ---- コンソールが無い(pythonw)場合はログファイルへ出力。print落ち防止も兼ねる ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE = os.path.join(BASE_DIR, "browser_to_discord.log")
PID_FILE = os.path.join(BASE_DIR, "browser_to_discord.pid")
if sys.stdout is None or sys.stderr is None:
    _logf = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    sys.stdout = _logf
    sys.stderr = _logf

# ============== 設定 ==============
DISCORD_WEBHOOK_URL = ""  # ←書き換え
CDP_ENDPOINT        = "http://localhost:9222"

MONITOR_MODE        = "all"    # "all"=全ページ個別検知 / "active"=最前面のみ
URL_INCLUDES        = []
URL_EXCLUDES        = []

AUTO_INTERVAL       = 1.0
SEND_MODE           = "diff"
SEND_NEW_PAGES      = True     # 起動後に出現したページの初回中身を送る（子窓対応）
SEND_INITIAL        = False    # 起動時から開いていたページの中身も送るか
TARGET_URL_HINT     = ""

SEND_IMAGE          = True
FULL_PAGE_SHOT      = False

MANUAL_ONLY         = False
HOTKEY              = "ctrl+alt+s"   # 今すぐ送信（最前面タブ）
STOP_HOTKEY         = "ctrl+alt+q"   # 停止
MANUAL_SENDS_FULL   = True

DEBUG               = True
DEBUG_EVERY_SEC     = 3.0
# ==================================

DISCORD_LIMIT = 1900
CHROMIUM_WIN_CLASS = "Chrome_WidgetWin_1"

try:
    import win32gui
    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

try:
    import keyboard
    HAS_KEYBOARD = True
except ImportError:
    HAS_KEYBOARD = False

BROWSER_SUFFIXES = [
    " - Google Chrome", " - Microsoft\u200b Edge", " - Microsoft Edge",
    " — Mozilla Firefox", " - Brave",
]

trigger = threading.Event()      # 手動送信
stop_event = threading.Event()   # 停止
prev_texts = {}
known_pages = set()
last_active = None
_last_debug = 0.0


# ============ Discord ============
def send_text(text: str) -> None:
    text = text.strip()
    if not text:
        return
    for i in range(0, len(text), DISCORD_LIMIT):
        chunk = text[i:i + DISCORD_LIMIT]
        try:
            r = requests.post(DISCORD_WEBHOOK_URL, json={"content": chunk}, timeout=10)
            if r.status_code == 429:
                time.sleep(float(r.json().get("retry_after", 1)))
                requests.post(DISCORD_WEBHOOK_URL, json={"content": chunk}, timeout=10)
        except Exception as e:
            print(f"[Discord送信エラー] {e}")


def send_image(png_bytes: bytes, caption: str = "") -> None:
    if not png_bytes:
        return
    try:
        files = {"file": ("screenshot.png", io.BytesIO(png_bytes), "image/png")}
        data = {"content": caption[:DISCORD_LIMIT]} if caption else {}
        r = requests.post(DISCORD_WEBHOOK_URL, data=data, files=files, timeout=30)
        if r.status_code == 429:
            time.sleep(float(r.json().get("retry_after", 1)))
            files = {"file": ("screenshot.png", io.BytesIO(png_bytes), "image/png")}
            requests.post(DISCORD_WEBHOOK_URL, data=data, files=files, timeout=30)
    except Exception as e:
        print(f"[Discord画像送信エラー] {e}")


# ============ ブラウザ操作 ============
def all_pages(browser):
    pages = []
    for ctx in browser.contexts:
        try:
            pages.extend(ctx.pages)
        except Exception:
            pass
    return pages


def is_open(page) -> bool:
    try:
        return not page.is_closed()
    except Exception:
        return False


def monitored_pages(browser):
    out = []
    for p in all_pages(browser):
        if not is_open(p):
            continue
        try:
            url = p.url or ""
        except Exception:
            url = ""
        if URL_INCLUDES and not any(s in url for s in URL_INCLUDES):
            continue
        if URL_EXCLUDES and any(s in url for s in URL_EXCLUDES):
            continue
        out.append(p)
    return out


def foreground_info():
    if not HAS_WIN32:
        return (False, "", "")
    try:
        hwnd = win32gui.GetForegroundWindow()
        cls = win32gui.GetClassName(hwnd)
        return (cls == CHROMIUM_WIN_CLASS, win32gui.GetWindowText(hwnd), cls)
    except Exception:
        return (False, "", "")


def normalize_title(s: str) -> str:
    return re.sub(r"^\(\d+\)\s*", "", s.strip()).strip()


def strip_suffix(win_title: str) -> str:
    for suf in BROWSER_SUFFIXES:
        if win_title.endswith(suf):
            return win_title[: -len(suf)].strip()
    return win_title.strip()


def find_active_page(browser):
    global last_active
    is_chromium, win_title, _ = foreground_info()
    if is_chromium and win_title:
        target = normalize_title(strip_suffix(win_title)).lower()
        rawl = win_title.lower()
        for p in all_pages(browser):
            if not is_open(p):
                continue
            try:
                t = normalize_title(p.title()).lower()
            except Exception:
                continue
            if t and (t == target or t == rawl or t in rawl or target in t):
                last_active = p
                return p
    if last_active is not None and is_open(last_active):
        return last_active
    return None


def get_text(page) -> str:
    try:
        return page.inner_text("body")
    except Exception:
        pass
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''")
    except Exception:
        return ""


def get_shot(page) -> bytes:
    if not SEND_IMAGE:
        return b""
    try:
        return page.screenshot(full_page=FULL_PAGE_SHOT)
    except Exception as e:
        print(f"[スクショ失敗] {e}")
        return b""


def emit(page, payload: str):
    if SEND_IMAGE:
        shot = get_shot(page)
        if len(payload) <= DISCORD_LIMIT:
            send_image(shot, payload)
        else:
            send_text(payload)
            send_image(shot, "")
    else:
        send_text(payload)


def make_payload(prev: str, current: str, full: bool) -> str:
    if full:
        return current
    return "\n".join(
        l[2:] for l in difflib.ndiff(prev.splitlines(), current.splitlines())
        if l.startswith("+ ")
    )


def short_title(page) -> str:
    try:
        return page.title()[:40]
    except Exception:
        return "(タイトル不明)"


def short_url(page) -> str:
    try:
        return (page.url or "")[:60]
    except Exception:
        return ""


# ============ ダイアログ握り & 新規ページ通知 ============
def _dialog_handler(dialog):
    try:
        dialog.dismiss()
    except Exception:
        pass


def _on_new_page(page):
    try:
        page.on("dialog", _dialog_handler)
    except Exception:
        pass
    if DEBUG:
        try:
            print(f"[pageイベント] 新規ページ認識: {short_url(page)}")
        except Exception:
            pass


def setup_guards(browser):
    for ctx in browser.contexts:
        try:
            ctx.on("page", _on_new_page)
        except Exception:
            pass
        for p in ctx.pages:
            try:
                p.on("dialog", _dialog_handler)
            except Exception:
                pass


# ============ 変化処理 ============
def send_new_page(page):
    txt = get_text(page)
    prev_texts[page] = txt
    known_pages.add(page)
    print(f"[新規ページ→送信] {short_title(page)} | {len(txt)} 文字 | {short_url(page)}")
    if txt.strip():
        emit(page, txt)


def send_change(page):
    txt = get_text(page)
    if page not in prev_texts:
        prev_texts[page] = txt
        known_pages.add(page)
        return
    if txt == prev_texts[page]:
        return
    payload = make_payload(prev_texts[page], txt, SEND_MODE == "full")
    prev_texts[page] = txt
    if payload.strip():
        print(f"[自動送信] {short_title(page)} | {len(payload)} 文字")
        emit(page, payload)


def handle_hotkey(browser):
    if not (HAS_KEYBOARD and trigger.is_set()):
        return
    trigger.clear()
    page = find_active_page(browser)
    if page is None or not is_open(page):
        print("[手動] 送信対象のタブが特定できません（ブラウザが最前面か確認）")
        return
    current = get_text(page)
    payload = make_payload(prev_texts.get(page, ""), current, MANUAL_SENDS_FULL)
    if payload.strip():
        print(f"[手動送信] {short_title(page)} | {len(payload)} 文字")
        emit(page, payload)
    prev_texts[page] = current
    known_pages.add(page)


# ============ PID管理 ============
def write_pid():
    try:
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def cleanup_pid():
    try:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception:
        pass


# ============ メイン ============
def main():
    global _last_debug
    if MANUAL_ONLY and not HAS_KEYBOARD:
        print("⚠ keyboard が無いためホットキー不可。pip install keyboard が必要です。")
        sys.exit(1)
    active_mode = (MONITOR_MODE == "active")

    write_pid()
    atexit.register(cleanup_pid)

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.connect_over_cdp(CDP_ENDPOINT)
        except Exception as e:
            print("Chrome に接続できません。--remote-debugging-port 付きで起動していますか？")
            print(e)
            sys.exit(1)

        setup_guards(browser)

        for p in monitored_pages(browser):
            prev_texts[p] = get_text(p)
            known_pages.add(p)
            if SEND_INITIAL:
                emit(p, prev_texts[p])
        print(f"起動時の監視対象: {len(known_pages)} ページ (PID={os.getpid()})")

        if HAS_KEYBOARD:
            keyboard.add_hotkey(HOTKEY, lambda: trigger.set())
            keyboard.add_hotkey(STOP_HOTKEY, lambda: stop_event.set())
            print(f"ホットキー: 送信[{HOTKEY}] / 停止[{STOP_HOTKEY}]")
        else:
            print("※ keyboard 無効。停止は stop.bat か taskkill で行ってください。")

        mode = "手動のみ" if MANUAL_ONLY else (
            "active(最前面追従)" if active_mode else "all(全ページ個別検知)")
        print(f"監視開始（{mode} / 新規送信={SEND_NEW_PAGES} / image={SEND_IMAGE}）。")

        while not stop_event.is_set():
            handle_hotkey(browser)
            if MANUAL_ONLY:
                time.sleep(0.05)
                continue

            # 停止に素早く反応するため細かく待つ
            waited = 0.0
            while waited < AUTO_INTERVAL and not stop_event.is_set():
                time.sleep(0.05)
                waited += 0.05
                if HAS_KEYBOARD and trigger.is_set():
                    handle_hotkey(browser)
            if stop_event.is_set():
                break

            if active_mode:
                page = find_active_page(browser)
                if page is None:
                    continue
                if page not in known_pages and SEND_NEW_PAGES:
                    send_new_page(page)
                else:
                    send_change(page)
                continue

            pages = monitored_pages(browser)
            open_set = set(p for p in all_pages(browser) if is_open(p))
            for p in list(prev_texts.keys()):
                if p not in open_set:
                    del prev_texts[p]
            known_pages.intersection_update(open_set)

            for p in pages:
                if p not in known_pages:
                    if SEND_NEW_PAGES:
                        send_new_page(p)
                    else:
                        prev_texts[p] = get_text(p)
                        known_pages.add(p)
                else:
                    send_change(p)

            if DEBUG and time.time() - _last_debug >= DEBUG_EVERY_SEC:
                titles = ", ".join(short_title(p) for p in pages[:5])
                extra = f" 他{len(pages)-5}件" if len(pages) > 5 else ""
                print(f"[監視中] {len(pages)}ページ: {titles}{extra}")
                _last_debug = time.time()

        print("停止しました。")
        cleanup_pid()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n停止しました。")
        cleanup_pid()
