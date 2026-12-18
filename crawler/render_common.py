# -*- coding: utf-8 -*-
"""
渲染版采集公共模块：复用本机 Edge（无需下载 Chromium）。
依赖：pip install playwright
"""
import time

from playwright.sync_api import sync_playwright

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class Renderer:
    """上下文管理器：with Renderer() as r: r.page.goto(...)"""

    def __init__(self, headless=True, locale="zh-CN"):
        self.headless = headless
        self.locale = locale

    def __enter__(self):
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(channel="msedge", headless=self.headless)
        self.context = self.browser.new_context(user_agent=UA, locale=self.locale)
        self.page = self.context.new_page()
        return self

    def __exit__(self, *exc):
        try:
            self.context.close()
            self.browser.close()
        finally:
            self._pw.stop()

    def wait_first_id_change(self, selector, old_id, timeout=12000):
        """等待列表刷新：首条记录的 data-id 变化。"""
        end = time.time() + timeout / 1000
        while time.time() < end:
            try:
                cur = self.page.get_attribute(selector, "data-id")
                if cur and cur != old_id:
                    return cur
            except Exception:  # noqa: BLE001
                pass
            self.page.wait_for_timeout(300)
        return None
