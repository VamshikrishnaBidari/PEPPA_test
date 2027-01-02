"""Local pure-Python geometry tests. Use real LEF + original stage21 DEF
if provided: python tests/test_geometry.py --lef ... --def ...
Tests do not require OpenROAD or mutate vendor files.
"""
import argparse,re,sys,unittest
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'/'physical'))
from pdn_geometry import *
CORE=(2880,3780,1721280,706860)
MAC=(3360,45360,420000,236700)
# Bounding boxes computed from uploaded stage21 DEF generated via definitions.
# via3Array cut 190x190, 1x5, pitch410, top enclosure135x50.
VIA=(-1050,-145,1050,145)
STACK=(-1050,-220,1050,220)
LEF_PATH=None
DEF_PATH=None

def local_ports():
    # Reconstruct exact measured pin rectangles if uploading PDK LEF to
    # this test. Otherwise use the recorded layout's column convention.
    if LEF_PATH:
        s=Path(LEF_PATH).read_text()
        result={}
        for pin in ('VDD!','VDDARRAY!','VSS!'):
            sec=re.search(r'^  PIN '+re.escape(pin)+r'\n(.*?)^  END '+re.escape(pin)+r'$',s,re.M|re.S)[1]
            result[pin]=[tuple(int(D(v)*1000) for v in m.split()) for m in re.findall('RECT (.*?) ;',sec)]
        return result
    x=[4260+11240*i for i in range(16)]+[194040,204340,209490,219790]+[240970+11240*i for i in range(16)]
    g=[9880+11240*i for i in range(16)]+[188890,199190,214640,224940]+[235350+11240*i for i in range(16)]
    return {'VDD!':[(a,0,a+2810,191340 if 194040<=a<=219790 else 38825) for a in x],
            'VDDARRAY!':[(a,45465,a+2810,191340) for a in x if not 194040<=a<=219790],
            'VSS!':[(a,0,a+2810,191340) for a in g]}

def transformed(mac=MAC,flip=True):
    x,y,_,_=mac;h=191340
    return {n:[(x+a,y+h-d if flip else y+b,x+c,y+h-b if flip else y+d)
               for a,b,c,d in v] for n,v in local_ports().items()}

def fixture(mac=MAC):
    grid={n:[] for n in NETS};rails={n:[] for n in NETS}
    if DEF_PATH:
        s=Path(DEF_PATH).read_text().split('SPECIALNETS 2 ;')[1].split('END SPECIALNETS')[0]
        for n in NETS:
            sec=s.split('    - '+n+' ',1)[1].split('\n    - ')[0]
            # DEF path endpoints use centerline; width perpendicular. These
            # full-height trunks were outside the original and shifted halo.
            for w,x0,y0,x1,y1 in re.findall(r'Metal4 (\d+) \+ SHAPE STRIPE \( (\d+) (\d+) \) \( (\d+) (\d+) \)',sec):
                w,x0,y0,x1,y1=map(int,(w,x0,y0,x1,y1));assert x0==x1
                grid[n].append((x0-w//2,y0,x1+w//2,y1))
    else:
        for n,x in [('VPWR',9030),('VGND',14650)]:
            while x+1050<CORE[2]:
                grid[n].append((x-1050,CORE[1]-220,x+1050,CORE[3]+220));x+=44960
    # Model recut rows after the requested placement change. The original
    # DEF lacks rows below the macro (old y=3.78um); this is not a real rerun.
    for y in range(CORE[1],CORE[3]+1,3780):
        n='VPWR' if (y//3780)%2==0 else 'VGND'
        x0=430080 if mac[1]-10000<y<mac[3]+10000 else CORE[0]
        rails[n].append((x0,y-220,CORE[2],y+220))
    return grid,rails

class TestPDN(unittest.TestCase):
    def plan(self,flip=True,dense=True):
        g,r=fixture()
        return create_plan(CORE,MAC,transformed(flip=flip),g,r,VIA,STACK,dense=dense)
    def test_both_orientations(self):
        for flip in (True,False):
            for dense in (True,False):
                p=self.plan(flip,dense)
                expected=40 if dense else 24
                for n in NETS:
                    self.assertEqual(len(p.feeds[n]),expected)
                    self.assertEqual(len(p.buses[n]),4)
                    self.assertEqual(len(p.bus_vias[n]),4*(expected//2+3))
                    self.assertTrue(all(not intersects(r,MAC) for r in p.trunks[n]+p.buses[n]))
                    # No full height M4 through macro; all local M4 shapes
                    # overlap actual boundary only by LAND (0.6um).
                    for r in p.feeds[n]:
                        self.assertTrue(r[3]==MAC[1]+LAND or r[1]==MAC[3]-LAND)
                    # Every individual face feeder is tied to crossbars.
                    for r in p.feeds[n]:
                        self.assertGreaterEqual(sum(within(shifted(VIA,*v),r) for v in p.bus_vias[n]),2)
    def test_actual_vendor_obstructions(self):
        if LEF_PATH is None:self.skipTest("pass --lef to check actual vendor obstructions")
        s=Path(LEF_PATH).read_text().split("\n  OBS\n",1)[1].split("LAYER Metal4 SPACING 0.21 ;",1)[1].split("  END",1)[0]
        obs=[tuple(int(D(v)*1000) for v in m.split()) for m in re.findall('RECT (.*?) ;',s)]
        self.assertEqual(len(obs),105)
        for flip in (True,False):
            x,y,_,_=MAC
            rr=[(x+a,y+191340-d if flip else y+b,x+c,y+191340-b if flip else y+d)
                for a,b,c,d in obs]
            p=self.plan(flip)
            for n in NETS:
                self.assertTrue(all(not intersects(a,b) for a in p.trunks[n]+p.feeds[n] for b in rr))
    def test_no_bottom_channel_abort(self):
        old=(3360,3780,420000,195120);g,r=fixture(old)
        with self.assertRaisesRegex(ValueError,'access channels'):
            create_plan(CORE,old,transformed(old),g,r,VIA,STACK)
    def test_pin_missing_abort(self):
        g,r=fixture();p=transformed();p['VDDARRAY!'].pop()
        with self.assertRaisesRegex(ValueError,'VPWR'):
            create_plan(CORE,MAC,p,g,r,VIA,STACK)
    def test_signal_overlap_abort(self):
        g,r=fixture();p=self.plan()
        with self.assertRaisesRegex(ValueError,'signal M4'):
            create_plan(CORE,MAC,transformed(),g,r,VIA,STACK,signal_m4=[p.trunks['VPWR'][0]])
    def test_no_exported_trunks_abort(self):
        g,r=fixture();g['VGND']=[]
        with self.assertRaisesRegex(ValueError,'Insufficient'):
            create_plan(CORE,MAC,transformed(),g,r,VIA,STACK)
    def test_large_via_abort(self):
        g,r=fixture()
        with self.assertRaises(ValueError):
            create_plan(CORE,MAC,transformed(),g,r,(-2000,-2000,2000,2000),STACK)
    def test_unpowered_rail_abort(self):
        g,r=fixture();r['VPWR'].append((1000,10000,2000,10440))
        with self.assertRaisesRegex(ValueError,'Unpowered'):
            create_plan(CORE,MAC,transformed(),g,r,VIA,STACK)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--lef');a.add_argument('--def',dest='def_file')
    args=a.parse_args();LEF_PATH=args.lef;DEF_PATH=args.def_file
    unittest.main(argv=[sys.argv[0]],verbosity=2)
