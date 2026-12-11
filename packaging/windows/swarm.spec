# onedir build, so agents calling swarm.exe hundreds of times skip the onefile unpack
from pathlib import Path

from PIL import Image

repo = Path(SPECPATH).parents[1]
icon = repo / "build" / "swarm.ico"
# pillow skips ico sizes above the source, and inno wants 256 too
with Image.open(repo / "badges" / "clanker-default-72.png") as im:
    im.resize((256, 256), Image.LANCZOS).save(icon, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 256)])
a = Analysis([str(repo / "build" / "swarm.py")], pathex=[str(repo)], hiddenimports=["chat"],
             datas=[(str(repo / "badges"), "badges")])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="swarm", console=True, icon=str(icon))
coll = COLLECT(exe, a.binaries, a.datas, name="swarm")
