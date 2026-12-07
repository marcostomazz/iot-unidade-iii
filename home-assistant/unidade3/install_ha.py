"""Instala os arquivos da Unidade III no contêiner existente do Home Assistant."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path("/config")
STAGING = Path("/tmp/unidade3-instalar")
CONFIG = ROOT / "configuration.yaml"
SNIPPET = """
# Unidade III (IoT)
homeassistant:
  packages:
    unidade3: !include unidade3-package.yaml

lovelace:
  dashboards:
    unidade-iii:
      mode: yaml
      title: Unidade III
      show_in_sidebar: true
      filename: unidade3-dashboard.yaml
"""


def main():
    existing = CONFIG.read_text(encoding="utf-8")
    if SNIPPET not in existing and re.search(r"^(homeassistant|lovelace)\s*:", existing, re.MULTILINE):
        raise SystemExit("Integre manualmente: configuration.yaml já define homeassistant ou lovelace.")
    destination = {
        STAGING / "ha-package.yaml": ROOT / "unidade3-package.yaml",
        STAGING / "dashboard.yaml": ROOT / "unidade3-dashboard.yaml",
    }
    old_files = {path: path.read_bytes() if path.exists() else None
                 for path in (*destination.values(), CONFIG)}
    try:
        if SNIPPET not in existing:
            backup = ROOT / "configuration.pre-unidade3.yaml"
            if not backup.exists():
                shutil.copy2(CONFIG, backup)
            CONFIG.write_text(existing.rstrip() + "\n" + SNIPPET, encoding="utf-8")
        for source, target in destination.items():
            shutil.copyfile(source, target)
        subprocess.run(["python", "-m", "homeassistant", "--script", "check_config", "-c", str(ROOT)], check=True)
    except BaseException:
        for path, contents in old_files.items():
            if contents is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(contents)
        raise


if __name__ == "__main__":
    main()
