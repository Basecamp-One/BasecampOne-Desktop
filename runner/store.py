"""The runner's built-in models: the .bcmodel packages in its models folder, offered to the page as the site's
catalogue (models/index.json, the shape tools/build.js writes). Packages are checked when listed and again when read.
"""
from pathlib import Path

from package import PackageError, read_package

PREVIEWS = {"badlands": "previews/badlands.png"}       # = tools/build.js PREVIEWS


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.files, self.entries, self.problems = {}, [], []
        for path in sorted(self.folder.glob("*.bcmodel")):
            try:
                header, _, _ = read_package(path.read_bytes())
            except PackageError as error:
                self.problems.append(f"{path.name}: {error}")
                continue
            if header["id"] in self.files:
                self.problems.append(f"{path.name}: a second package with id {header['id']} (ignored)")
                continue
            self.files[header["id"]] = path
            card = dict(header["card"], name=header.get("name") or header["card"].get("name"),
                        version=header["version"], title=header.get("title") or header.get("name"),
                        tagline=header.get("tagline", ""), about=header.get("about", ""), data=header.get("data", []),
                        preview=PREVIEWS.get(header["id"]), file="package", file_f16=None)
            self.entries.append({"id": header["id"], "card": card})
        # The default model first (as tools/build.js), then the rest by id.
        self.entries.sort(key=lambda e: (e["id"] != "badlands", e["id"]))

    def catalogue(self):
        return self.entries

    def read(self, model_id):
        if model_id not in self.files:
            raise KeyError(f"Model not found: {model_id}")
        return read_package(self.files[model_id].read_bytes())
