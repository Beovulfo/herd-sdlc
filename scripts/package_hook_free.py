"""Build hook-free marketplace ZIPs from the shared Herd plugin."""
import argparse
import json
import shutil
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"

FOLDER_README = """# Herd (hook-free)

Herd is an evidence-based autopilot for building software: you give a goal and success criteria,
each with an executable check, the agent delivers code, and `herd done` succeeds only when fresh
evidence passes.

## What it runs

- `python3` runs `scripts/herd.py`, the Herd command line, from this plugin.
- `git` reads and commits the project's own changes. `herd pr` also pushes the task branch with `git`.
- The project's own check commands run, as the criteria name them.
- `gh` runs only for `herd pr`, when you ask for a pull request: it opens or updates the pull request.

## What it sends

Nothing. The plugin makes no network calls of its own. The only calls that leave the machine are
the `gh` calls you start with `herd pr`.

## Hooks

This package has no hooks, no agents and no lifecycle scripts. It holds skills and one Python
script. The full plugin, with edit guards, is in the Herd repository marketplace.

Licensed under Apache-2.0. Source: https://github.com/Beovulfo/herd-sdlc
"""


def entries(host):
    """Return the sorted (name, bytes) files of the selected host's package."""
    manifest_path = f".{host}-plugin/plugin.json"
    manifest = json.loads((PLUGIN / manifest_path).read_text())
    manifest.pop("hooks", None)
    if host == "codex":
        manifest["interface"].update(
            shortDescription="Verify coding work",
            capabilities=["Skills"],
        )
    paths = [PLUGIN / "LICENSE", PLUGIN / "NOTICE"]
    for directory in ("skills", "scripts"):
        paths.extend(path for path in (PLUGIN / directory).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc")
    files = [(p.relative_to(PLUGIN).as_posix(), p.read_bytes()) for p in paths]
    files += [(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode()),
              ("scripts/hook-free", b"Herd runs in one session without lifecycle hooks.\n")]
    return sorted(files), manifest["version"]


def build(output, host):
    """Write the selected host's manifest and shared skills and CLI into one ZIP."""
    files, version = entries(host)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"herd-{version}-{host}-hook-free.zip"
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
        for name, contents in files:
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, contents, compress_type=ZIP_DEFLATED)
    return archive


def folder_files():
    """Return the Claude package files plus the folder's README, as {name: bytes}."""
    files = dict(entries("claude")[0])
    files["README.md"] = FOLDER_README.encode()
    return files


def build_folder(folder):
    """Replace the folder with the Claude package files plus README.md."""
    if folder.exists():
        shutil.rmtree(folder)
    for name, contents in folder_files().items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", help="directory for the marketplace ZIPs")
    parser.add_argument("--folder", type=Path, help="write the Claude package as a folder")
    args = parser.parse_args()
    if args.folder:
        print(build_folder(args.folder))
    if not args.output:
        if not args.folder:
            parser.error("give an output directory or --folder")
        return
    for host in ("codex", "claude"):
        print(build(args.output, host))


if __name__ == "__main__":
    main()
