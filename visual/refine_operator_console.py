"""Operator-facing console, rear patch panel and headset hardware refinement.

Additive saved-scene overlay: original simplified mixer controls remain hidden
for rollback. No character, camera, light, or timeline changes.
"""
import argparse
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
import build_night_signal as ns
from refine_control_room import snapshot,stem,boxes,PROTECTED
from refine_closeups import ring
from studio_console_layout import strips,connector_centers,validate,TOP,CENTER_Y,WIDTH,DEPTH
import refine_tape_and_patch as tape_detail

COLLECTION="11 Operator console and headphone hardware"
EXPECTED={"EQ knob":30,"Fader slot":10,"Fader cap":10,"Channel signal":10}


def preflight(scene):
    validate()
    if scene.get("closeup_detail_version")!=1 or scene.get("operator_detail_version") or COLLECTION in bpy.data.collections:
        raise ValueError("Use a close-up refined studio without operator pass")
    hardware=bpy.data.collections.get("03 Broadcast hardware")
    console=scene.objects.get("Central mixing console")
    if not hardware or not console or any(n not in scene.objects for n in PROTECTED):
        raise ValueError("Missing original studio hardware")
    if (console.parent or console.animation_data or console.type!="MESH"
            or (console.location-Vector((0,CENTER_Y,1.035))).length>.005
            or (console.dimensions-Vector((WIDTH,DEPTH,.085))).length>.005
            or any(abs(v)>1e-5 for v in console.rotation_euler)):
        raise ValueError("Console dimensions or pose changed; inspect manually")
    controls=[o for o in hardware.objects if stem(o) in EXPECTED]
    if any(sum(stem(o)==key for o in controls)!=count for key,count in EXPECTED.items()):
        raise ValueError("Original console control layout changed")
    cups=[o for o in hardware.objects if stem(o)=="Headphone earcup"]
    if len(cups)!=4 or any(o.parent or o.animation_data for o in controls+cups):
        raise ValueError("Animated or changed console/headphones; inspect manually")
    for o in cups:
        if min(abs(o.location.x-x) for x in (-2.145,-1.975,1.975,2.145))>.005 or abs(o.location.y+.94)>.005:
            raise ValueError("Headphone position changed")
    return controls,cups


def flat(name,label,x,y,size,material,z=TOP+.008):
    # Operators sit at +Y, facing -Y. Text baseline points toward -X.
    return ns.text(name,label,(x,y,z),size,material,(0,0,math.pi))


def apply(scene):
    bpy.context.view_layer.update()
    controls,cups=preflight(scene)
    tape_originals=tape_detail.preflight(scene)
    before=snapshot(scene)
    count=len(scene.objects)
    ns.collection(COLLECTION)
    chassis=ns.material("Operator / satin graphite",(.026,.029,.031),.53,.24)
    black=ns.material("Operator / molded black polymer",(.012,.014,.015),.68)
    metal=ns.material("Operator / brushed nickel",(.19,.22,.23),.38,.76)
    printmat=ns.material("Operator / warm silkscreen",(.59,.57,.48),.83)
    inset=ns.material("Operator / recessed tracks",(.007,.009,.010),.83)
    rubber=ns.material("Operator / ear cushion leather",(.032,.026,.022),.72)
    foam=ns.material("Operator / earcup acoustic textile",(.035,.036,.034),.95,grain=True)
    red=ns.material("Operator / muted red cap",(.26,.027,.014),.48)
    ivory=ns.material("Operator / cream cap",(.65,.60,.49),.48)
    amber=ns.material("Operator / amber indicator",(.8,.30,.035),.46,emission=.65)
    green=ns.material("Operator / low green LED",(.11,.50,.19),.45,emission=.45)
    for o in controls:
        o.hide_render=True
        o.hide_set(True)

    # Actual faceplate sits on original chassis; no larger furniture footprint.
    ns.box("Console machined operator faceplate",(0,CENTER_Y,TOP+.003),(.802,.642,.006),chassis,.003)
    ticks=[];separators=[];inactive=[];active=[];warning=[]
    for i,s in enumerate(strips()):
        x=s.x
        if i:
            separators.append(((x-.039,-.716,TOP+.007),(.001,.575,.001)))
        flat("Channel legend",s.label,x,-.411,.014,printmat)
        flat("Channel number",str(i+1) if not s.master else "MAIN",x,-.443,.009,printmat)
        # Fader lies nearest operator; EQ/gain above it toward rear patch panel.
        ns.box("Fader track recess",(x,-.535,TOP+.007),(.008,.148,.003),inset,.001)
        ns.box("Fader grip",(x,s.fader_y,TOP+.017),(.038,.026,.018),ivory if s.master else black,.003)
        ns.box("Fader grip index",(x,s.fader_y,TOP+.0265),(.029,.002,.001),metal,0)
        for j in range(9):
            ticks.append(((x+.014,-.605+j*.017,TOP+.007),(.008 if j%2==0 else .004,.001,.001)))
        for j,y in enumerate((-.68,-.748,-.816)):
            ns.cyl("Rotary control collar",(x,y,TOP+.010),.019,.008,metal)
            knob=ns.cyl("Rotary knob",(x,y,TOP+.023),.016,.021,black)
            ns.box("Knob position index",(x,y+.007,TOP+.034),(.002,.012,.001),printmat,0)
            flat("Rotary control legend",("TRIM","MID","HI")[j],x,y+.026,.009,printmat)
        ns.box("Channel mute key",(x,-.642,TOP+.013),(.025,.018,.012),red if i==7 else black,.003)
        # Physical segmented level meter strip, static scenic indications only.
        ns.box("Meter window",(x,-.925,TOP+.008),(.034,.11,.004),inset,.003)
        for j in range(9):
            cell=((x,-.968+j*.010,TOP+.011),(.024,.006,.002))
            if j<3+i%4 and i!=7:
                (warning if j>=5 else active).append(cell)
            else:inactive.append(cell)
    boxes("Console calibration ticks",ticks,printmat)
    boxes("Console channel separators",separators,metal)
    boxes("Console unlit meter cells",inactive,black)
    boxes("Console green meter cells",active,green)
    boxes("Console amber meter cells",warning,amber)
    flat("Console model legend","NIGHT SIGNAL  /  8 CHANNEL PROGRAM MIXER",0,-1.018,.012,printmat)
    # Realistic rear connection panel, facing wide camera, not fictitious screen.
    ns.box("Mixer rear connector plate",(0,-1.044,1.035),(.77,.008,.065),metal,.003)
    for i,x in enumerate(connector_centers()):
        z=1.036
        ns.cyl("Patch socket recess",(x,-1.050,z),.014,.008,inset,(0,1,0))
        ring("Patch socket nickel collar",(x,-1.055,z),(0,1,0),.012,.0015,black)
        for dx,dz in ((-.005,.003),(.005,.003),(0,-.005)):
            ns.cyl("Patch socket contact",(x+dx,-1.056,z+dz),.0017,.003,metal,(0,1,0))
        ns.text("Patch legend",str(i+1) if i<8 else "OUT",(x,-1.050,z-.023),.009,black)
    for x in (-.374,.374):
        ns.cyl("Rear panel mounting screw",(x,-1.051,1.035),.004,.004,black,(0,1,0))
    ns.text("Rear console manufacturer legend","NIGHT SIGNAL  /  PROGRAM AUDIO",(0,-1.051,1.06),.012,black)

    # Preserve original band, add pads and yokes to the original cup locations.
    for o in cups:
        x,y,z=o.location
        center=-2.06 if x<0 else 2.06
        inward=1 if x<center else -1
        # Pads sit against the original inner cup face; torus leaves acoustic opening.
        pad_x=x+inward*.038
        ring("Headphone soft circumaural cushion",(pad_x,y,z),(1,0,0),.046,.012,rubber)
        ns.cyl("Headphone driver fabric",(x+inward*.031,y,z),.037,.003,foam,(1,0,0))
        outer=x-inward*.030
        ns.cyl("Headphone brushed outer badge",(outer,y,z),.035,.004,metal,(1,0,0))
        ns.cyl("Headphone yoke pivot",(outer-inward*.004,y,z+.036),.011,.009,black,(1,0,0))
        ns.cable("Headphone metal yoke",[(outer,y-.043,z-.016),(outer,y-.052,z+.025),
                 (outer,y,z+.061),(outer,y+.052,z+.025),(outer,y+.043,z-.016)],.0035,metal)
    tape_report=tape_detail.apply(tape_originals)
    bpy.context.view_layer.update()
    if before!=snapshot(scene):
        raise RuntimeError("Protected camera/host/timeline state changed")
    scene["operator_detail_version"]=1
    scene["environment_review"]="Native visual acceptance pending"
    return {"schema":1,"objects_before":count,"objects_after":len(scene.objects),
            "protected_state_unchanged":True,"channels":10,"rear_connectors":9,
            "headphone_cups":4,"meters":"static scenic props; not live telemetry","tape_detail":tape_report}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--report",type=Path)
    a=p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.data.filepath or a.output.exists() or a.output.resolve()==Path(bpy.data.filepath).resolve():
        raise ValueError("Open existing studio and choose a new output")
    if a.report and (a.report.exists() or a.report.resolve()==a.output.resolve()):
        raise FileExistsError(a.report)
    report=apply(bpy.context.scene)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(a.output.resolve()))
    if a.report:
        a.report.parent.mkdir(parents=True,exist_ok=True)
        with a.report.open("x",encoding="utf-8") as f:json.dump(report,f,indent=2)
    print(json.dumps(report))


if __name__=="__main__":
    main()
