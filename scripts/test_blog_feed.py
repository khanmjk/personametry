"""Exercise the optional blog build step without touching the network."""

from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import blog_feed as blog
else:
    import blog_feed as blog


def article(index=1):
    return {
        "id": {"$t": f"post-{index}"},
        "title": {"$t": "Time &amp; <b>Life</b>"},
        "category": [{"term": "personametry"}],
        "published": {"$t": "2026-01-04T14:00:00.000+02:00"},
        "author": [{"name": {"$t": "unneeded"}}],
        "content": {"$t": "<script>bad()</script><style>hidden</style><p>One &amp; two</p>"},
        "link": [{"rel": "edit", "href": "https://example.org/"},
                 {"rel": "alternate", "href": f"{blog.BLOG}/2026/01/post-{index}.html"}],
        "media$thumbnail": {"url": "https://blogger.googleusercontent.com/img/example.jpg"},
    }


def response(entries, total=None):
    feed = {"entry": entries}
    if total is not None:
        feed["openSearch$totalResults"] = {"$t": str(total)}
    return BytesIO(json.dumps({"feed": feed}).encode())


class TestBlogFeed(unittest.TestCase):
    def setUp(self):
        request = patch.object(blog, "urlopen")
        self.open = request.start()
        self.addCleanup(request.stop)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.destination = Path(directory.name) / "data" / "blog.json"

    def build(self):
        self.log = StringIO()
        with redirect_stdout(self.log):
            blog.write_feed(self.destination)
        return json.loads(self.destination.read_text())["feed"]["entry"]

    def test_static_cards_only(self):
        self.open.return_value = response([article()])
        [post] = self.build()
        self.assertEqual(set(post), {"id", "title", "published", "link", "summary", "media$thumbnail"})
        self.assertEqual(post["title"]["$t"], "Time & Life")
        self.assertEqual(post["summary"]["$t"], "One & two")
        self.assertEqual(post["link"], [article()["link"][1]])
        self.assertEqual(post["media$thumbnail"], article()["media$thumbnail"])
        call = self.open.call_args
        self.assertIn("/personametry?alt=json&", call.args[0].full_url)
        self.assertEqual(call.kwargs["timeout"], blog.TIMEOUT)
        self.assertFalse(self.log.getvalue())

    def test_case_fallback_and_untrusted_fields(self):
        cards = [article(i) for i in range(5)]
        cards[0]["category"] = [{"term": "unrelated"}]
        cards[1]["link"][1]["href"] = blog.BLOG + ".example.org/2026/01/a.html"
        cards[2]["link"][1]["href"] = "javascript:bad()"
        cards[3]["published"]["$t"] = "bad date"
        cards[4]["category"] = [{"term": "Personametry"}]
        cards[4]["media$thumbnail"]["url"] = "https://blogger.googleusercontent.com@example.org/x"
        cards[4]["summary"] = {"$t": "a" * 300}
        self.open.side_effect = [response([]), response(cards)]
        [post] = self.build()
        self.assertIn("/Personametry?", self.open.call_args.args[0].full_url)
        self.assertEqual(post["id"]["$t"], "post-4")
        self.assertNotIn("media$thumbnail", post)
        self.assertEqual(len(post["summary"]["$t"]), 180)

    def test_paging_deduplicates_and_stops_at_budget(self):
        self.open.side_effect = [response([article(n), article(n + 1)], 9999)
                                 for n in range(blog.MAX_PAGES)]
        self.assertEqual(len(self.build()), blog.MAX_PAGES + 1)
        self.assertIn("start-index=3", self.open.call_args_list[1].args[0].full_url)
        self.assertEqual(self.open.call_count, blog.MAX_PAGES)

    def test_empty_snapshot_with_warning_on_timeout_jsonp_or_oversize(self):
        for body in (b"callback({})", b" " * (blog.MAX_BYTES + 1)):
            with self.subTest(length=len(body)):
                self.open.side_effect = [TimeoutError("untrusted message"), BytesIO(body)]
                self.assertEqual(self.build(), [])
                self.assertIn("::warning", self.log.getvalue())
                self.assertNotIn("untrusted message", self.log.getvalue())
