"""Conservative CI change classification. Unknown inputs always require validation."""
import os
import subprocess
import sys

def documentation_only(paths):
    return bool(paths) and all(
        (p.startswith("docs/") and p.endswith(".md"))
        or p in {"README.md", "README_zh-TW.md", "CONTRIBUTING.md"}
        for p in paths
    )

def changed_paths(base, head):
    if not base or not head or set(base) == {"0"}:
        return []
    # Compare the actual merge candidate to its base, including deletions and
    # both sides of renames (disable rename detection).
    raw = subprocess.check_output(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, head, "--"]
    )
    return [os.fsdecode(p) for p in raw.split(b"\0") if p]

def main():
    event = os.environ["CI_EVENT"]
    docs = False
    if event in {"pull_request", "push"}:
        try:
            paths = changed_paths(os.environ.get("CI_BASE"), os.environ.get("CI_HEAD"))
            docs = documentation_only(paths)
            print(f"Changed paths: {len(paths)}; documentation_only={docs}")
        except (OSError, subprocess.CalledProcessError):
            print("Unable to establish change set; running full validation")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
        f.write(f"documentation_only={str(docs).lower()}\n")

if __name__ == "__main__":
    main()
