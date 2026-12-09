"""Build hook-free marketplace ZIPs from the shared Herd plugin."""
import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


def build(output, host):
    """Write the selected host's manifest and shared skills and CLI into one ZIP."""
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
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"herd-{manifest['version']}-{host}-hook-free.zip"
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
        entries = [(p.relative_to(PLUGIN).as_posix(), p.read_bytes()) for p in paths]
        entries += [(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode()),
                    ("scripts/hook-free", b"Herd runs in one session without lifecycle hooks.\n")]
        for name, contents in sorted(entries):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, contents, compress_type=ZIP_DEFLATED)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the marketplace ZIPs")
    args = parser.parse_args()
    for host in ("codex", "claude"):
        print(build(args.output, host))


if __name__ == "__main__":
    main()
