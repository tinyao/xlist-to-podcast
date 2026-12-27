import ipaddress
import unittest
from unittest import mock

import httpx

from app.services import links

POSTS = """[tweet 1]
author: A (@a)
author_bio: me https://bio.example/x
text: small https://t.co/small
metrics: like_count=3, retweet_count=0

[tweet 2]
author: B (@b)
quoted: C (@c)
  read this https://t.co/big.
text: yes
link: https://x.com/b/status/1
media: photo: https://pbs.twimg.com/a.jpg
metrics: like_count=900, retweet_count=0
"""


def _fetch(handler, posts=POSTS, resolve=lambda host, port: [(0, 0, 0, "", ("93.184.216.34", 0))]):
    client = httpx.Client
    with mock.patch.object(links.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handler), **kw)), \
            mock.patch.object(links.socket, "getaddrinfo", resolve):
        return links.fetch_articles(posts)


class LinksTest(unittest.TestCase):
    def test_collects_popular_links_first_and_ignores_bio_media_and_x(self):
        self.assertEqual(links._collect_links(POSTS), [("https://t.co/big", "B (@b)"), ("https://t.co/small", "A (@a)")])

    def test_follows_redirect_and_keeps_only_the_article_body(self):
        def handler(request):
            if request.url.host == "t.co":
                return httpx.Response(301, headers={"location": "https://blog.example/post"})
            page = f"<title>T &amp; t</title><nav>MENU</nav><article>{'正文 ' * 500}</article><script>x()</script>"
            return httpx.Response(200, html=page)
        result = _fetch(handler)
        self.assertIn("title: T & t", result)
        self.assertNotIn("MENU", result)
        self.assertNotIn("x()", result)
        self.assertEqual(result.count("[article"), 1)  # 两个短链指向同一篇，只保留一份

    def test_never_requests_private_addresses(self):
        requested = []

        def handler(request):
            requested.append(request.url.host)
            return httpx.Response(302, headers={"location": "http://intranet.example/admin"})

        def resolve(host, port):
            return [(0, 0, 0, "", ("192.168.1.1" if host.startswith("intranet") else "93.184.216.34", 0))]
        self.assertEqual(_fetch(handler, resolve=resolve), "")
        self.assertEqual(set(requested), {"t.co"})

    def test_internal_address_ranges(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1"):
            self.assertTrue(links._is_internal(ipaddress.ip_address(address)), address)
        for address in ("93.184.216.34", "2001::1", "198.18.0.5"):
            self.assertFalse(links._is_internal(ipaddress.ip_address(address)), address)

    def test_failures_and_home_pages_are_skipped(self):
        def handler(request):
            if request.url.path == "/big":
                raise httpx.ConnectError("down")
            return httpx.Response(302, headers={"location": "https://sponsor.example/?utm=1"}) \
                if request.url.host == "t.co" else httpx.Response(200, html="广告 " * 900)
        self.assertEqual(_fetch(handler), "")


if __name__ == "__main__":
    unittest.main()
