#!/usr/bin/env python3
"""The face's image steps without OpenCV: the reference answers, made by OpenCV itself on synthetic pictures.

    python -I mobile-native/tools/fas_fixture.py write    # app/src/test/resources/fas_opencv.txt (MiniFASNet input)
    python -I mobile-native/tools/fas_fixture.py quality  # app/src/test/resources/quality_opencv.txt (grey, sharpness)
    python -I mobile-native/tools/fas_fixture.py warp     # app/src/test/resources/warp_opencv.txt (face line-up, blob)
    python -I mobile-native/tools/fas_fixture.py models   # LiteRT float32 against OpenCV DNN on the same inputs

Needs numpy and opencv-python 5.0 (the app's OpenCV version); `models` also needs ai-edge-litert and the four model
files in --models (MiniFASNetV2/V1SE .onnx and _float32.tflite). Every picture is computed from its case number
(no file, no person: rule P95). The same pictures are made by FasSynthetic.kt (the JVM test and the phone's
comparison in the test build), so both sides see identical bytes. Nothing here downloads anything: the network is
switched off below, before any library is imported (a converter fetched sample pictures on 1 Dec 2026).
"""
import argparse
import hashlib
import pathlib
import re
import socket
import sys


def _no_network(*args, **kwargs):
    raise RuntimeError('this tool never uses the network (rule P95: no downloaded sample pictures)')


socket.socket.connect = socket.socket.connect_ex = _no_network
socket.create_connection = socket.getaddrinfo = _no_network

import cv2
import numpy as np

SEED = 20261201
CASES = 600
FRAMES = [(240, 320), (320, 240), (480, 640), (640, 480), (720, 1280), (1280, 720)]
SIZES = [2, 3, 7, 40, 79, 80, 81, 120, 159, 160, 161, 240, 320, 400, 641]  # resize alone: every pair (w, h)
SCALES = [2.7, 4.0]  # MiniFASNetV2, MiniFASNetV1SE
RES = pathlib.Path(__file__).resolve().parents[1] / 'app' / 'src' / 'test' / 'resources'
OUT = RES / 'fas_opencv.txt'
QUALITY = 300  # Trial.kt's quality(): pictures 160 pixels wide, 1 to 640 high
M = 0xFFFFFFFF


def mix(h):
    """lowbias32 (Chris Wellons): one 32-bit hash; works on ints and on numpy uint64 arrays alike."""
    h = h & M
    h ^= h >> 16
    h = (h * 0x7FEB352D) & M
    h ^= h >> 15
    h = (h * 0x846CA68B) & M
    h ^= h >> 16
    return h


def r(case, k):
    return int(mix(SEED + case * 0x9E3779B9 + k * 0x85EBCA6B))


def picture(seed, w, h, x0=0, y0=0, x1=None, y1=None):
    """BGR uint8 [h, w, 3] (or only its part x0..x1, y0..y1 inclusive); FasSynthetic.picture gives the same pixels."""
    y, x = np.mgrid[y0:(h - 1 if y1 is None else y1) + 1, x0:(w - 1 if x1 is None else x1) + 1].astype(np.uint64)
    mode = seed % 4
    out = np.zeros(x.shape + (3,), np.int64)
    for c in range(3):  # c: 0 = red, 1 = green, 2 = blue
        noise = mix(np.uint64(seed) + (y * np.uint64(w) + x) * np.uint64(3) + np.uint64(c)).astype(np.int64)
        ax = (seed >> (4 + 3 * c)) % 7 + 1
        ay = (seed >> (13 + 3 * c)) % 7 + 1
        grad = ((x.astype(np.int64) * ax + y.astype(np.int64) * ay + c * 85) >> 2) & 255
        if mode == 0:
            v = noise & 255
        elif mode == 1:
            v = grad
        elif mode == 2:
            b = (seed >> 22) % 5 + 1
            v = np.where(((x.astype(np.int64) >> b) + (y.astype(np.int64) >> b)) & 1 == 1, 255 - 30 * c, 10 * c)
        else:
            v = np.clip(grad + (noise & 63) - 32, 0, 255)
        out[:, :, 2 - c] = v
    return out.astype(np.uint8)


def frame_case(i):
    """The frame, the face box (x, y, w, h: multiples of 1/16, exact in float32) and the crop scale of case i."""
    fw, fh = FRAMES[r(i, 0) % len(FRAMES)]
    side = min(fw, fh)
    bw = 8 + r(i, 1) % side + (r(i, 5) % 16) / 16
    bh = bw * (0.9 + (r(i, 6) % 8) / 16)
    bx = -bw / 3 + r(i, 2) % fw + (r(i, 7) % 16) / 16
    by = -bh / 3 + r(i, 3) % fh + (r(i, 8) % 16) / 16
    box = [float(np.float32(v)) for v in (bx, by, bw, bh)]
    return fw, fh, box, SCALES[i % 2], r(i, 4)


def crop_box(sw, sh, box, scale):
    """Trial.kt's live(): the box widened by its scale, clamped; x2 and y2 inclusive. None when empty."""
    x, y = box[0], box[1]
    w, h = max(box[2], 1.0), max(box[3], 1.0)
    s = min(min((sh - 1) / h, (sw - 1) / w), scale)
    cx, cy = x + w / 2, y + h / 2
    x1 = max(0, int(cx - w * s / 2))
    y1 = max(0, int(cy - h * s / 2))
    x2 = min(sw - 1, int(cx + w * s / 2))
    y2 = min(sh - 1, int(cy + h * s / 2))
    return None if x2 <= x1 or y2 <= y1 else (x1, y1, x2, y2)


def cases():
    """(name, BGR 80x80 from OpenCV, the crop) for every case, in the fixture's order."""
    for i in range(CASES):
        fw, fh, box, scale, seed = frame_case(i)
        c = crop_box(fw, fh, box, scale)
        if c is None:
            yield f'frame {i}', None, None
            continue
        x1, y1, x2, y2 = c
        crop = picture(seed, fw, fh, x1, y1, x2, y2)
        yield f'frame {i}', cv2.resize(crop, (80, 80)), c
    for w in SIZES:
        for h in SIZES:
            yield f'size {w} {h}', cv2.resize(picture(mix(w * 1000 + h), w, h), (80, 80)), None


def write():
    lines = ['# MiniFASNet input, made by OpenCV ' + cv2.__version__ + ' (cv2.resize INTER_LINEAR to 80x80, BGR).',
             '# mobile-native/tools/fas_fixture.py write; the pictures are synthetic (FasSynthetic.kt). name, crop, sha256']
    for name, out, c in cases():
        lines.append(f"{name} {'-' if c is None else ' '.join(map(str, c))} "
                     f"{'-' if out is None else hashlib.sha256(out.tobytes()).hexdigest()}")
    save(OUT.name, lines)


def sha(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def save(name, lines):
    """Written with LF line ends on every system, as the repository keeps them."""
    (RES / name).write_bytes(('\n'.join(lines) + '\n').encode('utf-8'))
    print(f'wrote {name} ({len(lines)} lines)')


def quality_case(i):
    """Case i of the sharpness check: the picture's seed and height (its width is always 160)."""
    return r(i, 20), [1, 2, 3, 4][i] if i < 4 else 1 + r(i, 21) % 640


def quality():
    """Grey (COLOR_RGBA2GRAY), Laplacian (CV_64F, 3 x 3, reflect-101), its variance (meanStdDev) and the mean grey."""
    lines = ['# Trial.kt quality(), made by OpenCV ' + cv2.__version__ + ' on synthetic pictures 160 wide (FasSynthetic.kt).',
             '# mobile-native/tools/fas_fixture.py quality. case, height, sha256 of the grey bytes, brightness, sharpness']
    for i in range(QUALITY):
        seed, h = quality_case(i)
        rgba = cv2.cvtColor(picture(seed, 160, h), cv2.COLOR_BGR2RGBA)  # as Utils.bitmapToMat gives an opaque bitmap
        grey = cv2.cvtColor(rgba, cv2.COLOR_RGBA2GRAY)
        _, sd = cv2.meanStdDev(cv2.Laplacian(grey, cv2.CV_64F))
        lines.append(f'{i} {h} {sha(grey)} {float(cv2.mean(grey)[0])!r} {float(sd[0, 0] * sd[0, 0])!r}')
    save('quality_opencv.txt', lines)


WARPS = 300
ONE = 1 << 20  # the warp matrices are whole numbers of 1/2^20, so both sides read the same doubles


def warp_case(i):
    """Case i of the face line-up (Trial.kt arcCrop): frame size, picture seed, and the matrix [a -b tx; b a ty] * 2^20.
    The face's centre goes to the middle of 112 x 112 at 40 to 600 pixels across, turned up to 0.8 rad either way; the
    first cases are a plain copy, half-pixel shifts and a face entirely outside the frame."""
    fw, fh = FRAMES[r(i, 30) % len(FRAMES)]
    special = [(1.0, 0.0, 0.0, 0.0), (1.0, 0.0, -0.5, -0.5), (0.5, 0.0, 0.25, 0.25), (1.0, 0.0, -5000.0, 0.0)]
    if i < len(special):
        a, b, tx, ty = special[i]
    else:
        s = 112 / (40 + r(i, 32) % 560)
        t = ((r(i, 33) % 1601) - 800) / 1000
        a, b = s * np.cos(t), s * np.sin(t)
        cx, cy = r(i, 34) % fw + (r(i, 35) % 16) / 16, r(i, 36) % fh + (r(i, 37) % 16) / 16
        tx, ty = 56 - (a * cx - b * cy), 56 - (b * cx + a * cy)
    return fw, fh, r(i, 31), [int(round(v * ONE)) for v in (a, b, tx, ty)]


def warp():
    """warpAffine(INTER_LINEAR, constant border 0) to 112 x 112, then AuraFace's blob (RGB, NCHW, (x - 127.5) / 127.5)."""
    lines = ['# Trial.kt arcCrop() and the blob of auraEmbed(), made by OpenCV ' + cv2.__version__ + ' on synthetic frames.',
             '# mobile-native/tools/fas_fixture.py warp. case, width, height, a b tx ty (in 1/2^20), sha256 of the BGR bytes, of the blob']
    for i in range(WARPS):
        fw, fh, seed, ints = warp_case(i)
        a, b, tx, ty = (v / ONE for v in ints)
        face = cv2.warpAffine(picture(seed, fw, fh), np.array([[a, -b, tx], [b, a, ty]]), (112, 112), flags=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(face, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), True, False)
        lines.append(f"{i} {fw} {fh} {' '.join(map(str, ints))} {sha(face)} {sha(blob.astype('<f4'))}")
    save('warp_opencv.txt', lines)


def models(folder):
    from ai_edge_litert.interpreter import Interpreter
    folder = pathlib.Path(folder)
    trial = (RES.parents[1] / 'main' / 'kotlin' / 'com' / 'example' / 'erp' / 'face' / 'Trial.kt').read_text(encoding='utf-8')
    pins = dict(re.findall(r'FasModel\("([^"]+)", [0-9.]+, "([0-9a-f]{64})"\)', trial))
    assert len(pins) == 2, pins

    def find(name):
        """The file in the folder or one of its subfolders (tflite-check/out/<model>/); a .tflite must be the pinned one."""
        found = sorted(folder.rglob(name))
        if len(found) != 1:
            raise SystemExit(f'{name}: {len(found)} copies under {folder}, not 1')
        if name in pins and hashlib.sha256(found[0].read_bytes()).hexdigest() != pins[name]:
            raise SystemExit(f'{name}: not the file pinned in Trial.kt')
        return str(found[0])

    worst, changed, kinds = 0.0, 0, {}

    def decide(p):
        return 'live' if p >= 0.80 else 'not live' if p < 0.30 else 'unsure'

    def soft(v):
        e = np.exp(v.astype(np.float64) - v.max())
        return e[1] / e.sum()

    for name, scale in (('MiniFASNetV2', 2.7), ('MiniFASNetV1SE', 4.0)):
        net = cv2.dnn.readNetFromONNX(find(f'{name}.onnx'))
        lite = Interpreter(model_path=find(f'{name}_float32.tflite'), num_threads=1)
        lite.allocate_tensors()
        inp, outp = lite.get_input_details()[0]['index'], lite.get_output_details()[0]['index']
        for i, (case, small, c) in enumerate(cases()):
            if small is None or (case.startswith('frame') and SCALES[int(case.split()[1]) % 2] != scale):
                continue
            net.setInput(cv2.dnn.blobFromImage(small, 1.0, (80, 80), (0, 0, 0), False, False))
            a = soft(net.forward()[0])
            lite.set_tensor(inp, small.astype(np.float32)[None])
            lite.invoke()
            b = soft(lite.get_tensor(outp)[0])
            worst = max(worst, abs(a - b))
            changed += decide(a) != decide(b)
            kinds[(name, decide(a))] = kinds.get((name, decide(a)), 0) + 1
    print(f'max difference {worst:.3g}, decisions changed {changed}; OpenCV decisions {kinds}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('what', choices=['write', 'quality', 'warp', 'models'])
    parser.add_argument('--models', help='for models: the folder with the four model files (subfolders are searched)')
    args = parser.parse_args()
    if args.what == 'models':
        if not args.models:
            parser.error('models needs --models')
        models(args.models)
    else:
        {'write': write, 'quality': quality, 'warp': warp}[args.what]()
    sys.exit(0)
