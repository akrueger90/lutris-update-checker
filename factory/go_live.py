"""Take a pull request live, called by factory-release.yml.

`plan` decides whether the commit may go live and which version it becomes.
`publish` merges exactly that commit and publishes Otterdated.zip with it.
Both can be run again after a failure halfway through.
"""

import json
import os
import re
import subprocess
import sys

CHECKS = ("factory / test", "factory / trial")
VERSION = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
ZIP = "Otterdated.zip"


class Refused(Exception):
    """The change must not go live."""


def gh(*args, body=None):
    result = subprocess.run(
        ["gh", *args], input=body, capture_output=True, text=True
    )
    if result.returncode:
        raise Refused(f"gh {' '.join(args[:4])} failed: {result.stderr.strip()}")
    return result.stdout


def get(path):
    return json.loads(gh("api", path))


def get_all(path):
    """Read every page of a list."""
    pages = json.loads(gh("api", "--paginate", "--slurp", f"{path}?per_page=100"))
    return [item for page in pages for item in page]


def next_version(tags, kind):
    """Test versions such as v0.1.0-test.1 don't count."""
    found = [VERSION.fullmatch(tag) for tag in tags]
    major, minor, patch = max(
        (tuple(map(int, match.groups())) for match in found if match), default=(0, 0, 0)
    )
    if kind == "breaking":
        return f"{major + 1}.0.0"
    if kind == "feature":
        return f"{major}.{minor + 1}.0"
    if kind == "fix":
        return f"{major}.{minor}.{patch + 1}"
    raise Refused("The kind must be fix, feature or breaking.")


def marker(pr):
    return f"<!-- factory: pull request {pr} -->"


def released_version(releases, pr):
    for release in releases:
        if marker(pr) in (release["body"] or "") and not release["draft"]:
            return release["tag_name"].removeprefix("v")
    return None


def refuse_unless_checked(runs, sha):
    # A rerun has a higher id, so the newest result of each check wins.
    newest = {
        run["name"]: run["conclusion"]
        for run in sorted(runs, key=lambda run: run["id"])
        if run["app"]["slug"] == "github-actions"
    }
    for check in CHECKS:
        if newest.get(check) != "success":
            raise Refused(f"The check {check} has not passed for {sha}.")


def refuse_unless_mergeable(pull, behind_by, files):
    if pull["state"] != "open":
        raise Refused("The pull request is closed.")
    if pull["draft"]:
        raise Refused("The pull request is still a draft.")
    if behind_by:
        raise Refused("main has moved on. Update the branch, test and try it again.")
    if any(name.startswith(".github/workflows/") for name in files):
        raise Refused(
            "GitHub does not let a workflow merge changes to workflow files. "
            "The owner must merge this pull request, then start the release again."
        )


def plan(repo, pr, sha, kind, notes):
    if not pr.isdigit() or not re.fullmatch(r"[0-9a-f]{40}", sha) or not notes.strip():
        raise Refused("Needs a pull request number, a full commit id and notes.")
    pull = get(f"repos/{repo}/pulls/{pr}")
    main = pull["base"]["repo"]["default_branch"]
    if pull["head"]["sha"] != sha:
        raise Refused("The pull request changed after the owner tried it.")
    if pull["base"]["ref"] != main:
        raise Refused(f"The pull request does not go into {main}.")
    refuse_unless_checked(
        get(f"repos/{repo}/commits/{sha}/check-runs?per_page=100")["check_runs"], sha
    )
    version = released_version(get_all(f"repos/{repo}/releases"), pr)
    if not pull["merged"]:
        refuse_unless_mergeable(
            pull,
            get(f"repos/{repo}/compare/{main}...{sha}")["behind_by"],
            [file["filename"] for file in get_all(f"repos/{repo}/pulls/{pr}/files")],
        )
    elif not version and get(f"repos/{repo}/commits/{main}")["sha"] != pull["merge_commit_sha"]:
        raise Refused(f"This was merged without a version, and {main} has moved on since.")
    return version or next_version([tag["name"] for tag in get_all(f"repos/{repo}/tags")], kind)


def publish(repo, pr, sha, notes, version):
    pull = get(f"repos/{repo}/pulls/{pr}")
    if pull["merged"]:
        merged = pull["merge_commit_sha"]
    else:
        merged = json.loads(
            gh("api", "--method", "PUT", f"repos/{repo}/pulls/{pr}/merge",
               "-f", f"sha={sha}", "-f", "merge_method=squash")
        )["sha"]
    trees = {get(f"repos/{repo}/git/commits/{commit}")["tree"]["sha"] for commit in (merged, sha)}
    if len(trees) > 1:
        raise Refused("What was merged differs from what the owner tried. No version was created.")
    if released_version(get_all(f"repos/{repo}/releases"), pr):
        return
    # gh publishes the release only once the zip is uploaded, so the install
    # address, which leads to the latest release, never leads nowhere.
    gh("release", "create", f"v{version}", ZIP, "--repo", repo, "--target", merged, "--latest",
       "--title", f"Otterdated {version}", "--notes-file", "-",
       body=f"{notes.strip()}\n\nPull request #{pr}\n\n{marker(pr)}\n")


def main():
    env = os.environ
    repo, pr, sha, notes = (env[name] for name in ("GITHUB_REPOSITORY", "PR", "SHA", "NOTES"))
    if sys.argv[1] == "plan":
        version = plan(repo, pr, sha, env["KIND"], notes)
        with open(env["GITHUB_OUTPUT"], "a") as file:
            file.write(f"version={version}\n")
        print(f"This will become version {version}.")
    else:
        publish(repo, pr, sha, notes, env["VERSION"])
        print(f"Version {env['VERSION']} is live.")


if __name__ == "__main__":
    try:
        main()
    except Refused as reason:
        print(f"::error::{reason}")
        sys.exit(1)
