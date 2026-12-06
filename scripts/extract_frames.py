#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
extract_frames.py  ·  从视频里抽帧（只用 opencv-python，不需要 ffmpeg）

被 vtag.exe 按配置调用；也可以单独手动跑：
    python scripts/extract_frames.py --video "C:\\path\\a.mp4" --out work\\frames\\a --interval 2

产物：
    <out>\\f000001.jpg ...
    <out>\\manifest.json   {"video","duration_sec","width","height","fps","frames":[{"file","t"}]}

manifest.json 已存在且没加 --force 时直接跳过（断点续跑）。
"""
import argparse
import json
import os
import sys

try:
    import cv2
except ImportError:
    print("缺 opencv-python：python -m pip install opencv-python", file=sys.stderr)
    sys.exit(2)


def convert_image(args):
    """把任意 cv2 能读的图片转成 JPEG（VLM 只吃 JPEG/PNG，webp 会被拒）。"""
    import numpy as np

    src, dst = args.image, args.out
    if not os.path.exists(src):
        print("找不到图片: %s" % src, file=sys.stderr)
        return 3
    buf = np.fromfile(src, dtype=np.uint8)  # 走 fromfile，中文路径才稳
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        print("读不出图片（格式不支持？）: %s" % src, file=sys.stderr)
        return 3
    h0, w0 = img.shape[:2]
    if args.max_side > 0 and max(w0, h0) > args.max_side:
        scale = args.max_side / float(max(w0, h0))
        img = cv2.resize(img, (max(1, int(w0 * scale)), max(1, int(h0 * scale))),
                         interpolation=cv2.INTER_AREA)
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), args.quality])
    if not ok:
        print("编码 JPEG 失败: %s" % src, file=sys.stderr)
        return 5
    d = os.path.dirname(dst)
    if d:
        os.makedirs(d, exist_ok=True)
    enc.tofile(dst)
    if not os.path.exists(dst) or os.path.getsize(dst) == 0:
        print("写文件失败: %s" % dst, file=sys.stderr)
        return 5
    return 0


def write_manifest(out_dir, data):
    tmp = os.path.join(out_dir, "manifest.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, "manifest.json"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video")
    ap.add_argument("--image", help="把一张图片（webp/png/...）转成 JPEG，配合 --out 当输出文件用")
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--max-side", type=int, default=512)
    ap.add_argument("--quality", type=int, default=88)
    ap.add_argument("--scene", action="store_true")
    ap.add_argument("--scene-threshold", type=float, default=0.32)
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if args.image:
        return convert_image(args)
    if not args.video:
        print("要么给 --video，要么给 --image", file=sys.stderr)
        return 1

    man_path = os.path.join(args.out, "manifest.json")
    if os.path.exists(man_path) and not args.force:
        try:
            with open(man_path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("frames"):
                if not args.quiet:
                    print(f"已有 {len(d['frames'])} 帧，跳过")
                return 0
        except Exception:
            pass

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        size = os.path.getsize(args.video) if os.path.exists(args.video) else -1
        print(f"打不开视频（文件 {size} 字节）: {args.video}", file=sys.stderr)
        return 3
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    w0 = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    h0 = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration = (total / fps) if fps > 0 and total > 0 else 0.0
    scale = 1.0
    if args.max_side > 0 and max(w0, h0) > args.max_side:
        scale = args.max_side / float(max(w0, h0))

    os.makedirs(args.out, exist_ok=True)
    # 清掉旧帧
    for fn in os.listdir(args.out):
        if fn.lower().endswith(".jpg"):
            try:
                os.remove(os.path.join(args.out, fn))
            except OSError:
                pass

    frames = []
    # --max-frames N 且没开场景检测时：整条视频「均匀取 N 帧」，用 seek 直接跳，
    # 不顺序解码（29 分钟的视频从 876 帧降到 10 帧，1 分钟的东西也只要 1 秒）。
    # 注意语义是「均匀」不是「前 N 帧」——只取开头的话长视频后半段就完全没标签了。
    if args.max_frames > 0 and not args.scene and total > 0 and fps > 0:
        os.makedirs(args.out, exist_ok=True)
        n = min(args.max_frames, total)
        for k in range(n):
            fi = int((k + 0.5) * total / n)
            fi = max(0, min(total - 1, fi))
            cap.set(cv2.CAP_PROP_POS_FRAMES, fi)
            ok, img = cap.read()
            if not ok:
                break
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w0 * scale)), max(1, int(h0 * scale))),
                                 interpolation=cv2.INTER_AREA)
            fn = f"f{len(frames) + 1:06d}.jpg"
            fp = os.path.join(args.out, fn)
            ok_enc, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), args.quality])
            if not ok_enc:
                print(f"JPEG 编码失败: {fn}", file=sys.stderr)
                cap.release()
                return 5
            buf.tofile(fp)
            if not os.path.exists(fp) or os.path.getsize(fp) == 0:
                print(f"写文件失败: {fp}", file=sys.stderr)
                cap.release()
                return 5
            frames.append({"file": fn, "t": round(fi / fps, 3)})
        cap.release()
        if not frames:
            print(f"没抽到任何帧: {args.video}", file=sys.stderr)
            return 4
        write_manifest(args.out, {
            "video": os.path.abspath(args.video),
            "duration_sec": round(duration, 3),
            "fps": round(fps, 3),
            "width": w0,
            "height": h0,
            "frames": frames,
        })
        if not args.quiet:
            print(f"{len(frames)} 帧（均匀采样）/ {duration:.1f}s")
        return 0

    step = max(1, int(round((args.interval or 2.0) * fps))) if fps > 0 else 30
    prev_hist = None
    idx = 0
    saved = 0
    next_t = 0.0

    while True:
        ok, img = cap.read()
        if not ok:
            break
        t = (idx / fps) if fps > 0 else 0.0
        keep = False
        if args.scene:
            small = cv2.resize(img, (64, 64), interpolation=cv2.INTER_AREA)
            small = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hist = cv2.calcHist([small], [0], None, [32], [0, 256])
            cv2.normalize(hist, hist)
            if prev_hist is None:
                keep = True
            else:
                d = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
                keep = d >= args.scene_threshold
            if keep:
                prev_hist = hist
        else:
            if t + 1e-6 >= next_t:
                keep = True
                next_t += (args.interval or 2.0)
        if keep:
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w0 * scale)), max(1, int(h0 * scale))),
                                 interpolation=cv2.INTER_AREA)
            saved += 1
            fn = f"f{len(frames) + 1:06d}.jpg"
            fp = os.path.join(args.out, fn)
            # 注意：cv2.imwrite 在中文路径下会静默失败（返回 False 不写文件），
            # 所以统一走 imencode + numpy.tofile（原生支持 unicode 路径）。
            ok_enc, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), args.quality])
            if not ok_enc:
                print(f"JPEG 编码失败: {fn}", file=sys.stderr)
                cap.release()
                return 5
            buf.tofile(fp)
            if not os.path.exists(fp) or os.path.getsize(fp) == 0:
                print(f"写文件失败: {fp}", file=sys.stderr)
                cap.release()
                return 5
            frames.append({"file": fn, "t": round(t, 3)})
            if args.max_frames > 0 and saved >= args.max_frames:
                break
        idx += 1

    cap.release()
    if not frames:
        print(f"没抽到任何帧: {args.video}", file=sys.stderr)
        return 4

    write_manifest(args.out, {
        "video": os.path.abspath(args.video),
        "duration_sec": round(duration, 3),
        "fps": round(fps, 3),
        "width": w0,
        "height": h0,
        "frames": frames,
    })
    if not args.quiet:
        print(f"{saved} 帧 / {duration:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
