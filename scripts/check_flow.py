"""Every Project.* step in src/config.json loads and its helper files are beside it."""
import re, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
phys = root/'scripts'/'physical'
bad = [f.name for f in [*root.glob('phase*'), *root.glob('librelane_plugin_*.py')]
       if f.name != 'librelane_plugin_project.py']
if bad:
    sys.exit(f'flow files still in root (run scripts/fix_layout.sh): {bad}')
for f in phys.glob('*.py'):
    for mod in re.findall(r'^from (\w+) import', f.read_text(), re.M):
        if mod.startswith(('phase', 'pdn_', 'sram_')) and not (phys/f'{mod}.py').exists():
            sys.exit(f'{f.name} needs {mod}.py in scripts/physical/')
    for name in re.findall(r'HERE\s*(?:/|,)\s*"([\w.]+)"', f.read_text()):
        if not (phys/name).exists():
            sys.exit(f'{f.name} needs {name} in scripts/physical/')
try:
    import librelane.plugins                       # same discovery the GDS flow uses
    from librelane.steps import Step
except ImportError:
    print('file layout OK (librelane not installed, step loading not checked)')
    sys.exit()
steps = sorted(set(re.findall(r'Project\.\w+', (root/'src'/'config.json').read_text())))
missing = [s for s in steps if not Step.factory.get(s)]
sys.exit(f'steps not found: {missing}' if missing else print(f'{len(steps)} flow steps load'))
