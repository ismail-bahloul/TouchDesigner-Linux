"""Execute DAT embedded in a disposable project. Runs in TouchDesigner."""

import json
import os
import sys
import time
from pathlib import Path

folder = Path(project.folder)
checks = []
suite = None


def record(name, status, detail):
    checks.append(dict(name=name, status=status, detail=str(detail)))


def color(node):
    node.par.colorr, node.par.colorg, node.par.colorb = 0, 1, 0


def constant(area):
    node = area.create(constantTOP)
    color(node)
    return node


def text(area):
    node = area.create(textTOP)
    node.par.text = "TouchDesigner"
    return node


def web(area, shared=False):
    page = folder / "test.html"
    page.write_text('<body style="background:#00ff00"></body>', encoding="utf-8")
    node = area.create(webrenderTOP)
    node.par.url = page.as_uri()
    if hasattr(node.par, "sharedtexture"):
        node.par.sharedtexture = shared
    elif shared:
        raise NotImplementedError("This build has no Shared Texture parameter")
    node.par.active = True
    return node


def engine(area, deadline):
    source = area.create(baseCOMP)
    node = source.create(constantTOP)
    color(node)
    source.create(outTOP).inputConnectors[0].connect(node)
    path = str(folder / "color.tox")
    source.save(path)
    component = area.create(engineCOMP)
    component.par.file = path
    while not component.outputConnectors:
        if time.monotonic() >= deadline:
            raise TimeoutError(component.errors() or "Engine did not expose a TOP output")
        yield
    target = area.create(nullTOP)
    target.inputConnectors[0].connect(component.outputConnectors[0])
    return target


def verify(setup):
    area = op("/project1").create(baseCOMP)
    timeout = {constant: 5, text: 5, engine: 50}.get(setup, 25)
    deadline = time.monotonic() + timeout
    if setup == engine:
        node = yield from engine(area, deadline)
    else:
        node = setup(area)
    observed = "No output"
    while time.monotonic() < deadline:
        yield
        node.cook(force=True)
        if node.errors():
            observed = node.errors()
            continue
        pixels = node.numpyArray(delayed=False)
        if pixels is None:
            continue
        if setup == text:
            if pixels[..., :3].std() > 0.01:
                return "Text produced visible contrast"
            observed = "No visible contrast"
        else:
            h, w = pixels.shape[:2]
            rgb = pixels[h // 2, w // 2, :3]
            if max(abs(rgb - [0, 1, 0])) < 0.05:
                return "Green center pixel"
            observed = "Unexpected center RGB " + str(rgb)
    raise TimeoutError(area.errors(recurse=True) or observed)


def run_checks():
    record("Python", "pass", sys.version.split()[0])
    tests = [("Constant TOP", constant), ("Text TOP", text)]
    if (folder / "full").exists():
        tests.extend([
            ("Web Render TOP", web),
            ("Web Render shared texture", lambda area: web(area, shared=True)),
            ("Engine COMP", engine),
        ])
    for name, setup in tests:
        try:
            detail = yield from verify(setup)
            record(name, "pass", detail)
        except NotImplementedError as exc:
            record(name, "skip", exc)
        except Exception as exc:
            record(name, "fail", str(exc))
    report = dict(build=str(app.build), version=str(app.version), checks=checks)
    temp = folder / "report.tmp"
    temp.write_text(json.dumps(report), encoding="utf-8")
    os.replace(temp, folder / "report.json")
    project.quit(force=True)


def onFrameStart(frame):
    global suite
    if suite is None:
        suite = run_checks()
    next(suite, None)
