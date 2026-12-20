"""End-to-end with bpy/Blender and FFmpeg. No remote or paid resources."""

import json
import shutil
import subprocess as sp
import sys
import tempfile
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "skills"
P = ROOT / "industrial-3d-pipeline/scripts/pipeline.py"
C = ROOT / "consumer-3d-orders/scripts/desk.py"


def call(script, *args, ok=True):
    p = sp.run(
        [sys.executable, str(script), *map(str, args)], text=True, capture_output=True
    )
    assert (p.returncode == 0) == ok, (args, p.stdout[-260:], p.stderr[-1500:])
    return p


def check(project):
    (package,) = (project / "delivery").glob("*/*.zip")
    call(P, "verify", package)
    with zipfile.ZipFile(package) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert not any(
            n.endswith((".xlsx", "brief.json", ".log")) for n in z.namelist()
        )
        assert not any(
            s in json.dumps(manifest) for s in ["PRIVATE-CODE", "@gmail", "/Users/"]
        )
    return manifest, package


with tempfile.TemporaryDirectory() as d:
    temp = Path(d)
    original = temp / "model"
    call(P, "showcase", original, "--formats", "glb", "blend")
    call(P, "audit", original)
    call(P, "pack", original)
    m, p = check(original)
    log = original / "CHANGELOG.md"
    log_before = log.read_bytes()
    entry = [
        "journal",
        original,
        "--change",
        "首件 | 试开",
        "--pending",
        "终端",
        "--rollback",
        "首版",
    ]
    loose = p.parent / "files/model.glb"
    correct_model = loose.read_bytes()
    loose.write_bytes(b"incomplete")
    call(P, *entry, ok=False)
    assert log.read_bytes() == log_before
    loose.write_bytes(correct_model)
    call(P, *entry)
    saved_log = log.read_bytes()
    assert saved_log != log_before and saved_log.count(b"<!-- release ") == 1
    call(P, *entry)
    call(P, *entry[:-1], "不一致", ok=False)
    assert log.read_bytes() == saved_log
    assert (
        m["checks"]["model.glb"]["animations"] == 1
        and m["checks"]["model.glb"]["mesh_objects"] >= 30
    )
    tampered = temp / "no-checks.zip"
    with zipfile.ZipFile(p) as z, zipfile.ZipFile(tampered, "x") as bad:
        for name in z.namelist():
            if name == "manifest.json":
                no_checks = dict(m, schema="delivery-v1")
                del no_checks["checks"]
                bad.writestr(name, json.dumps(no_checks))
            else:
                bad.writestr(name, z.read(name))
    call(P, "verify", tampered, ok=False)
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("../extra.txt", "out")
    call(P, "verify", p, ok=False)
    call(P, "pack", original, ok=False)
    # Regression for Blender scenes expressed in millimetres: raw STL
    # coordinates use mm, while glTF world-space coordinates use metres.
    sys.path.insert(0, str(P.parent))
    from core import blender

    print_src = temp / "tag.blend"
    blender("keepsake.py", str(print_src), temp / "tag.log")
    tag = temp / "printed"
    tag_args = [
        "order",
        tag,
        "--source",
        print_src,
        "--formats",
        "stl",
        "glb",
        "obj",
        "fbx",
        "blend",
        "--collection",
        "Print",
    ]
    call(P, *tag_args, ok=False)
    call(P, *tag_args, "--geometry-only")
    call(P, "pack", tag)
    tag_info, _ = check(tag)
    tag_glb = tag_info["checks"]["model.glb"]
    tag_stl = tag_info["checks"]["model.stl"]
    assert tag_glb["world_bounds_checked"] and tag_stl["shells"] == 1
    assert tag_stl["dimensions_mm"] == [83.0, 36.0, 6.52]
    verified = call(
        P.parent / "stl_probe.py",
        next(tag.glob("delivery/*/files/model.stl")),
        "--roadster",
    )
    diagnostic = json.loads(verified.stdout)
    assert not diagnostic["review_required"]
    assert diagnostic["mesh"]["bottom_plane_area"] > 2500
    assert diagnostic["base_thickness"]["thickness"] == 4
    assert all(
        abs(mm - 1000 * m) < 0.001
        for mm, m in zip(tag_stl["dimensions_mm"], tag_glb["dimensions_m"])
    )
    for fmt in ("obj", "fbx"):
        static = tag_info["checks"]["model." + fmt]
        assert static["geometry_only"] and static["triangles"] == tag_stl["triangles"]
        assert all(
            abs(mm - 1000 * m) < 0.001
            for mm, m in zip(tag_stl["dimensions_mm"], static["dimensions_m"])
        )
    with zipfile.ZipFile(next(tag.glob("delivery/*/*.zip"))) as check_tag:
        for name in check_tag.namelist():
            assert str(temp.resolve()).encode() not in check_tag.read(name), name
    # Front aperture and rear pocket must survive STL conversion. The
    # illustration and the second display copy must not leak into export.
    card_src = temp / "card.blend"
    blender("photo_frame.py", str(card_src), temp / "card.log")
    card = temp / "card"
    call(
        P,
        "order",
        card,
        "--source",
        card_src,
        "--formats",
        "stl",
        "glb",
        "--collection",
        "Print",
    )
    call(P, "pack", card)
    frame_order, _ = check(card)
    assert frame_order["checks"]["model.glb"]["mesh_objects"] == 1
    probe = call(
        P.parent / "stl_probe.py", next(card.glob("delivery/*/files/model.stl"))
    )
    measured = json.loads(probe.stdout)
    assert not measured["review_required"]
    for i, expected in [(1, [59.0, 84.0]), (4, [63.6, 88.6])]:
        section = measured["horizontal_sections"][i]
        (hole,) = section["hole_loop_indices"]
        box = section["loop_measurements"][hole]["bbox"]
        assert [round(b - a, 3) for a, b in zip(box["min"], box["max"])] == expected
    model_only = temp / "modelonly"
    call(P, "order", model_only, "--source", print_src, "--formats", "mp4", "blend")
    o = json.loads((model_only / "order.json").read_text())
    o.update(deliver=[{"format": "blend"}])
    (model_only / "order.json").write_text(json.dumps(o))
    call(P, "pack", model_only)
    check(model_only)
    src = original / "source/model.blend"
    cases = temp / "business"
    call(C, "import", cases, C.parents[1] / "templates/example.json")
    c = cases / "DEMO-001"
    job = temp / "production"
    args = [
        "handoff",
        c,
        job,
        "--source",
        src,
        "--collection",
        "Product",
        "--preset",
        "test",
        "--size",
        "240",
        "136",
    ]
    call(C, *args, ok=False)
    for status in ["quoted", "funded"]:
        call(C, "record", c, status, "--proof", "PRIVATE-CODE", "--amount", "50")
    call(C, *args)
    assert not any(
        b"PRIVATE-CODE" in f.read_bytes() for f in job.rglob("*") if f.is_file()
    )
    call(P, "pilot", job)
    call(P, "pack", job)
    m, _ = check(job)
    assert {x["path"] for x in m["files"]} == {"poster.png", "model.glb"}
    rejected = temp / "native"
    call(
        P,
        "order",
        rejected,
        "--source",
        src,
        "--formats",
        "rvt",
        "glb",
        "--collection",
        "Product",
    )
    assert "外部软件" in call(P, "pack", rejected, ok=False).stderr and not list(
        (rejected / "delivery").iterdir()
    )
    a = temp / "one"
    b = temp / "two"
    audio = temp / "voice.wav"
    with wave.open(str(audio), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        wav.writeframes(b"\0\0" * 2000)
    call(
        P,
        "order",
        a,
        "--source",
        src,
        "--id",
        "SAMPLE",
        "--audio",
        audio,
        "--formats",
        "mp4",
        "exr",
        "--frames",
        "7",
        "12",
        "--size",
        "160",
        "90",
        "--preset",
        "test",
    )
    shutil.copytree(a, b)
    call(P, "run", a, "--node", "A", "--shard", "1/2", "--workers", "2", "--chunk", "2")
    call(P, "run", b, "--node", "B", "--shard", "2/2", "--chunk", "3")
    call(P, "status", a, ok=False)
    call(P, "pack", a, ok=False)
    frame = next(b.glob("renders/*/*.exr"))
    saved = frame.read_bytes()
    frame.write_bytes(b"broken")
    call(P, "collect", a, "--from-dir", b, ok=False)
    frame.write_bytes(saved)
    meta = frame.with_suffix(".json")
    correct = json.loads(meta.read_text())
    meta.write_text(json.dumps({k: v for k, v in correct.items() if k != "namespace"}))
    assert "损坏" in call(P, "status", b, ok=False).stdout
    call(P, "collect", a, "--from-dir", b, ok=False)
    for key in ("namespace", "version"):
        meta.write_text(json.dumps(dict(correct, **{key: "mismatched"})))
        call(P, "collect", a, "--from-dir", b, ok=False)
    meta.write_text(json.dumps(correct))
    call(P, "collect", a, "--from-dir", b)
    call(P, "status", a)
    call(P, "pack", a)
    m, p = check(a)
    shot = m["checks"]["motion.mp4"]
    assert shot["audio"] == "aac" and shot["frames"] == 6 and len(m["files"]) == 7
    assert json.loads((a / "reports/production.json").read_text())["jobs"][0][
        "nodes"
    ] == {"A": 3, "B": 3}
    print(
        "PASS: GLB animation, STL/OBJ/FBX units, tag and card sections, BLEND/PNG, source audit, private handoff, native routing, Shard A+B, EXR, MP4/AAC, archive integrity, journal"
    )
