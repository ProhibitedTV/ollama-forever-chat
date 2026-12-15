"""Compare two native scene integrity reports; does not import Blender."""
import argparse
import json
from pathlib import Path

FIELDS=("roots","signatures","samples","frame_range","markers")


def compare(before,after,*,require_rigs=False):
    failures=[]
    for label,report in (("before",before),("after",after)):
        if report.get("schema")!=1:
            failures.append(label+": unsupported schema")
        for field in FIELDS:
            if field not in report:
                failures.append(label+": missing "+field)
        if report.get("external_assets",{}).get("missing")!=[]:
            failures.append(label+": missing or unreported external assets")
        if require_rigs and (report.get("protected_armature_count",0)<2
                             or report.get("protected_mesh_count",0)<2):
            failures.append(label+": fewer than two protected rigs or meshes")
    for field in FIELDS:
        if before.get(field)!=after.get(field):
            failures.append("Changed protected "+field)
    return failures


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("before",type=Path)
    p.add_argument("after",type=Path)
    p.add_argument("--require-rigs",action="store_true")
    a=p.parse_args()
    before=json.loads(a.before.read_text(encoding="utf-8"))
    after=json.loads(a.after.read_text(encoding="utf-8"))
    failures=compare(before,after,require_rigs=a.require_rigs)
    print(json.dumps({"passed":not failures,"failures":failures},indent=2))
    return int(bool(failures))


if __name__=="__main__":
    raise SystemExit(main())
