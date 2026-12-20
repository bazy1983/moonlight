# PlatformIO pre-build script: MOONLIGHT_VERSION comes from the repository's VERSION file,
# the one version number shared with the Raspberry Pi lamp (see .github/workflows/release.yml).
import os
from pathlib import Path

Import("env")  # noqa: F821 (provided by PlatformIO)

version_file = Path(env["PROJECT_DIR"]).parent / "VERSION"  # noqa: F821
version = version_file.read_text().strip() if version_file.exists() else "0.0.0"
version = os.environ.get("MOONLIGHT_VERSION_OVERRIDE", version)  # e.g. to test an update
env.Append(CPPDEFINES=[("MOONLIGHT_VERSION", env.StringifyMacro(version))])  # noqa: F821
print(f"Moonlight version {version}")
