"""Offline sync tests with synthetic entries and temporary snapshots only."""

import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import harvest_api_sync as sync


def entry(entry_id=1, spent_date="2026-12-31", hours=1.5):
    return {"id": entry_id, "spent_date": spent_date, "hours": hours,
            "task": {"name": "[Individual] Rest n Sleep"}, "notes": None}


def page(*rows, next_url=None, total=None, status=200):
    data = {"time_entries": list(rows), "links": {"next": next_url},
            "total_entries": total, "next_page": None}
    return Mock(status_code=status, headers={}, json=Mock(return_value=data))


class TestHarvestApi(unittest.TestCase):
    def setUp(self):
        def patched(obj, name, **kwargs):
            replacement = patch.object(obj, name, **kwargs)
            self.addCleanup(replacement.stop)
            return replacement.start()

        self.get = patched(sync.requests, "get")
        self.sleep = patched(sync.time, "sleep")
        patched(sync, "get_auth_headers", return_value={})
        clock = patched(sync, "datetime", wraps=datetime)
        clock.now.side_effect = lambda tz: datetime(2027, 1, 1, 9, tzinfo=tz)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.canonical = Path(directory.name) / "canonical.json"
        self.mirror = Path(directory.name) / "public.json"
        patched(sync, "OUTPUT_FILE", new=self.canonical)
        patched(sync, "DASHBOARD_FILE", new=self.mirror)

    def test_year_rollover_cursor_update_preserves_legacy_and_zero_hours(self):
        legacy = {"date": "2016-02-29", "hours": 1.5, "task": "Legacy"}
        old = {"date": "2026-12-31", "hours": 1, "external_id": "1"}
        sync.save_data([legacy, old])
        link = sync.HARVEST_API_URL + "?cursor=next"
        self.get.side_effect = [page(entry(), next_url=link, total=2),
                                page(entry(2, "2027-01-01", 0), total=2)]
        sync.main()
        first, second = self.get.call_args_list
        self.assertEqual(first.kwargs["params"]["from"], "2026-12-24")
        self.assertEqual(first.kwargs["params"]["to"], "2027-01-01")
        self.assertEqual(first.kwargs["timeout"], sync.REQUEST_TIMEOUT)
        self.assertFalse(first.kwargs["allow_redirects"])
        self.assertEqual(second.args[0], link)
        self.assertIsNone(second.kwargs["params"])
        self.assertEqual(self.mirror.read_bytes(), self.canonical.read_bytes())
        rows, last = sync.load_existing_data()
        self.assertEqual(last, "2027-01-01")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2], legacy)
        self.assertEqual(rows[1]["hours"], 1.5)
        self.assertEqual(rows[0]["hours"], 0)
        self.assertEqual(rows[0]["year"], 2027)
        self.assertEqual(rows[0]["weekNum"], 53)

    def test_match_legacy_before_discarding_private_fields_from_api_rows(self):
        task = "[Individual] Blogging"
        matching = {"date": "2026-12-31", "hours": 1.5, "task": task,
                    "notesClean": "match this legacy row"}
        other = {**matching, "notesClean": "different row"}
        sync.save_data([matching, other])
        incoming = {**entry(), "task": {"name": task}, "notes": matching["notesClean"]}
        for hours, notes in [(1.5, matching["notesClean"]), (2, "new private note")]:
            self.get.return_value = page({**incoming, "hours": hours, "notes": notes})
            sync.main()
            rows, _ = sync.load_existing_data()
            self.assertEqual(len(rows), 2)
            self.assertIn(other, rows)
            refreshed = next(row for row in rows if row.get("external_id") == "1")
            self.assertEqual(refreshed["hours"], hours)
            self.assertNotEqual(refreshed["normalisedTask"], task)
            self.assertFalse({"task", "notes", "notesClean", "socialEntity", "socialContext",
                              "commuteContext"}.intersection(refreshed))
            self.assertNotIn(notes, self.canonical.read_text())
            self.assertEqual(self.mirror.read_bytes(), self.canonical.read_bytes())

    def test_retry_then_success(self):
        limited = page(status=429)
        limited.headers["Retry-After"] = "15"
        self.get.side_effect = [sync.requests.exceptions.Timeout(), limited,
                                page(status=503), page(entry())]
        self.assertEqual(sync.fetch_time_entries("2026-12-31"), [entry()])
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [2, 15, 8])

    def test_numeric_pagination_uses_complete_link_without_reconstructing_filters(self):
        link = sync.HARVEST_API_URL + "?page=2&per_page=1&from=2026-12-31&to=2027-01-01"
        first = page(entry(), next_url=link)
        first.json.return_value["next_page"] = 2
        self.get.side_effect = [first, page(entry(2))]
        self.assertEqual(sync.fetch_time_entries("2026-12-31"), [entry(), entry(2)])
        self.assertEqual(self.get.call_args.args[0], link)
        self.assertIsNone(self.get.call_args.kwargs["params"])

    def test_retry_budget_and_permanent_errors(self):
        for status, attempts in [(429, sync.MAX_RETRIES + 1), (401, 1), (302, 1)]:
            with self.subTest(status=status):
                self.get.reset_mock()
                self.get.return_value = page(status=status)
                with self.assertRaises(RuntimeError):
                    sync.fetch_time_entries("2026-12-31")
                self.assertEqual(self.get.call_count, attempts)

    def test_excessive_retry_after_aborts_without_sleeping(self):
        response = page(status=429)
        response.headers["Retry-After"] = "3600"
        self.get.return_value = response
        with self.assertRaises(RuntimeError):
            sync.fetch_time_entries("2026-12-31")
        self.sleep.assert_not_called()

    def test_invalid_batches_never_advance_history(self):
        sync.save_data([{"date": "2026-12-31", "external_id": "1", "hours": 1}])
        original = self.canonical.read_bytes()
        link = sync.HARVEST_API_URL + "?cursor=next"
        cases = {
            "short": [page(entry(), total=2)],
            "empty": [page(total=0)],
            "rewind": [page(entry(spent_date="2026-12-30"))],
            "changing total": [page(entry(), next_url=link, total=2), page(entry(2), total=3)],
            "loop": [page(entry(), next_url=link), page(entry(2), next_url=link)],
            "foreign": [page(entry(), next_url="https://example.org/")],
            "wrong path": [page(entry(), next_url=sync.HARVEST_API_URL + "/other?page=2")],
            "duplicate": [page(entry(), entry())],
            "invalid hours": [page(entry(hours=float("nan")))],
            "outside window": [page(entry(spent_date="2027-01-02"))],
            "unknown task": [page({**entry(), "task": {"name": "Unmapped"}})],
        }
        for name, responses in cases.items():
            with self.subTest(name=name):
                self.get.reset_mock()
                self.get.side_effect = responses
                with self.assertRaises(SystemExit) as error:
                    sync.main()
                self.assertIsInstance(error.exception.__cause__, ValueError)
                self.assertEqual(self.get.call_count, len(responses))
                self.assertEqual(self.canonical.read_bytes(), original)
                self.assertEqual(self.mirror.read_bytes(), original)

    def test_corrupt_history_stops_before_fetch(self):
        self.canonical.write_text(json.dumps({"entries": [], "metadata": {}}))
        with self.assertRaises(SystemExit) as error:
            sync.main()
        self.assertIsInstance(error.exception.__cause__, ValueError)
        self.get.assert_not_called()

    def test_mirror_failure_preserves_canonical(self):
        self.canonical.write_text("untouched")
        self.mirror.mkdir()
        with self.assertRaises(OSError):
            sync.save_data([{"date": "2026-12-31", "hours": 1}])
        self.assertEqual(self.canonical.read_text(), "untouched")
        self.assertEqual(set(self.canonical.parent.iterdir()), {self.canonical, self.mirror})
