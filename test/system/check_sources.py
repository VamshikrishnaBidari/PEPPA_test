"""Compare info.yaml's RTL list with src/ and with the other Makefiles."""
import re, sys
from pathlib import Path
root = Path(__file__).resolve().parents[2]
info = (root/'info.yaml').read_text().split('source_files:')[1].split('pinout:')[0]
gds = set(re.findall(r'"(.*?\.v)"', info))
have = {p.name for p in (root/'src').glob('*.v')}
print(f'GDS files: {len(gds)}   .v files in src/: {len(have)}')
print('Not in GDS flow:', *sorted(have-gds), sep='\n  ')
for mk in ['test/Makefile', 'test/irq_la/sim/top/Makefile']:
    if (root/mk).exists():
        used = set(re.findall(r'\b(\w+\.v)\b', (root/mk).read_text())) - {'sram_model.v', 'tb.v'}
        used = {u for u in used if u in have}
        if used != gds:
            print(f'WARNING {mk} differs from info.yaml: missing {sorted(gds-used)} extra {sorted(used-gds)}')
if gds-have:
    sys.exit(f'MISSING from src/: {sorted(gds-have)}')
