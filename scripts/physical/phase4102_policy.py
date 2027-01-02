"""Pure, deterministic geometry/partition helpers (DBU integers)."""
from statistics import median_low
from math import ceil


def distance(a, b):
    return abs(a[0]-b[0])+abs(a[1]-b[1])


def centroid(points):
    if not points:
        raise ValueError("empty point group")
    return tuple(int(median_low([p[i] for p in points])) for i in (0, 1))


def balanced_groups(items, position, key, limit=8):
    """Spatially split into equally-sized groups of <= limit. Stable ordering."""
    if limit < 2 or not items:
        raise ValueError("invalid fanout split")
    points = [position(it) for it in items]
    axis = max(range(2), key=lambda i: max(p[i] for p in points)-min(p[i] for p in points))
    ordered = sorted(items, key=lambda it: (position(it)[axis], position(it)[1-axis], key(it)))
    k = ceil(len(items)/limit)
    q, r = divmod(len(items), k)
    groups, offset = [], 0
    for g in range(k):
        size = q+(g < r)
        groups.append(ordered[offset:offset+size])
        offset += size
    assert offset == len(items) and all(0 < len(g) <= limit for g in groups)
    return groups


def signal_move(items, position, key, driver, limit=8):
    """One extra noninverting buffer; reserve a driver load for its A pin.
    For 8/9 overloaded loads, move the more distant half, including diodes
    when physically nearby. Larger nets are deliberately not hand-edited.
    """
    n = len(items)
    if not limit <= n <= 2*limit-1:
        raise ValueError("not a small bounded fanout case")
    groups = balanced_groups(items, position, key, limit=(n+1)//2)
    if len(groups) != 2:
        raise ValueError("expected 2 groups")
    groups.sort(key=lambda g: (distance(centroid([position(i) for i in g]),driver),
                               tuple(key(i) for i in g)))
    keep,moved = groups
    if len(keep)+1>limit and len(moved)+1<=limit:
        keep,moved=moved,keep
    if len(keep)+1 > limit or len(moved)>limit:
        raise ValueError("fanout not reduced")
    return keep, moved


def macro_output_seed(rect, pin_rect, core, width, height, halo=10000, margin=6000):
    """SRAM signal pins are on the north face after FS. Seed just above
    the macro halo, not on an obstruction or a power line. Legalizer
    snaps to sites and resolves overlaps; do not FIX a standard cell.
    """
    x1,y1,x2,y2=rect; px,py,qx,qy=pin_rect
    a,b,c,d=core
    if not (x1 <= px < qx <= x2 and y2-1000 <= py < qy <= y2):
        raise ValueError("unexpected SRAM output pin geometry")
    x=max(a,min((px+qx)//2-width//2,c-width))
    y=max(b,y2+halo+margin)
    if y+height>d or x+width>c:
        raise ValueError("no space above SRAM face")
    return x,y


def clamp_seed(point, core, width, height):
    a,b,c,d=core
    if width>c-a or height>d-b:
        raise ValueError("buffer larger than core")
    return max(a,min(point[0],c-width)),max(b,min(point[1],d-height))
