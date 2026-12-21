"""Build dist/clipper-windows.zip, the file web/public/install.ps1 downloads. Run: python scripts/package.py"""
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["config.toml", "pyproject.toml", "uv.lock", "creators/talk.toml", "creators/stream.toml"]


def build(out: Path) -> list[str]:
    paths = [ROOT / f for f in FILES]
    paths += sorted((ROOT / "clipper").glob("*.py")) + sorted((ROOT / "prompts").glob("*.md"))
    paths += sorted(p for p in (ROOT / "web" / "dist").rglob("*") if p.is_file())
    names = [p.relative_to(ROOT).as_posix() for p in paths]
    if "web/dist/index.html" not in names or "web/dist/app/index.html" not in names:
        raise SystemExit("web/dist is missing; the web build failed")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, name in zip(paths, names):
            z.write(path, name)
    return names


if __name__ == "__main__":
    subprocess.run("npm run build", cwd=ROOT / "web", shell=True, check=True)
    target = ROOT / "dist" / "clipper-windows.zip"
    count = len(build(target))
    print(f"{target} ({count} files, {target.stat().st_size / 1e6:.1f} MB)")
