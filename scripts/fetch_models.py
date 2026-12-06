#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_models.py  ·  下载本工具需要的模型与运行库

只做三件事：下载、解压、校验大小。断了重跑会续传，已经好的文件跳过。

用法（在程序根目录执行）：
    python scripts/fetch_models.py                # 全下（约 4.6GB）
    python scripts/fetch_models.py --only clip    # 只下 CLIP 那套（约 1.2GB）
    python scripts/fetch_models.py --only vlm     # 只下 llama.cpp + moondream2（约 3.8GB）
    python scripts/fetch_models.py --only small   # 下 SmolVLM2-256M（约 0.3GB，轻量备选）
    python scripts/fetch_models.py --check        # 不下载，只检查现状

下载目标目录取自 config/config.ini 的 [paths] models_dir / runtime_dir。
"""
import argparse
import os
import shutil
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0 (vtag-fetch)"}

ORT_VER = "1.22.0"
LLAMA_TAG = "b12811"

# 国内直连 huggingface.co 经常被墙/超时，默认走镜像；能上 HF 的话把它改成
# "https://huggingface.co" 即可（两条路径的文件内容完全一样）。
HF = os.environ.get("VTAG_HF_BASE", "https://hf-mirror.com")
XENOVA = f"{HF}/Xenova/chinese-clip-vit-base-patch16/resolve/main"


def read_ini(path):
    """极简 ini 读取，只取 [paths] / [vlm] 里我们要的几个键。"""
    out = {}
    section = ""
    if not os.path.exists(path):
        return out
    with open(path, "r", encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s or s[0] in "#;":
                continue
            if s.startswith("[") and s.endswith("]"):
                section = s[1:-1].strip().lower()
                continue
            if "=" in s:
                k, v = s.split("=", 1)
                out[f"{section}.{k.strip().lower()}"] = v.split("#")[0].strip()
    return out


def resolve(rel, base=ROOT):
    return rel if os.path.isabs(rel) else os.path.normpath(os.path.join(base, rel))


# name, url, 目标相对路径, 期望大小(MB, 用于判断是否下完), 解压方式(None/'nupkg'/'zip'), 分组
MANIFEST = [
    # ---- 第三方头文件（编译用） ----
    ("nlohmann json 头文件", "https://raw.githubusercontent.com/nlohmann/json/v3.11.3/single_include/nlohmann/json.hpp",
     "third_party/nlohmann/json.hpp", 0.95, None, "deps"),

    # ---- onnxruntime (DirectML) ----
    ("onnxruntime-directml", f"https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime.directml/{ORT_VER}/microsoft.ml.onnxruntime.directml.{ORT_VER}.nupkg",
     "runtime/_dl/ort.nupkg", 18, "nupkg", "ort"),
    ("microsoft.ai.directml", "https://api.nuget.org/v3-flatcontainer/microsoft.ai.directml/1.15.4/microsoft.ai.directml.1.15.4.nupkg",
     "runtime/_dl/directml.nupkg", 10, "dml", "ort"),

    # ---- 中文 CLIP (Xenova 导出版，text+vision 同一个图) ----
    ("chinese-clip onnx fp32", f"{XENOVA}/onnx/model.onnx",
     "models/chinese-clip-vit-base-patch16/onnx/model.onnx", 754, None, "clip"),
    ("chinese-clip onnx fp16", f"{XENOVA}/onnx/model_fp16.onnx",
     "models/chinese-clip-vit-base-patch16/onnx/model_fp16.onnx", 377, None, "clip"),
    ("chinese-clip vocab", f"{XENOVA}/vocab.txt",
     "models/chinese-clip-vit-base-patch16/vocab.txt", 0, None, "clip"),
    ("chinese-clip config", f"{XENOVA}/config.json",
     "models/chinese-clip-vit-base-patch16/config.json", 0, None, "clip"),
    ("chinese-clip preprocess", f"{XENOVA}/preprocessor_config.json",
     "models/chinese-clip-vit-base-patch16/preprocessor_config.json", 0, None, "clip"),
    ("chinese-clip tokenizer", f"{XENOVA}/tokenizer.json",
     "models/chinese-clip-vit-base-patch16/tokenizer.json", 0, None, "clip"),

    # ---- llama.cpp 预编译 (Vulkan，吃 Intel Arc) ----
    ("llama.cpp vulkan", f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/llama-{LLAMA_TAG}-bin-win-vulkan-x64.zip",
     "runtime/_dl/llama.zip", 39, "zip", "vlm"),

    # ---- Qwen2.5-VL-3B-Instruct（默认 VLM：中文描述质量最好，Arc 上约 0.8 秒/帧） ----
    ("qwen2.5-vl-3b q4km", f"{HF}/ggml-org/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf",
     "models/qwen2.5-vl-3b/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf", 1930, None, "vlm"),
    ("qwen2.5-vl-3b mmproj", f"{HF}/ggml-org/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf",
     "models/qwen2.5-vl-3b/mmproj-Qwen2.5-VL-3B-Instruct-Q8_0.gguf", 845, None, "vlm"),

    # ---- moondream2 GGUF（备选；当前 llama.cpp 的 /v1/chat/completions 下不吃图，见 docs/04） ----
    ("moondream2 text f16", f"{HF}/moondream/moondream2-gguf/resolve/main/moondream2-text-model-f16.gguf",
     "models/moondream2/moondream2-text-model-f16.gguf", 2840, None, "moondream"),
    ("moondream2 mmproj f16", f"{HF}/moondream/moondream2-gguf/resolve/main/moondream2-mmproj-f16.gguf",
     "models/moondream2/moondream2-mmproj-f16.gguf", 910, None, "moondream"),

    # ---- SmolVLM2-2.2B-Instruct（备选：英文描述好，中文偏弱） ----
    ("smolvlm2-2.2b q4km", f"{HF}/ggml-org/SmolVLM2-2.2B-Instruct-GGUF/resolve/main/SmolVLM2-2.2B-Instruct-Q4_K_M.gguf",
     "models/smolvlm2-2.2b/SmolVLM2-2.2B-Instruct-Q4_K_M.gguf", 1113, None, "small"),
    ("smolvlm2-2.2b mmproj", f"{HF}/ggml-org/SmolVLM2-2.2B-Instruct-GGUF/resolve/main/mmproj-SmolVLM2-2.2B-Instruct-Q8_0.gguf",
     "models/smolvlm2-2.2b/mmproj-SmolVLM2-2.2B-Instruct-Q8_0.gguf", 593, None, "small"),
    # ---- SmolVLM2 500M / 256M（更快的备选） ----
    ("smolvlm2-500m q8", f"{HF}/ggml-org/SmolVLM2-500M-Video-Instruct-GGUF/resolve/main/SmolVLM2-500M-Video-Instruct-Q8_0.gguf",
     "models/smolvlm2-500m/SmolVLM2-500M-Video-Instruct-Q8_0.gguf", 437, None, "small"),
    ("smolvlm2-500m mmproj", f"{HF}/ggml-org/SmolVLM2-500M-Video-Instruct-GGUF/resolve/main/mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf",
     "models/smolvlm2-500m/mmproj-SmolVLM2-500M-Video-Instruct-Q8_0.gguf", 109, None, "small"),
    ("smolvlm2-256m q8", f"{HF}/ggml-org/SmolVLM2-256M-Video-Instruct-GGUF/resolve/main/SmolVLM2-256M-Video-Instruct-Q8_0.gguf",
     "models/smolvlm2-256m/SmolVLM2-256M-Q8_0.gguf", 175, None, "small"),
    ("smolvlm2-256m mmproj", f"{HF}/ggml-org/SmolVLM2-256M-Video-Instruct-GGUF/resolve/main/mmproj-SmolVLM2-256M-Video-Instruct-Q8_0.gguf",
     "models/smolvlm2-256m/mmproj-SmolVLM2-256M-Q8_0.gguf", 104, None, "small"),
]


def human(n):
    return f"{n/1e6:.1f}MB" if n < 1e9 else f"{n/1e9:.2f}GB"


def download(url, dest, expect_mb, retries=6):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    want = int(expect_mb * 1e6 * 0.97) if expect_mb else 0

    if os.path.exists(dest) and (not want or os.path.getsize(dest) >= want):
        print(f"  [skip] 已存在 {os.path.basename(dest)} ({human(os.path.getsize(dest))})")
        return True

    for attempt in range(1, retries + 1):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        headers = dict(UA)
        if have:
            headers["Range"] = f"bytes={have}-"
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                total = r.headers.get("Content-Length")
                total = have + int(total) if total else 0
                mode = "ab" if (have and r.status == 206) else "wb"
                if mode == "wb":
                    have = 0
                t0 = time.time()
                last = 0
                with open(part, mode) as f:
                    while True:
                        chunk = r.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
                        have += len(chunk)
                        if total and time.time() - last > 2:
                            last = time.time()
                            pct = have * 100.0 / total
                            sp = have / max(1e-6, time.time() - t0)
                            print(f"\r    {pct:5.1f}%  {human(have)}/{human(total)}  {human(sp)}/s   ",
                                  end="", flush=True)
            print()
            got = os.path.getsize(part)
            if total and got != total:
                raise IOError(f"大小不符 {got} != {total}")
            if not total and want and got < want:
                raise IOError(f"大小不足 {got} < {want}")
            os.replace(part, dest)
            print(f"  [ok]   {os.path.basename(dest)} ({human(os.path.getsize(dest))})")
            return True
        except Exception as e:
            print(f"\n  第 {attempt}/{retries} 次失败: {type(e).__name__} {str(e)[:120]}")
            time.sleep(min(30, 2 ** attempt))
    print(f"  [fail] {url}")
    return False


def extract_nupkg(pkg, runtime_dir):
    """nuget 包里只有我们要的：dll 放 runtime/onnxruntime/bin，头文件放 include。"""
    bin_dir = os.path.join(runtime_dir, "onnxruntime", "bin")
    inc_dir = os.path.join(runtime_dir, "onnxruntime", "include")
    os.makedirs(bin_dir, exist_ok=True)
    os.makedirs(inc_dir, exist_ok=True)
    got = []
    with zipfile.ZipFile(pkg) as z:
        for n in z.namelist():
            low = "/" + n.lower()
            if "/runtimes/win-x64/native/" in low and low.endswith(".dll"):
                with z.open(n) as src, open(os.path.join(bin_dir, os.path.basename(n)), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                got.append(os.path.basename(n))
            elif "/build/native/include/" in low and low.endswith(".h"):
                with z.open(n) as src, open(os.path.join(inc_dir, os.path.basename(n)), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                got.append(os.path.basename(n))
    print(f"  [ok]   onnxruntime -> {bin_dir} / {inc_dir} ({len(got)} 个文件)")
    return len(got) > 0


def extract_dml_nupkg(pkg, runtime_dir):
    """DirectML.dll 单独的包：bin/x64-win/DirectML.dll"""
    bin_dir = os.path.join(runtime_dir, "onnxruntime", "bin")
    os.makedirs(bin_dir, exist_ok=True)
    got = 0
    with zipfile.ZipFile(pkg) as z:
        for n in z.namelist():
            low = "/" + n.lower()
            if low.endswith("/directml.dll") and ("x64" in low):
                with z.open(n) as src, open(os.path.join(bin_dir, "DirectML.dll"), "wb") as dst:
                    shutil.copyfileobj(src, dst)
                got += 1
    print(f"  [ok]   DirectML.dll -> {bin_dir}")
    return got > 0


def extract_zip(zip_path, dest_dir):
    os.makedirs(dest_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest_dir)
    exe = os.path.join(dest_dir, "llama-server.exe")
    print(f"  [ok]   llama.cpp -> {dest_dir}" + ("" if os.path.exists(exe) else "  [!] 没找到 llama-server.exe"))
    return os.path.exists(exe)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="all", choices=["all", "deps", "ort", "clip", "vlm", "small"])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    cfg = read_ini(os.path.join(ROOT, "config", "config.ini"))
    models_dir = resolve(cfg.get("paths.models_dir", "models"))
    runtime_dir = resolve(cfg.get("paths.runtime_dir", "runtime"))
    print(f"程序根目录 : {ROOT}")
    print(f"模型目录   : {models_dir}")
    print(f"运行库目录 : {runtime_dir}\n")

    ok = True
    for name, url, rel, mb, how, group in MANIFEST:
        if args.only != "all" and group != args.only:
            continue
        dest = resolve(rel, ROOT)
        # 解压类：目标目录已有内容就算好了
        if how == "nupkg" and os.path.exists(os.path.join(runtime_dir, "onnxruntime", "bin", "onnxruntime.dll")):
            print(f"  [skip] onnxruntime 已就位")
            continue
        if how == "dml" and os.path.exists(os.path.join(runtime_dir, "onnxruntime", "bin", "DirectML.dll")):
            print(f"  [skip] DirectML.dll 已就位")
            continue
        if how == "zip" and os.path.exists(os.path.join(runtime_dir, "llama.cpp", "llama-server.exe")):
            print(f"  [skip] llama.cpp 已就位")
            continue
        print(f"[{group}] {name}")
        if args.check:
            p = dest
            exists = os.path.exists(p)
            size = os.path.getsize(p) if exists else 0
            print(f"    {'有' if exists else '缺'}  {human(size) if exists else '-'}  (期望约 {mb}MB)")
            continue
        if not download(url, dest, mb):
            ok = False
            continue
        if how == "nupkg":
            extract_nupkg(dest, runtime_dir)
        elif how == "dml":
            extract_dml_nupkg(dest, runtime_dir)
        elif how == "zip":
            extract_zip(dest, os.path.join(runtime_dir, "llama.cpp"))

    print("\n完成。" if ok else "\n有文件没下完，重跑一次会续传。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
