"""Small, grounded details for the existing mixer and archive shelf."""
import math

import bpy
from mathutils import Vector

import build_night_signal as ns
from refine_control_room import stem
from studio_tape_layout import patch_routes,tape_mesh,carton_centers,TAPE_Y,validate


def preflight(scene):
    validate()
    archive=bpy.data.collections.get("04 Paranormal archive")
    rec=scene.objects.get("Reel recorder")
    if not archive or not rec or rec.type!="MESH" or rec.parent or rec.animation_data:
        raise ValueError("Original reel recorder missing or changed")
    if ((rec.location-Vector((1,2.4,1.13))).length>.005
            or (rec.dimensions-Vector((.30,.24,.29))).length>.005
            or any(abs(v)>1e-5 for v in rec.rotation_euler)):
        raise ValueError("Recorder geometry changed; inspect manually")
    originals=[o for o in archive.objects if stem(o) in ("Tape reel","Tape hub")]
    if (len(originals)!=4 or any(o.parent or o.animation_data for o in originals)
            or any(sum(stem(o)==name for o in originals)!=2 for name in ("Tape reel","Tape hub"))):
        raise ValueError("Original reel assembly changed")
    racks=[o for o in scene.objects if stem(o)=="Equipment rack" and o.location.x<0]
    if len(racks)!=1 or racks[0].parent or racks[0].animation_data or (racks[0].location-Vector((-2.57,2.36,.69))).length>.005 or (racks[0].dimensions-Vector((.69,.69,1.38))).length>.005 or any(abs(v)>1e-5 for v in racks[0].rotation_euler):
        raise ValueError("Archive rack changed; inspect manually")
    return originals


def flange(name,x,y,z,material):
    # Open annular rim plus hub and five physical spokes, not solid disks.
    n=48
    verts=[];faces=[]
    for dy in (-.0015,.0015):
        for r in (.051,.059):
            verts.extend((x+r*math.cos(i*math.tau/n),y+dy,z+r*math.sin(i*math.tau/n))
                         for i in range(n))
    for i in range(n):
        j=(i+1)%n
        faces.extend(((i,j,n+j,n+i),(2*n+i,3*n+i,3*n+j,2*n+j),
                      (i,2*n+i,2*n+j,j),(n+i,n+j,3*n+j,3*n+i)))
    mesh=bpy.data.meshes.new(name);mesh.from_pydata(verts,[],faces);mesh.update()
    ns.place(bpy.data.objects.new(name,mesh),name,material)
    for i in range(5):
        angle=i*math.tau/5+.22
        radius=.034
        o=ns.box("Reel flange spoke",(x+radius*math.sin(angle),y,z+radius*math.cos(angle)),
                 (.009,.003,.039),material,.0015)
        o.rotation_euler.y=angle


def apply(originals):
    metal=ns.material("Tape / satin aluminum",(.23,.25,.26),.39,.75)
    dark=ns.material("Tape / graphite deck",(.027,.030,.032),.48,.22)
    tape=ns.material("Tape / oxide brown",(.10,.044,.022),.54)
    pale=ns.material("Tape / warm legend",(.63,.57,.46),.8)
    rubber=ns.material("Tape / cable and roller rubber",(.015,.017,.018),.77)
    red=ns.material("Tape / record cap",(.33,.035,.018),.53)
    for o in originals:
        o.hide_render=True;o.hide_set(True)
    ns.box("Recorder metal faceplate",(1,2.276,1.13),(.285,.008,.272),dark,.003)
    for i,x in enumerate((.93,1.07)):
        z=1.16
        # Rear and front flanges, unequal winding diameter and central hub.
        flange("Reel rear flange",x,2.263,z,metal)
        ns.cyl("Tape winding pack",(x,2.248,z),(.044,.028)[i],.023,tape,(0,1,0))
        flange("Reel front flange",x,2.233,z,metal)
        ns.cyl("Reel spindle hub",(x,2.230,z),.015,.010,dark,(0,1,0))
        ns.cyl("Reel spindle cap",(x,2.223,z),.006,.006,metal,(0,1,0))
    # Narrow flat ribbon, not a round cord. The stylized route is stationary.
    verts,faces=tape_mesh()
    mesh=bpy.data.meshes.new("Tape path ribbon")
    mesh.from_pydata(verts,[],faces)
    mesh.update()
    obj=ns.place(bpy.data.objects.new("Tape path ribbon",mesh),"Tape path ribbon",tape)
    mod=obj.modifiers.new("Tape backing thickness","SOLIDIFY");mod.thickness=.00015
    for x in (.945,1.055):
        ns.cyl("Tape guide roller",(x,TAPE_Y,1.071),.007,.016,metal,(0,1,0))
    ns.box("Tape head shield",(1,2.263,1.069),(.044,.022,.021),metal,.003)
    for i,(label,x) in enumerate(zip(("STOP","PLAY","REW","REC"),(.94,.98,1.02,1.06))):
        ns.box("Transport key",(x,2.268,1.023),(.029,.013,.018),red if i==3 else metal,.002)
        ns.text("Transport legend",label,(x,2.260,1.008),.008,pale)
    ns.text("Deck model plate","NS / ARCHIVE TAPE",(1,2.269,1.258),.011,pale)
    # Short patch cords exit the rear-facing mixer panel then follow desk edge.
    # Discrete strain reliefs and clips make the route deliberate; no floor trip hazard.
    for route in patch_routes():
        x=route[0][0]
        ns.cyl("Patch plug shell",(x,-1.071,1.036),.012,.030,metal,(0,1,0))
        ns.cyl("Patch plug strain relief",(x,-1.094,1.036),.008,.016,rubber,(0,1,0))
        ns.cable("Secured console patch lead",route[1:],.0038,rubber)
        for z in (.958,.860):
            ns.box("Desk edge cable clip",(x,-1.275,z),(.016,.008,.010),dark,.0015)
        # Keep the cable terminus visibly captive at a covered cable-entry block.
        ns.box("Desk patch cable entry",(x,-1.273,.823),(.024,.014,.018),dark,.002)
    cardboard=ns.material("Tape / aged cardboard",(.43,.32,.20),.9)
    label_stock=ns.material("Tape / faded label stock",(.58,.49,.34),.85)
    ink=ns.material("Tape / faded type",(.026,.029,.025),.86)
    for i,(x,y,z) in enumerate(carton_centers()):
        ns.box("Archive tape carton",(x,y,z),(.205,.202,.025),cardboard,.003)
        ns.box("Tape carton spine label",(x,y-.102,z),(.18,.002,.018),label_stock,.001)
        ns.text("Tape carton catalog",("FIELD AUDIO","SIGNAL LOG","NIGHT ARCHIVE")[i]+
                " / "+str(i+1).zfill(2),(x,y-.104,z),.009,ink)
        ns.box("Tape carton top index",(x,y+.033,z+.013),(.145,.044,.001),label_stock,0)
        ns.text("Tape carton accession","NS / "+str(i+1).zfill(2),(x,y+.033,z+.014),.013,ink,(0,0,0))
    return {"reels":2,"patch_leads":3,"archive_cartons":3,"tape_transport":"static scenic prop"}
