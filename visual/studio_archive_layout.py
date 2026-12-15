"""Meter-scale transport and cable geometry, independent of Blender."""
import math

REEL_CENTERS=(.93,1.07)
REEL_Z=1.16
REEL_RADIUS=.060
FACE_Y=2.278
GUIDES=((.915,1.081),(1.085,1.081))
HEAD_Z=1.070

def reel_faces(cx,cy,cz,*,outer=.059,inner=.047,segments=48):
    """Annular flange, with a real open center (no opaque disc)."""
    if not 0<inner<outer or segments<12:raise ValueError("Invalid reel dimensions")
    verts=[(cx+r*math.cos(i*math.tau/segments),cy,cz+r*math.sin(i*math.tau/segments))
           for r in (outer,inner) for i in range(segments)]
    faces=[(i,(i+1)%segments,segments+(i+1)%segments,segments+i) for i in range(segments)]
    return verts,faces

def tape_route():
    # Tape exits at the lower outer pack, passes the two guide rollers and head.
    return ((.93-.038,1.16-.020),(.902,1.086),
            (.915,1.074),(.963,HEAD_Z),(1.037,HEAD_Z),
            (1.085,1.074),(1.098,1.086),(1.07+.038,1.16-.020))

def patch_route(x,index):
    # Rear panel is camera-facing; cable crosses the narrow desk lip then
    # turns around its front edge and follows the fascia surface.
    y=-1.265-.004*index
    return ((x,-1.096,1.036),(x,-1.13,1.016),
            (x,-1.19,1.004),(x,y,1.002),(x,y-.007,.974),
            (x,y-.007,.919),(x,y-.007,.863),
            (x+.045,y-.007,.838),(x+.14,y-.007,.838))

def validate():
    if REEL_CENTERS[1]-REEL_CENTERS[0]<=2*REEL_RADIUS:
        raise ValueError("Reel overlap")
    if not all(.85<x<1.15 and .985<z<1.275 for x,z in tape_route()):
        raise ValueError("Tape leaves recorder face")
    for i,x in enumerate((-.312,-.234,.312)):
        points=patch_route(x,i)
        if any(abs(px)>.5 or py> -1.09 or not .82<pz<1.05 for px,py,pz in points):
            raise ValueError("Cable leaves designated routing corridor")
