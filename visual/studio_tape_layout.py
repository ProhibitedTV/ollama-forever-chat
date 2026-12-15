"""Meter-scale scenic patch routing and compact two-reel tape transport."""
import math

TAPE_WIDTH=.00635
TAPE_Y=2.248

# Existing mixer rear panel is visible to the audience; cables descend
# near its front-facing edge, below the desk, never across the faders.
def patch_routes():
    return tuple(((x,-1.057,1.036),(x,-1.100,1.036),
                  (x,-1.155,1.012),(x,-1.233,1.005),
                  (x,-1.275,.963),(x,-1.275,.886),
                  (x,-1.275,.852),(x,-1.275,.825))
                 for x in (-.312,-.234,.312))

def tape_route():
    # Coordinates on recorder front, below the two reel hubs.
    return ((.93-.025,TAPE_Y,1.16-math.sqrt(.044**2-.025**2)),
            (.945,TAPE_Y,1.064),(.982,TAPE_Y,1.068),(1.018,TAPE_Y,1.068),
            (1.055,TAPE_Y,1.064),
            (1.07+.017,TAPE_Y,1.16-math.sqrt(.028**2-.017**2)))


def tape_mesh():
    points=tape_route()
    verts=[(x,y+dy,z) for x,y,z in points for dy in (-TAPE_WIDTH/2,TAPE_WIDTH/2)]
    faces=[(2*i,2*i+1,2*i+3,2*i+2) for i in range(len(points)-1)]
    return verts,faces


def carton_centers():
    return tuple((-2.57+.012*(i%2),2.39+.006*i,1.38+.013+i*.026)
                 for i in range(3))

def validate():
    for route in patch_routes():
        if any(y> -1.05 or z<.80 or z>1.05 for _,y,z in route):
            raise ValueError("Patch route intersects operator surface")
        if any(b[1]>a[1]+1e-8 for a,b in zip(route,route[1:])):
            raise ValueError("Patch route doubles back")
    for x,y,z in carton_centers():
        if abs(x+2.57)+.103>.345 or abs(y-2.36)+.101>.345 or z-.0125<1.38:
            raise ValueError("Tape carton exceeds rack surface")
    if any(not .85<x<1.15 or not .985<z<1.275 for x,_,z in tape_route()):
        raise ValueError("Tape leaves recorder face")
