import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parent.parent / "factory"))

import go_live  # noqa: E402

SHA = "a" * 40
OPEN = {"state": "open", "draft": False}


def run(name, conclusion, number=1):
    return {"id": number, "name": name, "conclusion": conclusion, "app": {"slug": "github-actions"}}


@pytest.mark.parametrize("kind, version", [
    ("fix", "0.10.1"), ("feature", "0.11.0"), ("breaking", "1.0.0"),
])
def test_version_follows_the_highest_release(kind, version):
    tags = ["v0.9.0", "v0.10.0", "v0.12.0-test.1", "trial-3", "test"]
    assert go_live.next_version(tags, kind) == version


def test_unknown_kind_is_refused():
    with pytest.raises(go_live.Refused):
        go_live.next_version([], "other")


def test_only_the_newest_result_of_both_checks_counts():
    passed = [run("factory / test", "success", 3), run("factory / trial", "success", 2)]
    go_live.refuse_unless_checked([run("factory / test", "failure", 1), *passed], SHA)
    for runs in ([], passed[:1], [*passed, run("factory / trial", "failure", 4)]):
        with pytest.raises(go_live.Refused):
            go_live.refuse_unless_checked(runs, SHA)


def test_only_an_open_and_current_pull_request_is_merged():
    go_live.refuse_unless_mergeable(OPEN, 0, ["main.py"])
    for pull, behind, files in (
        ({**OPEN, "state": "closed"}, 0, []),
        ({**OPEN, "draft": True}, 0, []),
        (OPEN, 1, []),
        (OPEN, 0, [".github/workflows/factory-check.yml"]),
    ):
        with pytest.raises(go_live.Refused):
            go_live.refuse_unless_mergeable(pull, behind, files)


def test_a_finished_release_is_found_again():
    release = {"tag_name": "v0.2.0", "body": f"New\n{go_live.marker(7)}", "draft": False}
    assert go_live.released_version([release], 7) == "0.2.0"
    assert go_live.released_version([release], 70) is None
    assert go_live.released_version([{**release, "draft": True}], 7) is None


@pytest.mark.parametrize("merged_tree, releases", [("same", 1), ("different", 0)])
def test_publishes_only_what_was_tried(monkeypatch, merged_tree, releases):
    answers = {
        "repos/o/r/pulls/7": {"merged": False},
        f"repos/o/r/git/commits/{SHA}": {"tree": {"sha": "same"}},
        "repos/o/r/git/commits/merged": {"tree": {"sha": merged_tree}},
    }
    calls = []

    def gh(*args, body=None):
        calls.append(args)
        return '{"sha": "merged"}'
    monkeypatch.setattr(go_live, "get", answers.__getitem__)
    monkeypatch.setattr(go_live, "get_all", lambda path: [])
    monkeypatch.setattr(go_live, "gh", gh)
    if releases:
        go_live.publish("o/r", "7", SHA, "New", "0.2.0")
    else:
        with pytest.raises(go_live.Refused):
            go_live.publish("o/r", "7", SHA, "New", "0.2.0")
    assert f"sha={SHA}" in calls[0]
    assert len([call for call in calls if call[:2] == ("release", "create")]) == releases
