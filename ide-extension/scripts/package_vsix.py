"""Build assistant-ide-link-<version>.vsix without npm: a .vsix is a zip with two small XML
files and the extension under extension/. Install it in VS Code or Cursor with
"Extensions: Install from VSIX...".

    python3 scripts/package_vsix.py [out_dir]
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
SHIPPED = ["package.json", "extension.js", "README.md", "lib", "media"]

CONTENT_TYPES = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension=".json" ContentType="application/json"/>
<Default Extension=".js" ContentType="application/javascript"/>
<Default Extension=".css" ContentType="text/css"/>
<Default Extension=".svg" ContentType="image/svg+xml"/>
<Default Extension=".md" ContentType="text/markdown"/>
<Default Extension=".vsixmanifest" ContentType="text/xml"/>
</Types>
"""


def manifest(pkg: dict) -> str:
    v = {k: escape(str(pkg[k])) for k in ("name", "publisher", "version", "displayName", "description")}
    engine = escape(pkg["engines"]["vscode"])
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="{v['name']}" Version="{v['version']}" Publisher="{v['publisher']}"/>
    <DisplayName>{v['displayName']}</DisplayName>
    <Description xml:space="preserve">{v['description']}</Description>
    <Tags>education</Tags>
    <Categories>Education,Other</Categories>
    <GalleryFlags>Public</GalleryFlags>
    <Properties>
      <Property Id="Microsoft.VisualStudio.Code.Engine" Value="{engine}"/>
      <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
    </Properties>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code"/>
  </Installation>
  <Dependencies/>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
    <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
  </Assets>
</PackageManifest>
"""


def main() -> None:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
    pkg = json.loads((ROOT / "package.json").read_text())
    out = out_dir / f"{pkg['name']}-{pkg['version']}.vsix"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as vsix:
        vsix.writestr("[Content_Types].xml", CONTENT_TYPES)
        vsix.writestr("extension.vsixmanifest", manifest(pkg))
        for name in SHIPPED:
            path = ROOT / name
            for file in sorted([path] if path.is_file() else path.rglob("*")):
                if file.is_file():
                    vsix.write(file, f"extension/{file.relative_to(ROOT).as_posix()}")
    print(out)


if __name__ == "__main__":
    main()
