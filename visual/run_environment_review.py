"""Run the complete Night Signal environment refinement and locked A/B review.

Local Blender only; no network, streaming, or modification of the source blend.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
from time import monotonic

if __package__:
    from .compare_scene_integrity import compare
    from .cycles_device import valid_evidence
else:
    from compare_scene_integrity import compare
    from cycles_device import valid_evidence

HERE = Path(__file__).resolve().parent
CAMERAS = ("CAM_WIDE", "CAM_ELIAS", "CAM_GRANT", "CAM_BREAK")


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def command(blender, source, script, args):
    return [str(blender), "--background", "--disable-autoexec", str(source),
            "--python-exit-code", "1", "--python", str(HERE/script), "--",
            *map(str,args)]


def build_steps(blender, source, root, *, photos=None, materials=None, optics=False,
                glass=False, neon_intensity=.72, frame=1, engine="CYCLES", scale=100, samples=32, operator_detail=False, archive_detail=False,
                rig_roots=(), require_rigs=False, audit_frames=(), cycles_device="CPU"):
    """Return ordered commands and required outputs. Keep source paths absolute."""
    steps=[]
    current=source
    def add(name, script, args, outputs, next_source=None):
        nonlocal current
        steps.append((name,command(blender,current,script,args),outputs))
        if next_source is not None:
            current=next_source
    audit_enabled=bool(require_rigs or rig_roots or audit_frames)
    audit_args=[arg for name in rig_roots for arg in ("--root",name)]
    audit_args += [arg for f in audit_frames for arg in ("--frame",f)]
    if require_rigs:
        audit_args.append("--require-rigs")
    if audit_enabled:
        report=root/"integrity_before.json"
        add("integrity_before","audit_scene_integrity.py",["--output",report]+audit_args,[report])
    out=root/"01_midnight.blend"
    add("01_midnight","refine_midnight_studio.py",
        ["--output",out]+(["--photos",photos] if photos else []),[out],out)
    out=root/"02_control_room.blend"
    report=root/"02_control_room.json"
    add("02_control_room","refine_control_room.py",
        ["--output",out,"--report",report]+(["--glass"] if glass else []),[out,report],out)
    out=root/"03_heritage.blend"
    report=root/"03_heritage.json"
    add("03_heritage","refine_heritage.py",["--output",out,"--report",report],[out,report],out)
    out=root/"04_closeups.blend"
    add("04_closeups","refine_closeups.py",["--output",out],[out],out)
    if operator_detail or archive_detail:
        out=root/"04b_operator.blend"
        report=root/"04b_operator.json"
        add("04b_operator","refine_operator_console.py",["--output",out,"--report",report],[out,report],out)
    if archive_detail:
        out=root/"04c_archive.blend"
        report=root/"04c_archive.json"
        add("04c_archive","refine_archive_transport.py",["--output",out,"--report",report],[out,report],out)
    if materials or optics:
        out=root/"05_photographic.blend"
        report=root/"05_photographic.json"
        args=["--output",out,"--report",report]
        if materials:
            args+=["--manifest",materials]
        if optics:
            args+=["--optics"]
        add("05_photographic","refine_photographic.py",args,[out,report],out)
    if neon_intensity is not None:
        if not math.isfinite(neon_intensity) or not 0<=neon_intensity<=1:
            raise ValueError("Neon intensity must be 0..1")
        out=root/"06_neon.blend"
        add("06_neon","refine_neon.py",["--output",out,"--intensity",neon_intensity],[out],out)
    final=current
    if audit_enabled:
        report=root/"integrity_after.json"
        add("integrity_after","audit_scene_integrity.py",["--output",report]+audit_args,[report])
    settings=["--frame",frame,"--engine",engine,"--scale",scale,"--samples",samples,
              "--cycles-device",cycles_device]
    for name,blend in (("review_before",source),("review_after",final)):
        folder=root/name
        outputs=[folder/"review.json"]+[folder/(c+".png") for c in CAMERAS]
        steps.append((name,command(blender,blend,"render_studio_review.py",
                                    ["--output",folder]+settings),outputs))
    return steps,final


def png_dimensions(path):
    # Lightweight header check; actual render inspection is a separate gate.
    with path.open("rb") as f:
        header=f.read(24)
    if len(header)!=24 or header[:8]!=b"\x89PNG\r\n\x1a\n" or header[12:16]!=b"IHDR":
        raise ValueError("Invalid PNG header: "+str(path))
    return list(struct.unpack(">II",header[16:24]))


def verify_review(folder, source, *, frame, engine, scale, samples, cycles_device="CPU"):
    data=json.loads((folder/"review.json").read_text(encoding="utf-8"))
    dims=[1920*scale//100,1080*scale//100]
    if (data.get("schema")!=1 or data.get("source_sha256")!=digest(source)
            or data.get("resolution")!=dims or data.get("frame")!=frame
            or data.get("engine")!=engine or (engine=="CYCLES" and data.get("cycles_samples")!=samples)):
        raise ValueError("Review metadata mismatch: "+str(folder))
    if engine=="CYCLES" and not valid_evidence(data.get("cycles_device"),cycles_device):
        raise ValueError("Missing or mismatched Cycles device evidence")
    shots=data.get("shots")
    if not isinstance(shots,list) or [s.get("camera") for s in shots]!=list(CAMERAS):
        raise ValueError("Missing or reordered camera review")
    for shot in shots:
        name=shot["camera"]+".png"
        path=folder/name
        if shot.get("path")!=name or shot.get("sha256")!=digest(path) or png_dimensions(path)!=dims:
            raise ValueError("Invalid review image: "+name)
    return data


def compare_reviews(before,after):
    for key in ("engine","frame","resolution","cycles_samples","cycles_device","exposure","view_transform","blender"):
        if before.get(key)!=after.get(key):
            raise ValueError("A/B setting mismatch: "+key)
    for a,b in zip(before["shots"],after["shots"]):
        if a.get("camera")!=b.get("camera") or a.get("matrix")!=b.get("matrix"):
            raise ValueError("A/B camera transform mismatch")


def execute(blender,source,root,*,photos=None,materials=None,optics=False,
            glass=False,neon_intensity=.72,frame=1,engine="CYCLES",scale=100,samples=32,operator_detail=False,archive_detail=False,
            timeout=1800,runner=subprocess.run,rig_roots=(),require_rigs=False,audit_frames=(),cycles_device="CPU"):
    source=Path(source).resolve(strict=True)
    root=Path(root).resolve()
    if source.suffix.lower()!=".blend" or not source.is_file():
        raise ValueError("Expected original saved .blend")
    if engine not in ("CYCLES","BLENDER_EEVEE_NEXT") or scale not in (50,100) or not 1<=samples<=256 or not 1<=timeout<=7200:
        raise ValueError("Unsupported review settings")
    if cycles_device not in ("CPU","OPTIX","CUDA") or (engine!="CYCLES" and cycles_device!="CPU"):
        raise ValueError("Unsupported Cycles backend for review engine")
    if photos:
        photos=Path(photos).resolve(strict=True)
    if materials:
        materials=Path(materials).resolve(strict=True)
    steps,final=build_steps(blender,source,root,photos=photos,materials=materials,
                            optics=optics,glass=glass,neon_intensity=neon_intensity,frame=frame,engine=engine,operator_detail=operator_detail,archive_detail=archive_detail,
                            scale=scale,samples=samples,rig_roots=rig_roots,require_rigs=require_rigs,audit_frames=audit_frames,
                            cycles_device=cycles_device)
    source_hash=digest(source)
    root.mkdir(parents=True,exist_ok=False)
    records=[]
    integrity=None
    for name,argv,outputs in steps:
        log=root/(name+".log")
        started=monotonic()
        with log.open("xb") as f:
            result=runner(argv,stdout=f,stderr=subprocess.STDOUT,check=False,timeout=timeout)
        if result.returncode!=0:
            raise RuntimeError(name+" failed; inspect "+str(log))
        if any(not p.is_file() or p.stat().st_size==0 for p in outputs):
            raise RuntimeError(name+" missing output; inspect "+str(log))
        records.append({"stage":name,"seconds":round(monotonic()-started,3),
                        "log":log.name,"outputs":[{"path":p.relative_to(root).as_posix(),
                                                   "sha256":digest(p)} for p in outputs]})
        if digest(source)!=source_hash:
            raise RuntimeError("Source blend changed during workflow")
        if name=="integrity_after":
            reports=[json.loads((root/("integrity_"+side+".json")).read_text(encoding="utf-8"))
                     for side in ("before","after")]
            for report,blend in zip(reports,(source,final)):
                if report.get("source_sha256")!=digest(blend):
                    raise ValueError("Integrity report does not match saved scene")
            failures=compare(*reports,require_rigs=require_rigs)
            if failures:
                raise ValueError("Character integrity failed: "+"; ".join(failures))
            integrity={"passed":True,"require_rigs":require_rigs,
                       "before":"integrity_before.json","after":"integrity_after.json"}
    settings={"frame":frame,"engine":engine,"scale":scale,"samples":samples,"cycles_device":cycles_device}
    before=verify_review(root/"review_before",source,**settings)
    after=verify_review(root/"review_after",final,**settings)
    compare_reviews(before,after)
    if neon_intensity is not None:
        branding=after.get("neon")
        if not isinstance(branding,dict) or not math.isclose(branding.get("intensity",-1),neon_intensity,abs_tol=1e-5):
            raise ValueError("Missing or incorrect native neon brightness evidence")
    result={"schema":1,"source":str(source),"source_sha256":source_hash,
            "final_blend":final.name,"final_sha256":digest(final),
            "stages":records,"review_settings":settings,
            "photos_requested":bool(photos),"materials_requested":bool(materials),
            "optics_requested":optics,"glass_requested":glass,"operator_detail_requested":operator_detail or archive_detail,"archive_detail_requested":archive_detail,
            "neon_intensity":neon_intensity,"neon_verified":after.get("neon") if neon_intensity is not None else None,
            "character_integrity":integrity,
            "native_review_complete":True,"visual_acceptance":"pending human inspection"}
    with (root/"completed.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--blender",default="blender")
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--photos",type=Path)
    p.add_argument("--materials",type=Path)
    p.add_argument("--optics",action="store_true")
    p.add_argument("--glass",action="store_true")
    p.add_argument("--operator-detail",action="store_true",help="Optional detailed console and headphones")
    p.add_argument("--archive-detail",action="store_true",help="Optional tape transport and patch wiring; includes operator detail")
    neon=p.add_mutually_exclusive_group()
    neon.add_argument("--neon-intensity",type=float,default=.72)
    neon.add_argument("--no-neon",action="store_true")
    p.add_argument("--frame",type=int,default=1)
    p.add_argument("--rig-root",action="append",default=[],help="Additional exact rig root (repeatable)")
    p.add_argument("--require-rigs",action="store_true",help="Reject scenes without two protected armatures and meshes")
    p.add_argument("--audit-frame",type=int,action="append",default=[],help="Sample rig pose at this frame (repeatable)")
    p.add_argument("--engine",choices=("CYCLES","BLENDER_EEVEE_NEXT"),default="CYCLES")
    p.add_argument("--scale",type=int,choices=(50,100),default=100)
    p.add_argument("--samples",type=int,default=32)
    p.add_argument("--cycles-device",choices=("CPU","OPTIX","CUDA"),default="CPU")
    p.add_argument("--timeout",type=int,default=1800,help="Per-stage timeout in seconds")
    a=p.parse_args()
    blender=shutil.which(a.blender)
    if not blender:
        raise FileNotFoundError("Blender executable not found; supply --blender")
    result=execute(blender,a.source,a.output,photos=a.photos,materials=a.materials,
                   optics=a.optics,glass=a.glass,operator_detail=a.operator_detail,archive_detail=a.archive_detail,neon_intensity=None if a.no_neon else a.neon_intensity,
                   frame=a.frame,engine=a.engine,
                   scale=a.scale,samples=a.samples,timeout=a.timeout,
                   rig_roots=a.rig_root,require_rigs=a.require_rigs,audit_frames=a.audit_frame,
                   cycles_device=a.cycles_device)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
