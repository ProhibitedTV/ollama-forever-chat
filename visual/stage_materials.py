"""Stage locally acquired, reviewed CC0 material maps and generate a pinned manifest.

No network access, archive extraction, or automatic legal approval.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import tempfile

if __package__:
    from .material_manifest import load_materials, MAX_BYTES
else:
    from material_manifest import load_materials, MAX_BYTES

CATALOG = {
    "desk_walnut": {
        "asset": "Fine Grained Wood",
        "source": "https://polyhaven.com/a/fine_grained_wood",
        "license_url": "https://polyhaven.com/license",
        "credit": "Poly Haven / Fine Grained Wood",
        "tile_m": .5,
    },
    "cabinet_walnut": {
        "asset": "Smoked Walnut Veneer",
        "source": "https://polyhaven.com/a/smoked_walnut_veneer",
        "license_url": "https://polyhaven.com/license",
        "credit": "Poly Haven / Smoked Walnut Veneer",
        "tile_m": .5,
    },
    "corkboard": {
        "asset": "Cork 001",
        "source": "https://ambientcg.com/view?id=Cork001",
        "license_url": "https://docs.ambientcg.com/license/",
        "credit": "ambientCG / Cork 001",
        "tile_m": .5,
    },
    "acoustic_fabric": {
        "asset": "Fabric 075",
        "source": "https://ambientcg.com/view?id=Fabric075",
        "license_url": "https://docs.ambientcg.com/license/",
        "credit": "ambientCG / Fabric 075",
        "tile_m": .3,
    },
}
ROLES = {"base_color", "roughness", "normal"}


def stage(selection, output, *, reviewed=False):
    """Copy explicitly selected maps to a new directory; do not overwrite assets."""
    if reviewed is not True:
        raise ValueError("Review asset identity, license, map roles and scale first")
    if not isinstance(selection,dict) or not selection or not selection.keys() <= CATALOG.keys():
        raise ValueError("Choose one or more known material slots")
    output=Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".material-stage-",dir=output.parent) as tmp:
        bundle=Path(tmp)/"bundle"
        bundle.mkdir()
        entries=[]
        for slot,spec in sorted(selection.items()):
            if not isinstance(spec,dict) or set(spec)-{"maps","tile_m","normal_convention"}:
                raise ValueError("Unexpected selection field")
            maps=spec.get("maps")
            if not isinstance(maps,dict) or not {"base_color","roughness"} <= maps.keys() <= ROLES:
                raise ValueError("Select base_color and roughness; optional OpenGL normal")
            if "normal" in maps and spec.get("normal_convention")!="OpenGL":
                raise ValueError("Explicitly identify the OpenGL normal map")
            tile=spec.get("tile_m",CATALOG[slot]["tile_m"])
            if type(tile) not in (int,float) or not math.isfinite(tile) or not .05<=tile<=5:
                raise ValueError("Invalid tile size")
            target=bundle/slot
            target.mkdir()
            entry={**CATALOG[slot],"slot":slot,"license":"CC0-1.0",
                   "commercial_use_reviewed":True,"tile_m":tile,"maps":{}}
            if "normal" in maps:
                entry["normal_convention"]="OpenGL"
            seen=set()
            for role,local in sorted(maps.items()):
                if not isinstance(local,str):
                    raise ValueError("Specify a local map file")
                src=Path(local).resolve(strict=True)
                if (not src.is_file() or src.suffix.lower() not in (".png",".jpg",".jpeg",".exr")
                        or not 0<src.stat().st_size<=MAX_BYTES or src in seen):
                    raise ValueError("Invalid or reused input map")
                seen.add(src)
                dst=target/(role+src.suffix.lower())
                with src.open("rb") as inp,dst.open("xb") as out:
                    # Bound copies even if a source changes size after stat().
                    size=0
                    digest=hashlib.sha256()
                    while chunk:=inp.read(1024*1024):
                        size+=len(chunk)
                        if size>MAX_BYTES:
                            raise ValueError("Texture exceeds size limit")
                        digest.update(chunk)
                        out.write(chunk)
                if not size:
                    raise ValueError("Empty texture")
                entry["maps"][role]={"path":dst.relative_to(bundle).as_posix(),
                                      "sha256":digest.hexdigest()}
            entries.append(entry)
        manifest=bundle/"materials.json"
        manifest.write_text(json.dumps({"schema":1,"materials":entries},indent=2),encoding="utf-8")
        load_materials(manifest)
        if output.exists():
            raise FileExistsError(output)
        bundle.rename(output)
    return output/"materials.json"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--selection",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--reviewed",action="store_true",
                   help="Attest you verified actual asset identity, licensing and map roles")
    a=p.parse_args()
    selection=json.loads(a.selection.read_text(encoding="utf-8"))
    print(stage(selection,a.output,reviewed=a.reviewed))


if __name__=="__main__":
    main()
