"""Validate reviewed local PBR asset sets without importing Blender."""
import hashlib
import json
import math
from pathlib import Path

SLOTS = {"desk_walnut", "corkboard", "acoustic_fabric", "cabinet_walnut"}
MAPS = {"base_color", "roughness", "normal"}
MAX_BYTES = 64 * 1024 * 1024


def load_materials(path):
    path = Path(path).resolve(strict=True)
    root = path.parent
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != 1 or not isinstance(data.get("materials"), list):
        raise ValueError("Invalid PBR manifest")
    result = {}
    for entry in data["materials"]:
        if not isinstance(entry, dict):
            raise ValueError("Invalid material entry")
        slot = entry.get("slot")
        if slot not in SLOTS or slot in result:
            raise ValueError("Unknown or duplicate material slot")
        if entry.get("commercial_use_reviewed") is not True:
            raise ValueError("Unreviewed texture")
        for k in ("source", "license", "credit"):
            if not isinstance(entry.get(k), str) or not entry[k].strip():
                raise ValueError("Missing provenance: "+k)
        scale = entry.get("tile_m")
        if type(scale) not in (float,int) or not math.isfinite(scale) or not .05 <= scale <= 5:
            raise ValueError("Invalid physical tile size")
        maps = entry.get("maps")
        if not isinstance(maps, dict) or not {"base_color","roughness"} <= maps.keys() <= MAPS:
            raise ValueError("Base color and roughness required; unsupported map")
        checked = {}
        for role, spec in maps.items():
            if not isinstance(spec,dict) or not isinstance(spec.get("path"),str):
                raise ValueError("Invalid map specification")
            rel = Path(spec["path"])
            p = (root / rel).resolve(strict=True)
            if (rel.is_absolute() or not p.is_relative_to(root) or not p.is_file()
                    or p.suffix.lower() not in (".jpg",".jpeg",".png",".exr")
                    or not 0 < p.stat().st_size <= MAX_BYTES):
                raise ValueError("Invalid texture file")
            with p.open("rb") as f:
                digest=hashlib.file_digest(f,"sha256").hexdigest()
            if digest != spec.get("sha256"):
                raise ValueError("Texture checksum mismatch")
            checked[role] = p
        if "normal" in checked and entry.get("normal_convention")!="OpenGL":
            raise ValueError("Only OpenGL normal maps accepted")
        result[slot] = {**entry,"maps":checked}
    return result
