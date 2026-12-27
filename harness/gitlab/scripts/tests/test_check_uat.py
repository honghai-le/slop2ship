import contextlib
import io
import os
import sys
import unittest
import urllib.parse
from typing import Any, Dict, List
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import board  # noqa: E402
import check_uat  # noqa: E402
from test_board import Card  # noqa: E402
from test_check_mr import label_event  # noqa: E402

NEW, OLD = "a" * 40, "b" * 40


def deployed(sha: str, created: str, finished: str = "") -> Dict[str, Any]:
    return {"sha": sha, "created_at": created, "updated_at": finished or created, "deployable": {"finished_at": finished or created}}


class FakeGitLab:
    """One merge request (!7, for #5), merged at 00:10 and deployed to UAT at 00:12. The card is accepted at `accepted`."""

    def __init__(self) -> None:
        self.production = [deployed(OLD, "2026-01-01T00:00:00Z")]
        self.uat = [deployed(NEW, "2026-01-01T00:11:00Z", "2026-01-01T00:12:00Z")]
        self.commits = [{"id": NEW}]
        self.mr: Dict[str, Any] = {"iid": 7, "state": "merged", "merged_at": "2026-01-01T00:10:00Z", "labels": [],
                                   "description": "Related to #5", "author": {"username": "dev"}}
        self.mr_events: List[Dict[str, Any]] = []
        self.accept("po", "2026-01-01T00:30:00Z")

    def accept(self, who: str, when: str) -> None:
        self.events = Card().to_develop().events + [label_event("phase::uat", "flow-bot", when="2026-01-01T00:11:30Z"),
                                                    label_event("status::approved", who, when=when)]

    def get(self, path: str, one_page: bool = False) -> Any:
        url = urllib.parse.urlsplit(path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path.endswith("/deployments"):
            return self.uat if query["environment"] == "uat" else self.production
        if url.path.endswith("/compare"):
            return {"commits": self.commits}
        if "/commits/" in url.path:
            return [self.mr, dict(self.mr, iid=8, state="opened")]
        if "/merge_requests/7/" in url.path:
            return self.mr_events
        return self.events if url.path.endswith("resource_label_events") else {"labels": ["phase::uat", "type::feature"]}


class CheckUatTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gitlab = FakeGitLab()

    def check(self) -> List[str]:
        with contextlib.redirect_stdout(io.StringIO()):
            return check_uat.check(self.gitlab, board.load(), "42", "group/app", NEW, "uat", "production",  # type: ignore[arg-type]
                                   {"ai-bot", "flow-bot"})

    def test_an_accepted_build_may_go(self) -> None:
        self.assertEqual(self.check(), [])

    def test_only_the_product_owner_can_accept(self) -> None:
        for who, words in (("ai-bot", "set by the AI account"), ("dev", "a second person must")):
            self.gitlab.accept(who, "2026-01-01T00:30:00Z")
            with self.subTest(who):
                (missing,) = self.check()
                self.assertIn("!7 group/app#5 UAT accepted by the user", missing)
                self.assertIn(words, missing)

    def test_accepted_before_anybody_could_try_it(self) -> None:
        self.gitlab.accept("po", "2026-01-01T00:11:45Z")  # the deployment started at 00:11 and ended at 00:12
        self.assertIn("before this change was in the UAT environment", self.check()[0])

    def test_another_build_than_the_one_people_tried(self) -> None:
        self.gitlab.uat[0]["sha"] = OLD
        self.assertIn("was never deployed to uat", self.check()[0])

    def test_changed_after_the_last_test_deployment(self) -> None:
        self.gitlab.mr["merged_at"] = "2026-01-01T00:20:00Z"
        self.assertEqual(self.check(), ["!7 was not deployed to uat after its merge"])

    def test_a_change_without_an_issue_or_a_merge_request(self) -> None:
        self.gitlab.mr["description"] = "Small fix"
        self.assertEqual(self.check(), ["!7 links no issue, so nobody accepted it"])
        self.gitlab.mr["state"] = "closed"
        self.assertEqual(self.check(), ["no merge request belongs to the new commits"])

    def test_a_person_can_accept_the_risk(self) -> None:
        self.gitlab.accept("ai-bot", "2026-01-01T00:30:00Z")
        self.gitlab.mr["labels"] = [check_uat.OVERRIDE]
        for who, ok in (("dev", False), ("ai-bot", False), ("reviewer", True)):
            self.gitlab.mr_events = [label_event(check_uat.OVERRIDE, who)]
            with self.subTest(who):
                self.assertEqual(self.check() == [], ok)

    def test_going_back_needs_no_new_test(self) -> None:
        self.gitlab.commits, self.gitlab.uat = [], []
        self.assertEqual(self.check(), [])

    def test_the_first_release_still_needs_the_same_build(self) -> None:
        self.gitlab.production = []
        self.assertEqual(self.check(), [])
        self.gitlab.uat = []
        self.assertEqual(len(self.check()), 1)

    def test_fails_closed(self) -> None:
        out = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(out):
            self.assertEqual(check_uat.main(["--uat-environment", "uat"]), 1)
        self.assertIn("SLOP2SHIP_READ_API_TOKEN", out.getvalue())


if __name__ == "__main__":
    unittest.main()
