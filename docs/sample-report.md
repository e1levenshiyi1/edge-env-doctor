> 说明：以下为使用测试夹具（模拟 AGX Orin 环境）生成的格式示例，非真机实测结果。

# 边缘 AI 设备环境自检报告

- 生成时间：2026-12-20 20:59:33
- 主机名：`lab010`
- 工具版本：edge-env-doctor 0.1.0
- 汇总：12 PASS · 0 WARN · 0 FAIL · 0 SKIP

| 检查项 | 状态 | 详情 | 处理建议 |
| --- | --- | --- | --- |
| 运行平台 | PASS | Jetson Linux L4T R38.2.0 (aarch64)，NVIDIA Jetson AGX Orin Developer Kit | - |
| JetPack / L4T | PASS | L4T R38.2.0（对应 JetPack 7.x） | - |
| CUDA Toolkit | PASS | 13.2（/usr/bin/nvcc） | - |
| cuDNN | PASS | 9.14.0（头文件版本） | - |
| TensorRT | PASS | dpkg: libnvinfer10 10.13.0.35-1+cuda13.2 | - |
| DeepStream | PASS | dpkg: deepstream-7.1 7.1.0-1 | - |
| Holoscan | PASS | dpkg: holoscan 4.6.0 | - |
| GPU 驱动 | PASS | NVIDIA Orin, 570.00, 61034 MiB | - |
| 监控工具 | PASS | 可用：tegrastats、jtop | - |
| 容器运行时 | PASS | docker 可用；nvidia-container-toolkit 1.17.8-1 | - |
| 内存 | PASS | 总计 32.0 GiB，可用 20.0 GiB | - |
| 根分区磁盘 | PASS | 总计 200.0 GiB，可用 80.0 GiB（40%） | - |

> 由 edge-env-doctor 生成；PASS 通过，WARN 需确认，FAIL 需处理，SKIP 为不适用项。
