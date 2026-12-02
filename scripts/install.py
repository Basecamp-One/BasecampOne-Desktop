"""Install the Windows alpha into this checkout. Repeat after pulling an update."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
REPO = "Basecamp-One/BasecampOne-Desktop"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install_models():
    manifest = json.loads((ROOT / "runner" / "VERSION").read_text(encoding="utf-8"))
    models = ROOT / "models"
    models.mkdir(exist_ok=True)
    for name, expected in manifest["models"].items():
        target = models / name
        if target.is_file() and sha256(target) == expected:
            continue
        print(f"Downloading {name}...", flush=True)
        url = f"https://github.com/{REPO}/releases/download/{manifest['model_release']}/{name}"
        with tempfile.TemporaryDirectory(dir=models) as scratch:
            with urllib.request.urlopen(url) as response, (Path(scratch) / name).open("wb") as out:
                shutil.copyfileobj(response, out, 1024 * 1024)
            download = Path(scratch) / name
            if sha256(download) != expected:
                sys.exit(f"Checksum mismatch for {name}. Run setup again to retry.")
            download.replace(target)


def main():
    if os.name != "nt" or sys.version_info[:2] != (3, 10) or struct.calcsize("P") != 8:
        sys.exit("Use 64-bit Python 3.10 for Windows. Run: py -3.10-64 setup_alpha.py")
    venv = ROOT / ".venv"
    python = venv / "Scripts" / "python.exe"
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(python), "-m", "pip", "install", "-q", "--disable-pip-version-check", "--only-binary=:all:", "-r",
                    str(ROOT / "scripts" / "requirements.txt")], check=True)
    install_models()
    print("Ready. Double-click Start Basecamp One to launch the app.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except urllib.error.URLError as error:
        sys.exit(f"Model download failed ({error}). Check the internet connection and run setup again.")
