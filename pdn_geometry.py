"""Pure geometry planner for the 1-engine CMOS5L split-face SRAM PDN.
Coordinates are integer nm (1000 DBU/um). Rectangles are (x0,y0,x1,y1).
No PDK views are altered. Exposed BPin shapes are FULL-HEIGHT trunks only.
"""
from dataclasses import dataclass

NETS=("VPWR","VGND")
LAND=600          # legal overlap inside the designated M4 pin at each face
BUS_WIDTH=2400
BUS_MARGIN=1200  # accommodate generated 2.1um M3/M4 via array
KEEP_OUT=10000   # match macro horizontal halo for full-height trunks
SPACE=350        # conservative additional separation on M3
BUS_COUNT=2      # per net per face
TRUNKS=3         # each internal crossbar connects to >=3 exported trunks

def need(cond,msg):
    if not cond: raise ValueError(msg)

def intersects(a,b):
    return a[0]<b[2] and b[0]<a[2] and a[1]<b[3] and b[1]<a[3]

def within(a,b):
    return b[0]<=a[0]<=a[2]<=b[2] and b[1]<=a[1]<=a[3]<=b[3]

def cx(r):return (r[0]+r[2])//2
def cy(r):return (r[1]+r[3])//2
def shifted(b,x,y):return b[0]+x,b[1]+y,b[2]+x,b[3]+y
def xover(a,b):return a[0]<b[2] and b[0]<a[2]

@dataclass
class Plan:
    trunks:dict
    feeds:dict
    buses:dict
    rail_vias:dict
    bus_vias:dict

def create_plan(core,macro,ports,initial_stripes,rails,via_bbox,rail_via_bbox,
                dense=True,signal_m4=(),face_margin=3000):
    """ports maps three M4 pin names to transformed LEF rectangles.
    initial_stripes and rails are per net from pdngen. Via bboxes conservative
    on all layers, relative to origin. The original M1 rails are preserved.
    """
    mx0,my0,mx1,my1=macro
    need(mx1-mx0==416640 and my1-my0==191340,"Unexpected SRAM outline")
    need(core[3]-my1>=30000 and my0-core[1]>=30000,"No space for both PDN access channels")
    need(set(ports)=={'VDD!','VDDARRAY!','VSS!'},"Missing SRAM supply pins")
    # Access columns at the two opposite faces. Work for N and FS.
    def at_face(pinlist,upper):
        return {(r[0],r[2]):r for r in pinlist if (r[3]==my1 if upper else r[1]==my0)}
    vp=ports['VDD!']+ports['VDDARRAY!']
    lvp,hvp=at_face(vp,False),at_face(vp,True)
    lvg,hvg=at_face(ports['VSS!'],False),at_face(ports['VSS!'],True)
    need(set(lvp)==set(hvp) and len(lvp)==36,"Unexpected VPWR face columns")
    need(set(lvg)==set(hvg) and len(lvg)==36,"Unexpected VGND face columns")
    center=set((r[0],r[2]) for r in ports['VDD!'] if r[1]==my0 and r[3]==my1)
    need(len(center)==4,"Unexpected full-height VDD! column count")
    amin=min(center)[0]; amax=max(center)[1]
    left=sorted(c for c in lvp if c[1]<amin)
    right=sorted(c for c in lvp if c[0]>amax)
    need(len(left)==len(right)==16,"Unexpected array-column groups")
    # 8 columns/array and all 4 central columns. Grid-only mode still uses
    # 4 per array and all central columns. Ground gets distinct nearest pairs.
    stride=2 if dense else 4
    selected=sorted(left[::stride]+list(center)+right[::stride])
    grounds=[]
    for c in selected:
        candidates=[g for g in lvg if g not in grounds]
        g=min(candidates,key=lambda t:(abs(sum(t)-sum(c)),t[0]))
        need(abs(sum(g)-sum(c))<=13000,"No adjacent VSS column")
        grounds.append(g)
    select={'VPWR':selected,'VGND':sorted(grounds)}
    pinfaces={'VPWR':(lvp,hvp),'VGND':(lvg,hvg)}
    # Export only the original full-height trunks well outside SRAM/halo.
    trunks={n:sorted(r for r in initial_stripes[n]
              if (r[2]<=mx0-KEEP_OUT or r[0]>=mx1+KEEP_OUT)
              and r[1]<=core[1] and r[3]>=core[3]) for n in NETS}
    for n in NETS:
        need(len(trunks[n])>=TRUNKS, f"Insufficient full-height {n} tile trunks")
        need(len({(r[0],r[2]) for r in trunks[n]})==len(trunks[n]),"Duplicate original trunk")
    ylo=min(r[1] for n in NETS for r in trunks[n])
    yhi=max(r[3] for n in NETS for r in trunks[n])
    # A feeder stops 0.6 um inside its own M4 pin. It never crosses the
    # macro body nor the VDD!/VDDARRAY! split. No feeder is exported as BPin.
    feeds={n:[] for n in NETS}
    face_feeds={n:([],[]) for n in NETS}
    for n in NETS:
        for c in select[n]:
            lo=(c[0],ylo,c[1],my0+LAND)
            hi=(c[0],my1-LAND,c[1],yhi)
            need(within((c[0],my0,c[1],my0+LAND),pinfaces[n][0][c]),"Bad bottom landing")
            need(within((c[0],my1-LAND,c[1],my1),pinfaces[n][1][c]),"Bad top landing")
            face_feeds[n][0].append(lo);face_feeds[n][1].append(hi)
            feeds[n]+=[lo,hi]
    for n in NETS:
        for r in trunks[n]+feeds[n]:
            need(not any(intersects(r,s) for s in signal_m4),f"{n} intersects signal M4 pin")
        for a in trunks[n]:
            need(not intersects(a,macro),"Exported trunk crosses SRAM")
    for a in trunks['VPWR']+feeds['VPWR']:
        need(not any(intersects(a,b) for b in trunks['VGND']+feeds['VGND']),"M4 supply short")
    # Recreate the normal M1-to-M4 rail via stacks only where the full
    # footprint fits and the location is clear of the macro and its faces.
    rail_vias={n:[] for n in NETS}
    for n in NETS:
        for rail in rails[n]:
            y=cy(rail); sites=[]
            for col in trunks[n]+feeds[n]:
                x=cx(col); vb=shifted(rail_via_bbox,x,y)
                # M1 rail may be narrower in Y than upper via shapes; the
                # existing via master was generated by pdngen for this rail.
                if vb[0]<rail[0] or vb[2]>rail[2]:continue
                if not within(vb,col):continue
                if intersects(vb,macro):continue
                if mx0-face_margin<=x<=mx1+face_margin and min(abs(y-my0),abs(y-my1))<=face_margin:continue
                sites.append((x,y))
            need(sites,f"Unpowered M1 rail segment {n} {rail}")
            rail_vias[n]+=sites
        rail_vias[n]=sorted(set(rail_vias[n]))
    # Select M3 bands midway between original rail centers. All M3 straps
    # are outside the macro. Check the opposing rail-via envelopes in Y
    # globally; this is deliberately more conservative than local X tests.
    all_y=sorted({cy(r) for n in NETS for r in rails[n]})
    def bus_clear_y(y):
        a=y-BUS_WIDTH//2; b=y+BUS_WIDTH//2
        return all(b+SPACE<=ry+rail_via_bbox[1] or a-SPACE>=ry+rail_via_bbox[3] for ry in all_y)
    ys=[((a+b)//10)*5 for a,b in zip(all_y,all_y[1:]) if b>a]
    ys=[y for y in ys if bus_clear_y(y)]
    lower=sorted((y for y in ys if core[1]+5000<=y<=my0-face_margin-BUS_WIDTH//2),reverse=True)
    upper=sorted(y for y in ys if my1+face_margin+BUS_WIDTH//2<=y<=core[3]-5000)
    need(len(lower)>=BUS_COUNT*2 and len(upper)>=BUS_COUNT*2,"Insufficient safe M3 crossbar tracks")
    buses={n:[] for n in NETS};bus_vias={n:[] for n in NETS}
    for face,tracks in enumerate((lower,upper)):
        tracks=tracks[:BUS_COUNT*2]
        for i,n in enumerate(NETS):
            anchors=sorted(trunks[n],key=lambda r:abs(cx(r)-mx1))[:TRUNKS]
            attached=face_feeds[n][face]+anchors
            xs=sorted({cx(r) for r in attached})
            for y in tracks[i::2]:
                r=(min(xs)-BUS_MARGIN,y-BUS_WIDTH//2,max(xs)+BUS_MARGIN,y+BUS_WIDTH//2)
                need(not intersects(r,macro),"M3 crossbar overlaps SRAM")
                need(within(r,core),"M3 crossbar outside core")
                for col in attached:
                    x=cx(col);v=shifted(via_bbox,x,y)
                    need(within(v,col) and within(v,r),"Crossbar via does not fit landing")
                    need(not intersects(v,macro),"Crossbar via inside SRAM")
                    bus_vias[n].append((x,y))
                buses[n].append(r)
    for a in buses['VPWR']:
        for b in buses['VGND']:
            expanded=(a[0]-SPACE,a[1]-SPACE,a[2]+SPACE,a[3]+SPACE)
            need(not intersects(expanded,b),"Crossbar spacing/short")
    return Plan(trunks,feeds,buses,rail_vias,bus_vias)
