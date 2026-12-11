# onedir build, so agents calling swarm.exe hundreds of times skip the onefile unpack
from pathlib import Path

repo = Path(SPECPATH).parents[1]
a = Analysis([str(repo / "build" / "swarm.py")], pathex=[str(repo)], hiddenimports=["chat"],
             datas=[(str(repo / "badges"), "badges")])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="swarm", console=True)
coll = COLLECT(exe, a.binaries, a.datas, name="swarm")
