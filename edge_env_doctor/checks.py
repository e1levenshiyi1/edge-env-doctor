"""采集与检查逻辑（纯标准库，命令与文件访问都通过 Context 注入，便于测试）。"""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

from . import __version__

PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"
SKIP = "SKIP"

# L4T 主版本 -> 大致对应的 JetPack 系列（仅用于提示，以 NVIDIA 官方文档为准）
JETPACK_HINT = {
    "32": "JetPack 4.x",
    "34": "JetPack 5.0",
    "35": "JetPack 5.1",
    "36": "JetPack 6.x",
    "38": "JetPack 7.x",
}


@dataclass
class Result:
    name: str
    status: str
    detail: str
    hint: str = ""


@dataclass
class Context:
    """真实运行环境。"""

    hostname: str = field(default_factory=socket.gethostname)

    # ---- 基础能力 ----
    def uname(self) -> Tuple[str, str, str]:
        u = platform.uname()
        return u.system, u.machine, u.release

    def read(self, path: str) -> Optional[str]:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return None

    def exists(self, path: str) -> bool:
        return os.path.exists(path)

    def which(self, name: str) -> Optional[str]:
        return shutil.which(name)

    def run(self, args: Sequence[str], timeout: int = 15) -> Tuple[int, str]:
        try:
            p = subprocess.run(
                list(args),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
                check=False,
            )
            return p.returncode, (p.stdout or "").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            return -1, str(exc)

    # ---- 系统指标 ----
    def metrics(self) -> Dict[str, Optional[float]]:
        mem_total = mem_avail = None
        info = self.read("/proc/meminfo") or ""
        for line in info.splitlines():
            parts = line.split()
            if len(parts) >= 2:
                if parts[0] == "MemTotal:":
                    mem_total = int(parts[1]) / 1024.0  # MB
                elif parts[0] == "MemAvailable:":
                    mem_avail = int(parts[1]) / 1024.0
        disk_total = disk_free = None
        try:
            usage = shutil.disk_usage(os.path.abspath(os.sep))
            disk_total = usage.total / (1024.0 ** 3)
            disk_free = usage.free / (1024.0 ** 3)
        except OSError:
            pass
        return {
            "mem_total_mb": mem_total,
            "mem_avail_mb": mem_avail,
            "disk_total_gb": disk_total,
            "disk_free_gb": disk_free,
        }


def _match_version(text: str, pattern: str) -> Optional[str]:
    m = re.search(pattern, text)
    return m.group(1) if m else None


def _dpkg_version(ctx: Context, patterns: Sequence[str]) -> Optional[str]:
    """通过 dpkg-query 查已安装包的版本，返回 '包名 版本' 形式的第一条。"""
    rc, out = ctx.run(["dpkg-query", "-W", "-f=${Package} ${Version}\n"] + list(patterns))
    if rc != 0 or not out.strip():
        return None
    if "no packages found" in out.lower():
        return None
    for line in out.splitlines():
        line = line.strip()
        if line and not line.startswith("dpkg-query"):
            return line
    return None


# --------------------------------------------------------------------------
# 检查项
# --------------------------------------------------------------------------

NAME_RE = re.compile(r"^#\s*R(\d+)\s*\(release\),\s*REVISION:\s*([\d.]+)")


def check_platform(ctx: Context) -> Result:
    sysname, machine, release = ctx.uname()
    l4t = ctx.read("/etc/nv_tegra_release")
    if sysname != "Linux":
        return Result(
            "运行平台",
            WARN,
            f"{sysname} {release} {machine}：非 Linux，专用检查将跳过",
            "请在目标 Linux 设备（Jetson / x86 主机）上运行",
        )
    if l4t:
        m = NAME_RE.search(l4t)
        model = (ctx.read("/proc/device-tree/model") or ctx.read("/sys/firmware/devicetree/base/model") or "").strip("\x00\n ")
        l4t_ver = f"L4T R{m.group(1)}.{m.group(2)}" if m else "L4T（版本未知）"
        extra = f"，{model}" if model else ""
        return Result("运行平台", PASS, f"Jetson Linux {l4t_ver} ({machine}){extra}")
    return Result(
        "运行平台",
        PASS,
        f"Linux {release} {machine}（未检测到 Jetson L4T，NVIDIA 组件检查将跳过）",
        "在 AGX Orin / Jetson 上运行可检查完整组件栈",
    )


def check_jetpack(ctx: Context) -> Result:
    l4t = ctx.read("/etc/nv_tegra_release")
    if not l4t:
        return Result("JetPack / L4T", SKIP, "未找到 /etc/nv_tegra_release")
    m = NAME_RE.search(l4t)
    if not m:
        return Result("JetPack / L4T", WARN, "L4T 版本文件存在但无法解析", "检查 /etc/nv_tegra_release 内容")
    major, rev = m.group(1), m.group(2)
    hint = JETPACK_HINT.get(major)
    label = f"L4T R{major}.{rev}" + (f"（对应 {hint}）" if hint else "")
    return Result("JetPack / L4T", PASS, label)


def check_cuda(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("CUDA Toolkit", SKIP, "非 Jetson 设备")
    nvcc = ctx.which("nvcc")
    if not nvcc:
        return Result(
            "CUDA Toolkit",
            FAIL,
            "PATH 中未找到 nvcc",
            "安装 CUDA Toolkit，或把 /usr/local/cuda/bin 加入 PATH",
        )
    rc, out = ctx.run(["nvcc", "--version"])
    ver = _match_version(out, r"release\s+([\d.]+)")
    if rc != 0 or not ver:
        return Result("CUDA Toolkit", FAIL, "nvcc 调用失败", out.splitlines()[0] if out else "检查 CUDA 安装")
    return Result("CUDA Toolkit", PASS, f"{ver}（{nvcc}）")


def check_cudnn(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("cuDNN", SKIP, "非 Jetson 设备")
    for header in (
        "/usr/include/cudnn_version.h",
        "/usr/include/aarch64-linux-gnu/cudnn_version.h",
        "/usr/local/cuda/include/cudnn_version.h",
    ):
        text = ctx.read(header)
        if not text:
            continue
        parts = []
        for key in ("CUDNN_MAJOR", "CUDNN_MINOR", "CUDNN_PATCHLEVEL"):
            m = re.search(rf"#define\s+{key}\s+(\d+)", text)
            if not m:
                parts = []
                break
            parts.append(m.group(1))
        if parts:
            return Result("cuDNN", PASS, ".".join(parts) + "（头文件版本）")
    pkg = _dpkg_version(ctx, ["libcudnn*"])
    if pkg:
        return Result("cuDNN", PASS, f"dpkg: {pkg}")
    return Result("cuDNN", FAIL, "未找到 cuDNN 版本头文件或安装包", "安装 libcudnn 或确认 /usr/include 下的头文件是否存在")


def check_tensorrt(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("TensorRT", SKIP, "非 Jetson 设备")
    pkg = _dpkg_version(ctx, ["libnvinfer*", "tensorrt*"])
    if pkg:
        return Result("TensorRT", PASS, f"dpkg: {pkg}")
    trtexec = ctx.which("trtexec")
    if trtexec:
        rc, out = ctx.run(["trtexec", "--version"])
        if rc == 0 and out:
            first = out.splitlines()[0].strip()
            return Result("TensorRT", PASS, first or f"trtexec: {trtexec}")
    return Result("TensorRT", FAIL, "未检测到 TensorRT（libnvinfer / trtexec）", "安装 TensorRT 或检查 JetPack 组件是否完整")


def check_deepstream(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("DeepStream", SKIP, "非 Jetson 设备")
    pkg = _dpkg_version(ctx, ["deepstream-*", "deepstream*"])
    if pkg:
        return Result("DeepStream", PASS, f"dpkg: {pkg}")
    if ctx.which("deepstream-app"):
        return Result("DeepStream", PASS, "已找到 deepstream-app")
    return Result("DeepStream", WARN, "未检测到 DeepStream 安装包", "需要视频分析管线时安装 DeepStream SDK；不用可忽略")


def check_holoscan(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("Holoscan", SKIP, "非 Jetson 设备")
    pkg = _dpkg_version(ctx, ["holoscan*"])
    if pkg:
        return Result("Holoscan", PASS, f"dpkg: {pkg}")
    if ctx.exists("/opt/nvidia/holoscan"):
        return Result("Holoscan", PASS, "已找到 /opt/nvidia/holoscan")
    return Result("Holoscan", WARN, "未检测到 Holoscan SDK", "做传感器/机器人数据流开发时再装；不用可忽略")


def check_gpu(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("GPU 驱动", SKIP, "非 Jetson 设备")
    smi = ctx.which("nvidia-smi")
    if not smi:
        return Result("GPU 驱动", FAIL, "未找到 nvidia-smi", "检查 L4T 驱动是否安装完整")
    rc, out = ctx.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
    if rc != 0 or not out:
        return Result("GPU 驱动", FAIL, "nvidia-smi 执行失败", (out.splitlines() or [""])[0] or "检查驱动与权限")
    return Result("GPU 驱动", PASS, out.splitlines()[0])


def check_monitor_tools(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("监控工具", SKIP, "非 Jetson 设备")
    tools = [t for t in ("tegrastats", "jtop") if ctx.which(t)]
    if tools:
        return Result("监控工具", PASS, "可用：" + "、".join(tools))
    return Result("监控工具", WARN, "未找到 tegrastats / jtop", "tegrastats 随 Jetson 驱动提供；jtop 可通过 pip 安装")


def check_container(ctx: Context) -> Result:
    if not ctx.read("/etc/nv_tegra_release"):
        return Result("容器运行时", SKIP, "非 Jetson 设备")
    docker = ctx.which("docker")
    toolkit = _dpkg_version(ctx, ["nvidia-container-toolkit*", "nvidia-docker2*"])
    if docker and toolkit:
        return Result("容器运行时", PASS, f"docker 可用；{toolkit}")
    missing = []
    if not docker:
        missing.append("docker")
    if not toolkit:
        missing.append("nvidia-container-toolkit")
    return Result(
        "容器运行时",
        WARN,
        "未检测到：" + "、".join(missing),
        "需要用容器跑 TensorRT/DeepStream 时安装 Docker 与 NVIDIA Container Toolkit",
    )


def check_memory(ctx: Context) -> Result:
    sysname, _, _ = ctx.uname()
    if sysname != "Linux":
        return Result("内存", SKIP, "非 Linux 环境")
    m = ctx.metrics()
    total, avail = m.get("mem_total_mb"), m.get("mem_avail_mb")
    if not total:
        return Result("内存", WARN, "无法读取 /proc/meminfo")
    detail = f"总计 {total / 1024.0:.1f} GiB，可用 {0 if avail is None else avail / 1024.0:.1f} GiB"
    if total < 4096:
        return Result("内存", WARN, detail, "内存偏小，运行大模型前先确认模型体积与量化档位")
    return Result("内存", PASS, detail)


def check_disk(ctx: Context) -> Result:
    sysname, _, _ = ctx.uname()
    if sysname != "Linux":
        return Result("根分区磁盘", SKIP, "非 Linux 环境")
    m = ctx.metrics()
    total, free = m.get("disk_total_gb"), m.get("disk_free_gb")
    if total is None or free is None:
        return Result("根分区磁盘", WARN, "无法读取磁盘使用情况")
    detail = f"总计 {total:.1f} GiB，可用 {free:.1f} GiB（{free / total * 100:.0f}%）" if total else f"可用 {free:.1f} GiB"
    if free < 5 or (total and free / total < 0.10):
        return Result("根分区磁盘", WARN, detail, "磁盘剩余不足，模型权重与镜像容易把盘写满")
    return Result("根分区磁盘", PASS, detail)


CHECKS = [
    check_platform,
    check_jetpack,
    check_cuda,
    check_cudnn,
    check_tensorrt,
    check_deepstream,
    check_holoscan,
    check_gpu,
    check_monitor_tools,
    check_container,
    check_memory,
    check_disk,
]


def run_all(ctx: Optional[Context] = None) -> List[Result]:
    ctx = ctx or Context()
    return [check(ctx) for check in CHECKS]


def summarize(results: Sequence[Result]) -> Dict[str, int]:
    counts = {PASS: 0, WARN: 0, FAIL: 0, SKIP: 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    return counts


def build_report(results: Sequence[Result], hostname: str, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now()
    return {
        "tool": "edge-env-doctor",
        "version": __version__,
        "hostname": hostname,
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "summary": summarize(results),
        "checks": [
            {"name": r.name, "status": r.status, "detail": r.detail, "hint": r.hint}
            for r in results
        ],
    }
