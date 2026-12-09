# coding: utf-8
# 动漫巴士（dmbus.cc）· TVBox / FongMi Python 站源
# 写法照你给的文才影视 upload.py：from base.spider import Spider
# 配置里这样挂：
#   {"key":"dmbus-py","name":"动漫巴士[PY]","type":3,"api":"./dmbus.py","ext":""}
# api 是相对路径，以配置文件所在位置为准，所以 dmbus.py 要和
# 配置 json 放在同一个目录（同一个 GitHub 仓库文件夹）。
# 还要在 FongMi 里先装 Python 模块（设置 -> 模块），否则不认 .py。
#
# 播放是关键：旧的 hhjx 规则已失效。
# 新流程（2026-11-24 用 Python 反推验证过）：
#   播放页 -> iframe hhjx.hhplayer.com/?url=<128位hex>
#   -> hhjx 页里的 window.__HHJX_BOOTSTRAP__ 取 url/t/key（每次刷新都变，现取现用）
#   -> POST JSON 到 https://hhjx.hhplayer.com/api/parse
#      {"url":..., "t":..., "key":..., "client_fallback": false}
#   -> 返回 {"code":200, "url":"https://svip.czzyplay.com/...m3u8"}
# 旧的 api.php + var url/t/key 在新版 hhjx 页里根本不存在，别再抄了。
import json
import re
import time

from base.spider import Spider as BaseSpider

HOST = "https://dmbus.cc"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.6478.61 Safari/537.36")
MOBILE_UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36")

CLASSES = [
    {"type_id": "1", "type_name": "国漫"},
    {"type_id": "2", "type_name": "日漫"},
    {"type_id": "3", "type_name": "欧美动漫"},
    {"type_id": "4", "type_name": "电影"},
]

# 列表页实测结构（2026-11-24 用户截图核对过）：
# <li><div class="item">
#   <a href="/v/256.html" class="cover lazy" data-bg="http://.../600"
#      title="万界独尊在线观看"></a>
#   <a class="title" href="/v/256.html" title="万界独尊">万界独尊</a>
#   <span class="desc">第503话</span>
# </div></li>
ITEM_RE = re.compile(
    r'class="item">.*?href="(/v/\d+\.html)".*?data-bg="([^"]*)".*?'
    r'title="([^"]*?)在线观看".*?<span class="desc">([^<]*)</span>',
    re.S,
)
# 详情页播放列表实测结构：
# <ul class="play_list current"><li><a href="/p/256-1-503.html">503</a></li>...
EP_RE = re.compile(r'<a href="(/p/\d+-1-\d+\.html)">([^<]+)</a>')
TITLE_RE = re.compile(r'<h1[^>]*>.*?>([^<]+)</a>', re.S)
TITLE2_RE = re.compile(r'<title>《([^》]+)》')
PIC_RE = re.compile(r'data-bg="([^"]+)"')
DESC_RE = re.compile(r'剧情[：:]\s*([^<]+)')
IFRAME_RE = re.compile(r'<iframe[^>]+src="([^"]*hhjx[^"]*)"')
BOOT_RE = re.compile(r"window\.__HHJX_BOOTSTRAP__=(\{.*?\})")


def _clean(s):
    s = re.sub(r"<[^>]+>", "", str(s or ""))
    return (s.replace("&nbsp;", " ").replace("&amp;", "&")
             .replace("&lt;", "<").replace("&gt;", ">")
             .replace("&quot;", '"').replace("&#39;", "'")).strip()


class Spider(BaseSpider):
    def getName(self):
        return "动漫巴士"

    def getDependence(self):
        return []

    def setExtendInfo(self, extend):
        return None

    def init(self, extend=""):
        self.host = HOST

    # ---- 请求 ----------------------------------------------------------
    def _text(self, url, headers=None, timeout=10):
        """返回页面文本，兼容 session / self.fetch 两种写法（照 upload.py）。"""
        headers = headers or {"User-Agent": UA}
        for _ in range(2):
            try:
                sess = getattr(self, "session", None)
                if sess is not None:
                    r = sess.request("GET", url, headers=headers, timeout=timeout)
                    text = getattr(r, "text", None)
                    if text is None:
                        text = (getattr(r, "content", b"") or b"").decode("utf-8", "ignore")
                else:
                    r = self.fetch(url, headers=headers, timeout=timeout)
                    text = getattr(r, "text", "") or ""
                if text:
                    return text
            except Exception:
                time.sleep(0.6)
        return ""

    def _post_json(self, url, payload, referer, timeout=60):
        headers = {"User-Agent": UA, "Referer": referer,
                   "Content-Type": "application/json"}
        for _ in range(2):
            try:
                sess = getattr(self, "session", None)
                if sess is not None:
                    r = sess.request("POST", url, headers=headers,
                                     json=payload, timeout=timeout)
                    return json.loads(r.text)
                r = self.fetch(url, headers=headers,
                               body=json.dumps(payload), timeout=timeout)
                return json.loads(getattr(r, "text", "") or "{}")
            except Exception:
                time.sleep(0.6)
        return {}

    # ---- 列表 ----------------------------------------------------------
    def _parse_list(self, html):
        out, seen = [], set()
        for href, pic, name, desc in ITEM_RE.findall(html or ""):
            vid = href.split("/v/")[1].split(".html")[0]
            if vid in seen:
                continue
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": _clean(name),
                "vod_pic": pic,
                "vod_remarks": _clean(desc),
            })
        return out

    # ---- 接口 ----------------------------------------------------------
    def homeContent(self, filter):
        return {"class": list(CLASSES), "filters": {}}

    def homeVideoContent(self):
        html = self._text(f"{HOST}/list-1-1.html")
        return {"list": self._parse_list(html)[:30]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(str(pg).strip() or 1))
        except Exception:
            page = 1
        html = self._text(f"{HOST}/list-{tid}-{page}.html")
        items = self._parse_list(html)
        # 有数据就还有下一页，没数据就是最后一页
        return {"list": items, "page": page,
                "pagecount": page + 1 if items else page,
                "limit": 20, "total": 0}

    def searchContent(self, key, quick, pg="1"):
        # 注意：dmbus 搜索 10 秒内只能查一次，查太快会返回频率限制。
        # TVBox 快速搜索会连查，搜不到时等 15 秒再手动搜一次。
        try:
            page = max(1, int(str(pg).strip() or 1))
        except Exception:
            page = 1
        from urllib.parse import quote
        html = self._text(
            f"{HOST}/s----------.html?wd={quote(str(key))}",
            headers={"User-Agent": MOBILE_UA},
        )
        items = self._parse_list(html)
        return {"list": items, "page": page,
                "pagecount": page + 1 if items else page,
                "limit": 20, "total": 0}

    def detailContent(self, ids):
        try:
            vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids).strip()
            if not vid:
                return {"list": []}
            html = self._text(f"{HOST}/v/{vid}.html")
            if not html:
                return {"list": []}
            m = TITLE_RE.search(html) or TITLE2_RE.search(html)
            name = _clean(m.group(1)) if m else ""
            m = PIC_RE.search(html)
            pic = m.group(1) if m else ""
            m = re.search(r'property="og:description" content="([^"]*)"', html)
            desc = _clean(m.group(1)) if m else ""
            if not desc:
                m = DESC_RE.search(html)
                desc = _clean(m.group(1)) if m else ""
            # og meta 里有演员 / 导演 / 年份 / 地区，顺手取了
            def _meta(prop):
                mm = re.search(r'(?:property|name)="%s" content="([^"]*)"' % prop, html)
                return _clean(mm.group(1)) if mm else ""
            actor = _meta("og:video:actor")
            director = _meta("og:video:director")
            year = _meta("og:video:release_date")
            area = _meta("og:video:area")
            items = []
            for href, ep in EP_RE.findall(html):
                ep = _clean(ep).replace("$", "").replace("#", "")
                if ep:
                    items.append(f"{ep}${HOST}{href}")
            # 播放列表是倒序的（503 在最前），保持原样，TVBox 里再倒序看也行
            v = {
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": items[0].split("$")[0] + "话" if items else "",
                "vod_content": desc,
                "vod_actor": actor,
                "vod_director": director,
                "vod_year": year,
                "vod_area": area,
                "vod_play_from": "线路1" if items else "",
                "vod_play_url": "#".join(items),
            }
            return {"list": [v]}
        except Exception:
            return {"list": []}

    def playerContent(self, flag, pid, vipFlags):
        try:
            raw = str(pid or "")
            if re.search(r"\.(m3u8|mp4|flv|mkv|ts)(\?|$)", raw, re.I):
                return {"parse": 0, "url": raw,
                        "header": {"User-Agent": UA}}
            play_url = raw if raw.startswith("http") else HOST + raw
            # 1. 播放页 -> iframe
            html = self._text(play_url, headers={"User-Agent": MOBILE_UA})
            m = IFRAME_RE.search(html or "")
            if not m:
                return {"parse": 1, "url": play_url,
                        "header": {"User-Agent": UA}}
            iframe_url = m.group(1)
            if iframe_url.startswith("//"):
                iframe_url = "https:" + iframe_url
            # 2. hhjx 页 -> bootstrap（t/key 每次都变，现取现用）
            page = self._text(iframe_url,
                              headers={"User-Agent": UA, "Referer": play_url})
            m = BOOT_RE.search(page or "")
            if not m:
                # 取不到 bootstrap，让 TVBox 用 WebView 嗅探兜底
                return {"parse": 1, "url": iframe_url,
                        "header": {"User-Agent": UA, "Referer": play_url}}
            boot = json.loads(m.group(1))
            # 3. POST /api/parse，返回的 url 就是 m3u8
            data = self._post_json(
                "https://hhjx.hhplayer.com/api/parse",
                {"url": boot["url"], "t": boot["t"], "key": boot["key"],
                 "client_fallback": False},
                referer=iframe_url,
            )
            if data.get("code") == 200 and data.get("url"):
                return {"parse": 0, "url": str(data["url"]),
                        "header": {"User-Agent": UA, "Referer": iframe_url}}
            return {"parse": 1, "url": iframe_url,
                    "header": {"User-Agent": UA, "Referer": play_url}}
        except Exception:
            return {"parse": 1, "url": str(pid),
                    "header": {"User-Agent": UA}}
