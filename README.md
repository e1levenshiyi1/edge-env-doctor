# edge-env-doctor

边缘 AI 设备（Jetson AGX Orin 等）环境自检工具：一条命令检查 JetPack / L4T、CUDA、cuDNN、TensorRT、DeepStream、Holoscan、GPU 驱动、监控工具、容器运行时，以及内存和磁盘余量，并在终端、Markdown、JSON 三种格式输出结果。

纯 Python 标准库实现，**零第三方依赖**，Python 3.9+。

> 背景：在实验室 AGX Orin 上做环境验证时，逐项敲命令确认版本很费时间。这个工具把散落的检查收拢成一个命令行入口：所有组件版本、通过/警告/失败一目了然，还能把 Markdown 报告直接贴进实验记录或组会材料。

## 快速开始

```bash
# 无需安装，在仓库根目录直接运行
python -m edge_env_doctor

# 生成 Markdown 报告
python -m edge_env_doctor --report env-report.md

# JSON 输出（方便接 CI 或二次处理）
python -m edge_env_doctor --json

# 有 FAIL 项时返回退出码 1（可用于自动化流水线）
python -m edge_env_doctor --strict
```

可选：`pip install .` 后可直接使用 `edge-env-doctor` 命令。

## 选项

| 选项 | 说明 |
| --- | --- |
| `--json` | 以 JSON 输出完整报告 |
| `--report FILE.md` | 把 Markdown 报告写入文件 |
| `--strict` | 存在 FAIL 项时退出码为 1 |
| `--no-color` | 终端输出不使用颜色 |
| `--version` | 显示版本 |

## 检查项

| 检查项 | 判定方式 | 不适用时 |
| --- | --- | --- |
| 运行平台 | `platform.uname()`、`/etc/nv_tegra_release`、设备树 model | 非 Linux 记 WARN，其余项跳过 |
| JetPack / L4T | 解析 `/etc/nv_tegra_release`（如 `R38 (release), REVISION: 2.0`） | 非 Jetson 记 SKIP |
| CUDA Toolkit | `nvcc --version` 解析版本号 | 非 Jetson 记 SKIP |
| cuDNN | 读取 `cudnn_version.h` 宏，读不到再查 `dpkg-query` | 非 Jetson 记 SKIP |
| TensorRT | `dpkg-query` 查 `libnvinfer*` / `tensorrt*`，退化到 `trtexec --version` | 非 Jetson 记 SKIP |
| DeepStream | `dpkg-query` 查 `deepstream*`，退化到 `deepstream-app` | 非 Jetson 记 SKIP |
| Holoscan | `dpkg-query` 查 `holoscan*`，或 `/opt/nvidia/holoscan` 存在 | 非 Jetson 记 SKIP |
| GPU 驱动 | `nvidia-smi --query-gpu=name,driver_version,memory.total` | 非 Jetson 记 SKIP |
| 监控工具 | 是否存在 `tegrastats` / `jtop` | 非 Jetson 记 SKIP |
| 容器运行时 | `docker` 是否存在 + `nvidia-container-toolkit` 安装包 | 非 Jetson 记 SKIP |
| 内存 | `/proc/meminfo`，总内存不足 4 GiB 记 WARN | 非 Linux 记 SKIP |
| 根分区磁盘 | `shutil.disk_usage("/")`，可用 < 5 GiB 或 < 10% 记 WARN | 非 Linux 记 SKIP |

状态含义：`PASS` 通过；`WARN` 需要确认（可选组件、资源偏紧）；`FAIL` 需要处理；`SKIP` 不适用。

## 输出示例

终端（AGX Orin 上）：

```text
edge-env-doctor 0.1.0  ·  主机 lab010
----------------------------------------------------------------
运行平台       PASS  Jetson Linux L4T R38.2.0 (aarch64)，NVIDIA Jetson AGX Orin Developer Kit
JetPack / L4T  PASS  L4T R38.2.0（对应 JetPack 7.x）
CUDA Toolkit   PASS  13.2（/usr/local/cuda/bin/nvcc）
...
----------------------------------------------------------------
汇总：10 PASS · 0 WARN · 0 FAIL · 0 SKIP
```

完整 Markdown 版见 [`docs/sample-report.md`](docs/sample-report.md)（用测试夹具模拟 AGX Orin 环境生成的格式示例，不是真机实测报告；真机截图请自己跑一遍截）。

## 项目结构

```text
edge-env-doctor/
├── edge_env_doctor/
│   ├── __init__.py      # 版本号
│   ├── __main__.py      # python -m 入口
│   ├── checks.py        # Context（文件/命令/指标注入）与 12 个检查函数
│   ├── render.py        # 终端彩色文本 / Markdown 渲染
│   └── cli.py           # 参数解析与主流程
├── tests/
│   └── test_checks.py   # 用 FakeContext 模拟健康 Jetson、x86、Windows、缺组件等场景
├── docs/sample-report.md
├── pyproject.toml
└── LICENSE (MIT)
```

## 设计取舍

- **纯标准库**：目标机上不用先折腾 pip 依赖，`python -m` 就能跑。
- **检查逻辑与系统访问分离**：所有命令调用、文件读取、指标读取都通过 `Context` 对象注入；测试里换成 `FakeContext`，不碰真机也能覆盖 Jetson 完整栈、x86 主机、Windows、缺组件等场景。
- **只读**：不安装、不修改任何系统配置，只采集信息并给处理建议。
- **检查项独立**：每个检查函数只返回一个 `Result`，增删检查项不影响其他项。
- **Jetson 判断以 `/etc/nv_tegra_release` 为准**：非 Jetson 设备自动跳过 NVIDIA 栈，避免在普通电脑上一堆无意义的 FAIL。

## 测试

```bash
python -m unittest discover -s tests -v
```

## 已知限制

- JetPack 版本对应关系（L4T 主版本 → JetPack 系列）只用于提示，以 NVIDIA 官方发布说明为准。
- DeepStream / Holoscan / TensorRT 的版本优先取 `dpkg` 记录；用非 deb 方式安装时可能只能识别到可执行文件存在。
- 不主动测 GPU 算力、不跑推理，也不检查 CUDA 样例是否可编译。

## License

MIT
