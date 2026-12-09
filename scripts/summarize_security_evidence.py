"""Print public package advisory identifiers only, never internal data."""
import json
import sys
from pathlib import Path


def main(directory):
    for path in sorted(Path(directory).glob("*-audit.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        print(path.name)
        if "dependencies" in data:
            for package in data["dependencies"]:
                for vulnerability in package.get("vulns", []):
                    print(package["name"], package["version"], vulnerability["id"],
                          "fixed:", ",".join(vulnerability.get("fix_versions", [])) or "unavailable")
        for name, item in data.get("vulnerabilities", {}).items():
            print(name, item.get("severity"), item.get("range"), "fix:", item.get("fixAvailable"))
            for via in item.get("via", []):
                if isinstance(via, dict):
                    print("  ", via.get("source"), via.get("url"), via.get("range"))


if __name__ == "__main__":
    main(sys.argv[1])
