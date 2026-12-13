# onedir build, so agents calling swarm.exe hundreds of times skip the onefile unpack
from pathlib import Path

from PIL import Image
try:
    from PyInstaller.utils.hooks import collect_submodules
    pyg_hidden = collect_submodules("pygments.lexers")
except ImportError:
    pyg_hidden = []

repo = Path(SPECPATH).parents[1]
icon = repo / "build" / "swarm.ico"
# pillow skips ico sizes above the source dimensions
with Image.open(repo / "badges" / "clanker-default-72.png") as im:
    im.resize((256, 256), Image.LANCZOS).save(icon, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 256)])
a = Analysis([str(repo / "build" / "swarm.py")], pathex=[str(repo)], hiddenimports=["chat", "update", *pyg_hidden],
             datas=[(str(repo / "badges"), "badges")])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="swarm", console=True, icon=str(icon))
coll = COLLECT(exe, a.binaries, a.datas, name="swarm")
