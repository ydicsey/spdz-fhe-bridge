import importlib.util
from pathlib import Path
import subprocess

spec = importlib.util.spec_from_file_location("ci_changes", Path(__file__).resolve().parents[1] / "scripts/ci_changes.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

def test_docs_only():
    assert ci.documentation_only(["README.md", "docs/architecture.md"])
    assert not ci.documentation_only([])
    for path in ("docs/legacy/reproduce_v2.sh", "docs/legacy/summarize_v2.py", "AGENTS.md", "tools/compiler.py", "patches/a.patch", ".github/workflows/ci.yml", "unknown.md", "requirements.txt"):
        assert not ci.documentation_only(["README.md", path])

def test_rename_and_deletion(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()
    git("init", "-q")
    git("config", "user.email", "test@example.invalid")
    git("config", "user.name", "CI test")
    (tmp_path / "code.py").write_text("pass\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("mv", "code.py", "README.md")
    git("commit", "-qm", "rename")
    paths = ci.changed_paths(base, git("rev-parse", "HEAD"))
    assert set(paths) == {"code.py", "README.md"}
    assert not ci.documentation_only(paths)
    git("rm", "README.md")
    git("commit", "-qm", "delete")
    assert ci.documentation_only(ci.changed_paths("HEAD^", "HEAD"))
    assert not ci.changed_paths("0" * 40, "HEAD")
