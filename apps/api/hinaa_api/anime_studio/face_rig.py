"""3-state talking face rig engine (`_cl`, `_op`, `_bl`) ported directly from `mouth.py`.

Zero cross-fade ghost mouths: when speaking (`open_amount > 0.09`), the open mouth
shape is stretched/squashed cleanly over an inpainted mouthless skin plate derived
from `_cl`. Full 4-frame eye blinks, head sway, chin drop, and eyebrow rise are applied
deterministically at 1080x1350.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np

RIG_W = 1080
RIG_H = 1350
RX0, RY0, RX1, RY1 = 340, 600, 820, 1010

_YY, _XX = np.mgrid[0:RIG_H, 0:RIG_W].astype(np.float32)


def _sm(x: np.ndarray) -> np.ndarray:
    c = np.clip(x, 0.0, 1.0)
    return c * c * (3.0 - 2.0 * c)


def _load_face_image(rig_dir: Path, name: str) -> np.ndarray | None:
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        p = rig_dir / f"{name}{ext}"
        if p.exists():
            im = cv2.imread(str(p))
            if im is not None:
                return cv2.resize(im, (RIG_W, RIG_H), interpolation=cv2.INTER_LANCZOS4)
    return None


def _comps(mask: np.ndarray):
    return cv2.connectedComponentsWithStats(mask.astype(np.uint8))


def align_face(ref: np.ndarray, target: np.ndarray) -> np.ndarray:
    """ECC affine alignment of `_op`/`_bl` to `_cl` so mouth/eye plates never drift."""
    ga, gb = [
        cv2.GaussianBlur(
            cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (RIG_W // 3, RIG_H // 3), interpolation=cv2.INTER_AREA),
            (5, 5),
            0,
        )
        for x in (ref, target)
    ]
    M = np.eye(2, 3, dtype=np.float32)
    try:
        _, M = cv2.findTransformECC(ga, gb, M, cv2.MOTION_AFFINE, (3, 60, 1e-5), None, 5)
    except cv2.error:
        return target
    M[:, 2] *= 3.0
    return cv2.warpAffine(
        target,
        M,
        (RIG_W, RIG_H),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_REPLICATE,
    )


def validate_rig_slots(rig_dir: str | Path, face_id: str) -> dict[str, Any]:
    """Check which 3-state slots (`_cl`, `_op`, `_bl`) exist for `face_id`."""
    d = Path(rig_dir)
    found: dict[str, str | None] = {}
    for slot in ("cl", "op", "bl"):
        matched = None
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            p = d / f"{face_id}_{slot}{ext}"
            if p.exists():
                matched = str(p)
                break
        found[slot] = matched
    missing = [s for s, path in found.items() if path is None]
    return {
        "face_id": face_id,
        "complete": len(missing) == 0,
        "has_closed": found["cl"] is not None,
        "has_open": found["op"] is not None,
        "has_blink": found["bl"] is not None,
        "missing": missing,
        "paths": found,
    }


def list_character_refs(refs_dir: str | Path) -> list[dict[str, Any]]:
    """List canonical character reference sheets (`refs/*.png`) for character consistency."""
    d = Path(refs_dir)
    if not d.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(d.iterdir()):
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            out.append({"name": p.stem, "filename": p.name, "path": str(p), "size_bytes": p.stat().st_size})
    return out


def prepare_rig(
    rig_dir: str | Path,
    face_id: str,
    *,
    is_radha_style: bool | None = None,
) -> dict[str, Any]:
    """Build a ready-to-render 3-state face rig dict matching `mouth.py:prep()`."""
    d = Path(rig_dir)
    r = ("r" in face_id) if is_radha_style is None else bool(is_radha_style)
    cl = _load_face_image(d, f"{face_id}_cl")
    if cl is None:
        raise FileNotFoundError(f"Missing required closed-mouth base image '{face_id}_cl' in {d}")
    op = _load_face_image(d, f"{face_id}_op")
    bl = _load_face_image(d, f"{face_id}_bl")

    F: dict[str, Any] = {"id": face_id, "r": r, "cl": cl}
    k = np.ones((3, 3), np.uint8)
    mb = (400, 690, 740, 960) if r else (400, 660, 700, 920)
    eb = (320, 380, 900, 650) if r else (320, 430, 830, 650)

    if bl is not None:
        bl = align_face(cl, bl)
        diff = cv2.GaussianBlur(np.abs(cl.astype(int) - bl).sum(2).astype(np.float32), (5, 5), 0) > 40
        x0, y0, x1, y1 = eb
        m = np.zeros((RIG_H, RIG_W), np.uint8)
        m[y0:y1, x0:x1] = diff[y0:y1, x0:x1]
        m = cv2.dilate(
            cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8)),
            np.ones((9, 9), np.uint8),
        )
        a = cv2.GaussianBlur(m.astype(np.float32), (9, 9), 0)[..., None]
        F["bl"] = (bl * a + cl * (1.0 - a)).astype(np.uint8)
        F["ea"] = a

    if op is not None:
        op = align_face(cl, op)
        x0, y0, x1, y1 = mb
        dmask = cv2.GaussianBlur(np.abs(cl.astype(int) - op).sum(2).astype(np.float32), (3, 3), 0) > 45
        big = np.zeros((RIG_H, RIG_W), np.uint8)
        big[y0:y1, x0:x1] = (np.abs(cl.astype(int) - op).sum(2) > 150)[y0:y1, x0:x1]
        big = cv2.morphologyEx(big, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
        big = cv2.morphologyEx(big, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
        n, l, s, _ = _comps(big)
        if n > 1:
            q = s[1 + np.argmax(s[1:, 4])]
            mg = 22 if face_id in ("k2", "k4", "k5") else 48
            x0 = max(x0, int(q[0]) - mg)
            y0 = max(y0, int(q[1]) - 16)
            x1 = min(x1, int(q[0] + q[2]) + 48)
            y1 = min(y1, int(q[1] + q[3]) + (34 if r else 26))

        m = np.zeros((RIG_H, RIG_W), np.uint8)
        m[y0:y1, x0:x1] = dmask[y0:y1, x0:x1]
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
        n, l, s, _ = _comps(m)
        if n > 1:
            b = 1 + int(np.argmax(s[1:, 4]))
            m = (l == b).astype(np.uint8)

            # Clean skin plate without any mouth (prevents ghost double-mouths)
            full = cv2.dilate(m, np.ones((13, 13), np.uint8))
            if not r:
                jy, jx = np.mgrid[0:RIG_H, 0:RIG_W]
                full = (full * (jx > 395 + (jy - 649) / 1.55)).astype(np.uint8)
            sm_im = cv2.resize(cl, (RIG_W // 2, RIG_H // 2), interpolation=cv2.INTER_AREA)
            ip = cv2.inpaint(
                sm_im,
                cv2.resize(full, (RIG_W // 2, RIG_H // 2), interpolation=cv2.INTER_NEAREST),
                9,
                cv2.INPAINT_TELEA,
            )
            ip = cv2.GaussianBlur(cv2.resize(ip, (RIG_W, RIG_H)), (15, 15), 0)
            fa = cv2.GaussianBlur(full.astype(np.float32), (11, 11), 0)[..., None]
            plate = cl * (1.0 - fa) + ip * fa
            F["plate"] = plate.astype(np.float32)

            qmask = ((np.abs(op.astype(float) - plate).sum(2) > 38).astype(np.uint8)) & full
            qmask = cv2.morphologyEx(qmask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
            n2, l2, s2, _ = _comps(qmask)
            if n2 > 1:
                qmask = (l2 == 1 + int(np.argmax(s2[1:, 4]))).astype(np.uint8)
                cs, _ = cv2.findContours(qmask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
                qmask = cv2.drawContours(np.zeros_like(qmask), cs, -1, 1, -1)
                F["alpha"] = cv2.GaussianBlur(cv2.dilate(qmask, k).astype(np.float32), (5, 5), 0)
                F["op"] = op.astype(np.float32)

                ang = np.deg2rad(14 if r else 2)
                u = np.array([np.cos(ang), np.sin(ang)])
                v = np.array([-np.sin(ang), np.cos(ang)])
                ys, xs = np.nonzero(qmask)
                P = np.stack([xs, ys], 1).astype(float)
                pu, pv = P @ u, P @ v
                cu = (pu.min() + pu.max()) / 2.0
                F["h"] = float(pv.max() - pv.min())
                F["w"] = float(pu.max() - pu.min())
                lp = (np.abs(cl.astype(float) - plate).sum(2) > 45) & (full > 0)
                ly, lx = np.nonzero(lp)
                lc = float(np.median(np.stack([lx, ly], 1) @ v)) if len(ly) else float(pv.min())
                F.update(u=u, v=v, cu=cu, top=float(pv.min()), lip=lc, cen=np.array([xs.mean(), ys.mean()]))

    F["hc"] = (560, 560) if r else (480, 560)
    F["chin"] = (560, 905) if r else (490, 880)
    _build_fields(F)
    return F


def _build_fields(F: dict[str, Any]) -> None:
    hx, hy = F["hc"]
    rad = np.sqrt(((_XX - hx) / 560.0) ** 2 + ((_YY - hy) / 600.0) ** 2)
    hw = (1.0 - _sm((rad - 0.72) / 0.42)) * (1.0 - _sm((_YY - 900.0) / 260.0))
    cx, cy = F["chin"]
    jw = np.exp(-((_XX - cx) / 170.0) ** 2) * _sm((_YY - (cy - 170.0)) / 150.0) * (1.0 - _sm((_YY - cy - 8.0) / 90.0))
    by = 430.0 if F["r"] else 470.0
    bw = np.exp(-((_XX - hx - 20.0) / 300.0) ** 4) * np.exp(-((_YY - by) / 62.0) ** 2)
    F["hw"] = hw.astype(np.float32)
    F["jw"] = jw.astype(np.float32)
    F["bw"] = bw.astype(np.float32)
    F["hx_"] = (hw * (_YY - cy - 60.0)).astype(np.float32)
    F["hy_"] = (hw * (_XX - cx)).astype(np.float32)
    if "op" in F:
        F["op8"] = F["op"].clip(0, 255).astype(np.uint8)
        F["pr"] = F["plate"][RY0:RY1, RX0:RX1].astype(np.float32)
        F["alpha"] = F["alpha"].astype(np.float32)
        F["p8"] = F["plate"].clip(0, 255).astype(np.uint8)
    if "ea" in F:
        F["ea8"] = F["ea"][320:660, 300:920].astype(np.float32)


def render_rig_frame(
    F: dict[str, Any],
    open_amount: float = 0.0,
    width_scale: float = 1.0,
    blink: float = 0.0,
    sway: tuple[float, float, float] = (0.0, 0.0, 0.0),
    brow: float = 0.0,
) -> np.ndarray:
    """Render one 1080x1350 BGR frame with crisp mouth deformation (no ghost cross-fade)."""
    if "hw" not in F:
        _build_fields(F)
    if open_amount > 0.09 and "op" in F:
        u, v = F["u"], F["v"]
        so = 0.26 + 0.74 * min(open_amount, 1.05)
        W_ = width_scale * (0.86 + 0.14 * min(open_amount, 1.0))
        top = F["top"] * so + (F["lip"] - 6.0) * (1.0 - so) if open_amount < 1.0 else F["top"]
        A = np.outer(u, u) / W_ + np.outer(v, v) / so
        c0 = F["cu"] * u + F["top"] * v
        c1 = F["cu"] * u + top * v
        t = c0 - A @ c1
        M = np.hstack([A, (t + A @ np.array([RX0, RY0]))[:, None]]).astype(np.float32)
        sz = (RX1 - RX0, RY1 - RY0)
        fl = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        a = cv2.warpAffine(F["alpha"], M, sz, flags=fl)[..., None]
        s = cv2.warpAffine(F["op8"], M, sz, flags=fl, borderMode=cv2.BORDER_REPLICATE)
        im = F["p8"].copy()
        im[RY0:RY1, RX0:RX1] = (F["pr"] * (1.0 - a) + s * a).clip(0, 255)
    else:
        im = F["cl"].copy()

    if blink and "ea" in F:
        e = F["ea8"] * float(blink)
        q = im[320:660, 300:920]
        im[320:660, 300:920] = (q * (1.0 - e) + F["bl"][320:660, 300:920] * e).astype(np.uint8)

    dx, dy, rt = (np.float32(z) for z in sway)
    X = _XX - F["hw"] * dx + F["hx_"] * rt
    Y = _YY - F["hw"] * dy - F["hy_"] * rt - F["jw"] * np.float32(9.0 * min(open_amount, 1.1)) + F["bw"] * np.float32(brow)
    return cv2.remap(im, X, Y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
