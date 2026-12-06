import io, os, sys, tempfile, contextlib
from pathlib import Path
sys.path.insert(0, os.path.dirname(__file__))
import bigfinder as bf

with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    inst = t / "curseforge/minecraft/Instances"
    (inst / "BigPack/mods").mkdir(parents=True)
    (inst / "BigPack/mods/a.jar").write_bytes(b"x" * 3_000_000)
    (inst / "TinyPack").mkdir()
    (inst / "TinyPack/b.jar").write_bytes(b"x" * 10)
    (t / "Videos").mkdir()
    (t / "Videos/clip.mp4").write_bytes(b"x" * 2_000_000)
    (t / "curseforge/Terraria/p").mkdir(parents=True)
    (t / "curseforge/Terraria/p/m.tmod").write_bytes(b"x" * 1_500_000)
    bf.KNOWN = [("CurseForge modpacks", inst), ("CurseForge (other games)", t / "curseforge")]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        bf.main(["--min-mb", "1", str(t)])
    o = out.getvalue()
    print(o)
    assert "BigPack" in o and "TinyPack" not in o
    assert "Terraria" in o and "curseforge/minecraft " not in o  # parent of a known spot not double-counted
    assert "clip.mp4" in o and "a.jar" not in o  # launcher files not double-listed
    assert (inst / "BigPack/mods/a.jar").exists()  # read-only
print("OK")
