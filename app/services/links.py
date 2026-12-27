"""
读取推文里外链的原文，补充给 LLM 当素材。

推文常常只有一句话加一个链接，真正的做法、数据和理由都在原文里。
原文只在内存里传给 LLM：docs/ 是公开的，写进去等于转载整篇文章。
"""
import html
import ipaddress
import logging
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple, Optional
from urllib.parse import urljoin, urlparse

import httpx

from app.services.twitter import FetchResult

logger = logging.getLogger(__name__)

_TIMEOUT = 15
_MAX_BYTES = 3_000_000
_MAX_REDIRECTS = 6
_MIN_CHARS = 800          # 更短的多半是登录页、纯前端页面
_MAX_CHARS = 12_000       # 单篇上限
_MAX_TOTAL_CHARS = 80_000
_USER_AGENT = "Mozilla/5.0 (compatible; link-reader/1.0)"

# X 站内、图片视频、播客平台和招聘页，读不到正文或没有用
_SKIP_HOSTS = (
    "x.com", "twitter.com", "twimg.com", "youtube.com", "youtu.be", "spotify.com",
    "podcasts.apple.com", "ashbyhq.com", "greenhouse.io", "luma.com", "partiful.com",
)
# 一些代理软件用这个网段做虚拟 DNS，实际会转发到公网
_PROXY_FAKE_IP = ipaddress.ip_network("198.18.0.0/15")
_GOOGLE_DOC = re.compile(r"https://docs\.google\.com/document/d/([\w-]+)/(?!export)")
_IPV6_LAN = ipaddress.ip_network("fc00::/7")


HEADING = "===== 以下是 posts 里的链接所指向的原文 ====="


class Article(NamedTuple):
    url: str
    title: str
    text: str
    shared_by: str


def with_articles(tweets: FetchResult) -> FetchResult:
    """把外链原文接在推文后面，一起作为 LLM 的素材。"""
    articles = fetch_articles(tweets.text)
    return FetchResult(tweets.count, f"{tweets.text}\n\n{HEADING}\n\n{articles}") if articles else tweets


def fetch_articles(posts_text: str) -> str:
    """返回可以接在推文后面的“链接原文”文本；没有可读的原文时返回空字符串。单个链接失败不影响其他。"""
    links = _collect_links(posts_text)
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda link: _read(*link), links))

    seen: set[str] = set()
    blocks: list[str] = []
    total = 0
    for article in results:
        if not article or article.url in seen or total >= _MAX_TOTAL_CHARS:
            continue
        seen.add(article.url)
        body = article.text[:min(_MAX_CHARS, _MAX_TOTAL_CHARS - total)]
        total += len(body)
        cut = "（原文较长，只截取了前面部分）" if len(body) < len(article.text) else ""
        blocks.append(
            f"[article {len(blocks) + 1}]\nurl: {article.url}\ntitle: {article.title}\n"
            f"shared_by: {article.shared_by}\ncontent: {body}{cut}"
        )
    logger.info("读取外链：%d 个链接，%d 篇可读原文，共 %d 字", len(links), len(blocks), total)
    return "\n\n".join(blocks)


def _collect_links(posts_text: str) -> list[tuple[str, str]]:
    """按点赞数从高到低列出 (链接, 分享者)。引用推文里的 t.co 短链也算，简介和图片不算。"""
    found: list[tuple[int, str, str]] = []
    for tweet in re.split(r"(?m)^\[tweet \d+\]\n", posts_text)[1:]:
        author = re.search(r"^author: (.*)$", tweet, re.M)
        likes = re.search(r"like_count=(\d+)", tweet)
        body = re.sub(r"(?m)^(author_bio|media|metrics):.*$", "", tweet)
        for url in re.findall(r"https?://[^\s)\]>\"]+", body):
            found.append((int(likes[1]) if likes else 0, url.rstrip(".,;，。"), author[1] if author else ""))
    links: dict[str, str] = {}
    for _, url, author in sorted(found, key=lambda x: -x[0]):
        if not _skipped(url):
            links.setdefault(url, author)
    return list(links.items())


def _skipped(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _SKIP_HOSTS)


def _is_public(url: str) -> bool:
    """链接来自外部推文，不允许借跳转访问本机或内网。"""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, None)}
    except OSError:
        return False
    return bool(addresses) and not any(_is_internal(ipaddress.ip_address(a.split("%")[0])) for a in addresses)


def _is_internal(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """只认真正的本机和内网网段。DNS 污染会给公网域名返回 2001::1 这类保留地址，不能一概当成内网。"""
    if ip.version == 6:
        if ip.ipv4_mapped:
            return _is_internal(ip.ipv4_mapped)
        return ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip in _IPV6_LAN
    return not ip.is_global and ip not in _PROXY_FAKE_IP


def _read(url: str, shared_by: str) -> Optional[Article]:
    source = ""
    try:
        with httpx.Client(timeout=_TIMEOUT, headers={"User-Agent": _USER_AGENT}) as client:
            for _ in range(_MAX_REDIRECTS):
                if document := _GOOGLE_DOC.match(url):
                    # 网页版没有正文，换成纯文本导出；导出地址是临时的，记录原地址
                    source, url = url, f"https://docs.google.com/document/d/{document[1]}/export?format=txt"
                # 首页多半是赞助商或产品官网，不是文章
                if _skipped(url) or not _is_public(url):
                    return None
                with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    kind = response.headers.get("content-type", "")
                    if response.status_code != 200 or not kind.startswith(("text/html", "text/plain", "text/markdown")):
                        return None
                    if urlparse(url).path in ("", "/"):
                        return None
                    raw = b""
                    for chunk in response.iter_bytes():
                        raw += chunk
                        if len(raw) > _MAX_BYTES:
                            return None
                    page = raw.decode(response.encoding or "utf-8", "replace")
                title, text = _extract(page) if kind.startswith("text/html") else ("", " ".join(page.split()))
                return Article(source or url, title, text, shared_by) if len(text) >= _MIN_CHARS else None
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, LookupError) as e:
        logger.info("外链读取失败，跳过 %s: %s", url, e)
    return None


def _extract(page: str) -> tuple[str, str]:
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    page = re.sub(r"(?is)<(script|style|nav|footer|header|svg|noscript|form)\b.*?</\1>", " ", page)
    main = re.search(r"(?is)<(article|main)\b.*</\1>", page)
    text = re.sub(r"(?s)<[^>]+>", " ", main[0] if main else page)
    clean = lambda s: " ".join(html.unescape(s).split())
    return clean(title[1]) if title else "", clean(text)
