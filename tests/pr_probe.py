"""One `herd pr` or `herd done` in a throwaway repository, described by a small file (issue #202). Not a test module.

    origin: <url> | none        pushes to origin always land in a local bare repository
    gh: yes | no                a fake `gh`, or no `gh` on PATH at all
    command: pr [flags] | done | done-dirty
    herd.toml:                  the following lines are the file; no such line means no file

Prints herd's stdout (`done`: only its `Proven:` line), then `exit N` and `pushed: yes|no`.
`--refuse <toml>` runs `herd pr` with that herd.toml on a GitHub origin and passes herd's exit code and stderr on.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERD = Path(__file__).resolve().parent.parent / "plugin" / "scripts" / "herd.py"
PR_URL = "https://github.com/o/r/pull/7"
GH = f"""#!{sys.executable}
import os, sys
with open(os.environ["GH_LOG"], "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
if "--body-file" in sys.argv:
    sys.stdin.read()
if sys.argv[1:3] == ["pr", "view"]:
    sys.exit(1)
print("{PR_URL}")
"""


class Repo:
    """A quick-route task `t`, verified and committed, on branch herd/t."""

    def __init__(self, toml=None, origin="https://github.com/o/r.git", gh=True):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.work, self.bare, self.log = d / "w", d / "o.git", d / "gh.log"
        tools = d / "bin"
        for p in (self.work, tools, d / "home"):
            p.mkdir()
        (tools / "git").symlink_to(shutil.which("git"))
        exec_path = Path(subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip())
        for helper in ("git-receive-pack", "git-upload-pack"):  # git runs these through sh -c, so they need PATH
            (tools / helper).symlink_to(exec_path / helper)
        for name in ("sh", "true"):
            (tools / name).symlink_to(shutil.which(name) or f"/bin/{name}")
        if gh:
            (tools / "gh").write_text(GH)
            (tools / "gh").chmod(0o755)
        self.env = dict(os.environ, PATH=str(tools), HOME=str(d / "home"), GH_LOG=str(self.log),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="a",
                        GIT_AUTHOR_EMAIL="a@b", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@b")
        self.git("init", "-q", "--bare", str(self.bare))
        self.git("init", "-q")
        if origin:
            self.git("remote", "add", "origin", origin)
            self.git("config", "remote.origin.pushurl", str(self.bare))
        if toml is not None:
            (self.work / "herd.toml").write_text(toml)
            self.git("add", "herd.toml")
        self.git("commit", "-q", "--allow-empty", "-m", "i")
        for args in (("init", "t", "g", "--quick", "true"), ("verify",)):
            p = self.herd(*args)
            if p.returncode:
                raise RuntimeError(p.stderr)

    def commit_toml(self, toml):
        """Written after `herd init`: a broken herd.toml would otherwise raise the task's risk floor."""
        (self.work / "herd.toml").write_text(toml)
        self.git("add", "herd.toml")
        self.git("commit", "-q", "-m", "toml")
        return self

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.work, env=self.env, check=True, capture_output=True,
                              text=True).stdout

    def herd(self, *args):
        return subprocess.run([sys.executable, str(HERD), *args], cwd=self.work, env=self.env,
                              capture_output=True, text=True)

    def pushed(self):
        return "herd/t" in subprocess.run(["git", "branch", "--list"], cwd=self.bare, env=self.env,
                                          capture_output=True, text=True).stdout

    def gh_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


def main(argv):
    if argv[0] == "--refuse":
        p = Repo().commit_toml(argv[1] + "\n").herd("pr", "t")
        sys.stderr.write(p.stderr)
        return p.returncode
    head, sep, toml = Path(argv[0]).read_text().partition("herd.toml:\n")
    spec = dict(line.split(": ", 1) for line in head.splitlines() if line.strip())
    repo = Repo(toml=toml if sep else None, origin=None if spec["origin"] == "none" else spec["origin"],
                gh=spec["gh"] == "yes")
    command = spec["command"].split()
    if command[0] == "pr":
        p = repo.herd("pr", "t", *command[1:])
        out = p.stdout.splitlines()
    else:
        if command[0] == "done-dirty":
            (repo.work / "new.txt").write_text("x\n")
            repo.herd("verify")
        p = repo.herd("done")
        out = [line for line in p.stdout.splitlines() if line.startswith("Proven:")]
    print("\n".join([*out, f"exit {p.returncode}", f"pushed: {'yes' if repo.pushed() else 'no'}"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
