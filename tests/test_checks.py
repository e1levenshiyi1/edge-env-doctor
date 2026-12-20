import unittest

from edge_env_doctor import checks
from edge_env_doctor.checks import FAIL, PASS, SKIP, WARN, build_report
from edge_env_doctor.render import render_markdown, render_text


class FakeContext:
    """模拟一台设备：文件、命令、可用二进制都由测试指定。"""

    def __init__(self, files=None, bins=None, outputs=None, metrics=None, uname=None):
        self.files = files or {}
        self.bins = set(bins or [])
        self.outputs = outputs or {}
        self._metrics = metrics or {}
        self._uname = uname or ("Linux", "aarch64", "5.15.148-tegra")
        self.hostname = "lab010"

    def uname(self):
        return self._uname

    def read(self, path):
        return self.files.get(path)

    def exists(self, path):
        return path in self.files or any(f.startswith(path.rstrip("/") + "/") for f in self.files)

    def which(self, name):
        return "/usr/bin/" + name if name in self.bins else None

    def run(self, args, timeout=15):
        return self.outputs.get(tuple(args), (127, "command not found"))

    def metrics(self):
        return dict(self._metrics)


L4T = (
    "# R38 (release), REVISION: 2.0, GCID: 39200000, BOARD: generic, EABI: aarch64, "
    "DATE: Wed Jan 14 01:22:33 UTC 2026\n"
)
CUDNN_HEADER = (
    "#define CUDNN_MAJOR 9\n#define CUDNN_MINOR 14\n#define CUDNN_PATCHLEVEL 0\n"
)
MEMINFO = "MemTotal:       32768000 kB\nMemAvailable:   20480000 kB\n"


def dpkg_out(*packages):
    return (0, "".join(p + "\n" for p in packages))


def healthy_jetson():
    outputs = {
        ("nvcc", "--version"): (0, "Cuda compilation tools, release 13.2, V13.2.51"),
        ("nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"): (
            0,
            "NVIDIA Orin, 570.00, 61034 MiB",
        ),
        ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "libnvinfer*", "tensorrt*"): dpkg_out(
            "libnvinfer10 10.13.0.35-1+cuda13.2"
        ),
        ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "deepstream-*", "deepstream*"): dpkg_out(
            "deepstream-7.1 7.1.0-1"
        ),
        ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "holoscan*"): dpkg_out("holoscan 4.6.0"),
        (
            "dpkg-query",
            "-W",
            "-f=${Package} ${Version}\n",
            "nvidia-container-toolkit*",
            "nvidia-docker2*",
        ): dpkg_out("nvidia-container-toolkit 1.17.8-1"),
    }
    files = {
        "/etc/nv_tegra_release": L4T,
        "/proc/device-tree/model": "NVIDIA Jetson AGX Orin Developer Kit\x00\n",
        "/usr/include/cudnn_version.h": CUDNN_HEADER,
        "/proc/meminfo": MEMINFO,
    }
    bins = ["nvcc", "nvidia-smi", "dpkg-query", "tegrastats", "jtop", "docker"]
    metrics = {"mem_total_mb": 32 * 1024.0, "mem_avail_mb": 20 * 1024.0, "disk_total_gb": 200.0, "disk_free_gb": 80.0}
    return FakeContext(files=files, bins=bins, outputs=outputs, metrics=metrics)


class HealthyJetsonTest(unittest.TestCase):
    def test_all_checks_pass(self):
        results = checks.run_all(healthy_jetson())
        self.assertEqual(len(results), len(checks.CHECKS))
        bad = [(r.name, r.status, r.detail) for r in results if r.status != PASS]
        self.assertEqual(bad, [])

    def test_reports_versions(self):
        by_name = {r.name: r for r in checks.run_all(healthy_jetson())}
        self.assertIn("R38.2.0", by_name["JetPack / L4T"].detail)
        self.assertIn("Jetson AGX Orin", by_name["运行平台"].detail)
        self.assertIn("13.2", by_name["CUDA Toolkit"].detail)
        self.assertIn("9.14.0", by_name["cuDNN"].detail)
        self.assertIn("10.13.0.35", by_name["TensorRT"].detail)
        self.assertIn("7.1.0", by_name["DeepStream"].detail)


class DegradedTest(unittest.TestCase):
    def test_x86_linux_skips_nvidia_stack(self):
        ctx = FakeContext(
            files={"/proc/meminfo": MEMINFO},
            uname=("Linux", "x86_64", "6.8.0-generic"),
            metrics={"mem_total_mb": 16384.0, "mem_avail_mb": 8192.0, "disk_total_gb": 500.0, "disk_free_gb": 200.0},
        )
        by_name = {r.name: r for r in checks.run_all(ctx)}
        self.assertEqual(by_name["运行平台"].status, PASS)
        for name in ("JetPack / L4T", "CUDA Toolkit", "cuDNN", "TensorRT", "DeepStream", "Holoscan", "GPU 驱动", "监控工具", "容器运行时"):
            self.assertEqual(by_name[name].status, SKIP, name)
        self.assertEqual(by_name["内存"].status, PASS)

    def test_windows_skips_everything_but_warns_platform(self):
        ctx = FakeContext(files={}, uname=("Windows", "AMD64", "10"), metrics={})
        by_name = {r.name: r for r in checks.run_all(ctx)}
        self.assertEqual(by_name["运行平台"].status, WARN)
        self.assertTrue(all(r.status == SKIP for n, r in by_name.items() if n not in ("运行平台",)))
        self.assertIn("非 Linux", render_text(list(by_name.values()), "host", "0.1.0", use_color=False))

    def test_missing_components_fail_and_resources_warn(self):
        ctx = FakeContext(
            files={"/etc/nv_tegra_release": L4T, "/proc/meminfo": "MemTotal: 2097152 kB\n"},
            bins=["dpkg-query"],
            outputs={
                ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "libcudnn*"): (1, ""),
                ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "libnvinfer*", "tensorrt*"): (1, ""),
                ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "deepstream-*", "deepstream*"): (1, ""),
                ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "holoscan*"): (1, ""),
                ("dpkg-query", "-W", "-f=${Package} ${Version}\n", "nvidia-container-toolkit*", "nvidia-docker2*"): (1, ""),
            },
            metrics={"mem_total_mb": 2048.0, "mem_avail_mb": 1024.0, "disk_total_gb": 32.0, "disk_free_gb": 2.0},
        )
        by_name = {r.name: r for r in checks.run_all(ctx)}
        for name in ("CUDA Toolkit", "cuDNN", "TensorRT", "GPU 驱动"):
            self.assertEqual(by_name[name].status, FAIL, name)
        self.assertTrue(by_name[name].hint for name in ("CUDA Toolkit", "cuDNN", "TensorRT"))
        for name in ("DeepStream", "Holoscan", "监控工具", "容器运行时", "内存", "根分区磁盘"):
            self.assertEqual(by_name[name].status, WARN, name)


class RenderTest(unittest.TestCase):
    def test_markdown_report(self):
        results = checks.run_all(healthy_jetson())
        report = build_report(results, hostname="lab010")
        md = render_markdown(report)
        self.assertTrue(md.startswith("# 边缘 AI 设备环境自检报告"))
        self.assertIn("| 运行平台 | PASS |", md)
        self.assertIn("| TensorRT | PASS |", md)
        self.assertIn("| 检查项 | 状态 | 详情 | 处理建议 |", md)
        self.assertIn("12 PASS", md)

    def test_markdown_escapes_pipe(self):
        results = [
            checks.Result("测试|项", WARN, "a | b", "hint"),
        ]
        md = render_markdown(build_report(results, hostname="h"))
        self.assertIn(r"测试\|项", md)
        self.assertIn(r"a \| b", md)


if __name__ == "__main__":
    unittest.main()
