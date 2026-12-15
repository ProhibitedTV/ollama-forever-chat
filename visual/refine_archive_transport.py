"""Add realistic archival tape transport and wired console rear connectors."""
import argparse
import json
from pathlib import Path
import sys
import math

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_night_signal as ns
from refine_control_room import snapshot,stem,PROTECTED
from studio_archive_layout import REEL_CENTERS,REEL_Z,FACE_Y,GUIDES,reel_faces,tape_route,patch_route,validate
from studio_console_layout import connector_centers

COLLECTION="12 Archival transport and patch wiring"


def check(obj,center,dimensions=None):
    if (obj is None or obj.type!="MESH" or obj.parent or obj.animation_data
            or (obj.location-Vector(center)).length>.006
            or (dimensions is not None and (obj.dimensions-Vector(dimensions)).length>.006)):
        raise ValueError("Original prop geometry changed; inspect manually")


def preflight(scene):
    validate()
    if scene.get("operator_detail_version")!=1 or scene.get("archive_transport_version") or COLLECTION in bpy.data.collections:
        raise ValueError("Use an operator-refined studio without archive pass")
    if any(n not in scene.objects for n in PROTECTED):
        raise ValueError("Missing protected objects")
    check(scene.objects.get("Reel recorder"),(1,2.4,1.13),(.30,.24,.29))
    check(scene.objects.get("Main desk top"),(0,-.62,.94),(4.85,1.24,.105))
    check(scene.objects.get("Mixer rear connector plate"),(0,-1.044,1.035),(.77,.008,.065))
    archive=bpy.data.collections.get("04 Paranormal archive")
    if not archive:raise ValueError("Archive collection missing")
    old=[o for o in archive.objects if stem(o) in ("Tape reel","Tape hub")]
    if len(old)!=4 or any(o.parent or o.animation_data for o in old):
        raise ValueError("Original tape transport changed")
    for x in REEL_CENTERS:
        for label,y in (("Tape reel",2.267),("Tape hub",2.25)):
            candidates=[o for o in old if stem(o)==label and abs(o.location.x-x)<.005]
            if len(candidates)!=1:raise ValueError("Original reel arrangement changed")
            check(candidates[0],(x,y,REEL_Z))
    racks=[o for o in scene.objects if stem(o)=="Equipment rack"]
    if len(racks)!=2:raise ValueError("Rack arrangement changed")
    check(min(racks,key=lambda o:o.location.x),(-2.57,2.36,.69),(.69,.69,1.38))
    return old


def flange(name,x,y,metal):
    verts,faces=reel_faces(x,y,REEL_Z)
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces);mesh.update()
    obj=ns.place(bpy.data.objects.new(name,mesh),name,metal)
    solid=obj.modifiers.new("Stamped flange thickness","SOLIDIFY")
    solid.thickness=.0015
    bevel=obj.modifiers.new("Rounded stamped edge","BEVEL")
    bevel.width=.0005;bevel.segments=2
    # Three spokes physically bridge the annulus and hub.
    for i in range(3):
        a=i*math.tau/3+.24
        o=ns.box("Stamped reel spoke",(x+.029*math.sin(a),y,REEL_Z+.029*math.cos(a)),
                 (.011,.002,.043),metal,.0006)
        o.rotation_euler.y=a


def transport(wood,black,metal,tape,cream,ink,amber):
    ns.box("Tape deck brushed faceplate",(1,FACE_Y,1.13),(.277,.006,.264),metal,.004)
    for i,x in enumerate(REEL_CENTERS):
        # Different pack diameters to suggest winding from supply to take-up.
        ns.cyl("Magnetic tape wound pack",(x,2.259,REEL_Z),(.043,.035)[i],.012,tape,(0,1,0))
        flange("Tape reel back flange",x,2.270,metal)
        flange("Tape reel front flange",x,2.248,metal)
        ns.cyl("Tape reel hub", (x,2.247,REEL_Z),.015,.028,black,(0,1,0))
        ns.cyl("Tape reel spindle cap",(x,2.230,REEL_Z),.007,.007,metal,(0,1,0))
    for x,z in GUIDES:
        ns.cyl("Tape guide roller",(x,2.256,z),.009,.019,metal,(0,1,0))
        ns.cyl("Tape guide spindle",(x,2.244,z),.003,.006,black,(0,1,0))
    ns.box("Tape head block",(1,2.267,1.068),(.072,.023,.033),black,.004)
    for x in (.979,1,1.021):
        ns.box("Tape head pole piece",(x,2.252,1.072),(.011,.004,.016),metal,.002)
    # Thin ribbon, not a thick round cable: 6.35 mm width along the reel axis.
    points=tape_route()
    verts=[(x,y,z) for x,z in points for y in (2.251,2.25735)]
    faces=[(i*2,i*2+1,i*2+3,i*2+2) for i in range(len(points)-1)]
    mesh=bpy.data.meshes.new("Quarter-inch tape ribbon")
    mesh.from_pydata(verts,[],faces);mesh.update()
    ns.place(bpy.data.objects.new("Quarter-inch tape ribbon",mesh),"Quarter-inch tape ribbon",tape)
    for i,label in enumerate(("STOP","PLAY","REW","FF")):
        x=.918+i*.054
        ns.box("Tape transport key",(x,2.268,1.019),(.036,.022,.016),black,.003)
        ns.text("Transport legend",label,(x,2.254,1.039),.010,ink)
    ns.text("Tape deck legend","FIELD RECORDINGS / 7½ IPS",(1,2.273,1.258),.012,ink)
    ns.box("Transport pilot lamp",(1.117,2.273,1.019),(.014,.005,.009),amber,.002)


def patch_wiring(metal,black,rubber,cream):
    centers=connector_centers()
    for i,index in enumerate((0,1,8)):
        x=centers[index]
        ns.cyl("Connected patch plug shell",(x,-1.074,1.036),.012,.038,metal,(0,1,0))
        ns.cyl("Patch plug strain relief",(x,-1.095,1.036),.008,.016,rubber,(0,1,0))
        points=patch_route(x,i)
        ns.cable("Routed program patch lead",points,.004,rubber)
        # Cable clip on the front fascia: keep the route away from chair travel.
        end=points[-1]
        ns.box("Fascia cable retention clip",(end[0],-1.270,end[2]),(.020,.020,.018),black,.003)
        ns.box("Patch cable channel marker",(x,-1.123,1.018),(.012,.015,.002),cream,.001)


def tape_cases(paper,ink,wood):
    for i,label in enumerate(("FIELD AUDIO / 01","SIGNAL LOG / 02","NIGHT ARCHIVE / 03")):
        x=-2.57+.018*(i%2)
        y=2.39+.008*i
        z=1.38+.014+i*.027
        o=ns.box("Archive tape storage carton",(x,y,z),(.205,.202,.025),paper,.003)
        ns.box("Archive tape carton spine",(x,y-.103,z),(.19,.003,.019),wood,.001)
        ns.text("Tape carton catalog legend",label,(x,y-.106,z),.009,ink)
        ns.box("Tape carton top index label",(x,y+.035,z+.013),(.15,.045,.001),paper,0)
        ns.text("Tape carton index","NS / "+str(i+1).zfill(2),(x,y+.035,z+.014),.014,ink,(0,0,0))


def apply(scene):
    bpy.context.view_layer.update()
    old=preflight(scene)
    before=snapshot(scene);count=len(scene.objects)
    ns.collection(COLLECTION)
    black=ns.material("Archive transport / black polymer",(.018,.021,.024),.65)
    metal=ns.material("Archive transport / satin aluminum",(.21,.22,.23),.41,.74)
    tape=ns.material("Archive transport / ferric oxide tape",(.12,.045,.023),.53)
    paper=ns.material("Archive transport / aged cardboard",(.47,.38,.25),.90,grain=True)
    cream=ns.material("Archive transport / marking tape",(.65,.58,.43),.88)
    ink=ns.material("Archive transport / print",(.028,.031,.028),.92)
    wood=ns.material("Archive transport / dark carton edge",(.23,.17,.10),.82)
    amber=ns.material("Archive transport / restrained pilot",(.76,.28,.04),.5,emission=.45)
    rubber=ns.material("Archive transport / cable jacket",(.013,.016,.017),.75)
    for o in old:o.hide_render=True;o.hide_set(True)
    transport(wood,black,metal,tape,cream,ink,amber)
    patch_wiring(metal,black,rubber,cream)
    tape_cases(paper,ink,cream)
    bpy.context.view_layer.update()
    if before!=snapshot(scene):raise RuntimeError("Protected camera/host/timeline changed")
    scene["archive_transport_version"]=1
    scene["environment_review"]="Native visual acceptance pending"
    return dict(schema=1,objects_before=count,objects_after=len(scene.objects),
                protected_state_unchanged=True,reels=2,connected_patch_leads=3,archive_cartons=3,
                transport="static scenic prop")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--report",type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Use saved refined studio and new output")
    if a.report and (a.report.exists() or a.report.resolve()==a.output.resolve()):raise FileExistsError(a.report)
    report=apply(bpy.context.scene)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
    print(json.dumps(report))


if __name__=="__main__":
    main()
