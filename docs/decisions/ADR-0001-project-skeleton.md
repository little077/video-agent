# ADR-0001：项目骨架初始化

- 日期：2026-12-05
- 状态：Accepted

## 背景

计划开发一个 agent 项目：输入中文口播稿，自动完成“理解口播稿 → 规划视频场景 → 生成配音与视频工程 → 检查 → 渲染输出 MP4”，产出 PPT 风格的动画视频。项目的重点是实践 agent 工作流：多步骤编排、工具调用、结构化输出、校验与重试。开发在本地 Windows 环境进行，使用 Python。

## 决策

1. 使用 uv 管理 Python 项目并按包结构初始化：`uv init --package --name AI-video-Agent --python 3.13 --vcs none`
2. 采用 src 布局的包结构（--package）
3. Python 版本：3.13（requires-python >= 3.13，写入 .python-version）
4. 暂不初始化版本控制（--vcs none）

## 原因与取舍

- uv：本机已安装 uv 0.7.22 与 Python 3.13.16（由 mise 管理）。uv 统一管理解释器与依赖、速度快、锁文件可靠，比 pip/venv 手工流程省心。
- --package（src 布局）：项目会拆成多个模块（编排、LLM 调用、TTS、渲染、检查），包结构便于拆分、测试与复用；默认 app 模板（单 main.py）只适合小脚本。
- --python 3.13：与本地解释器一致，显式声明避免环境歧义。
- --vcs none：暂时不建 git 仓库；后续建议尽快 git init，便于用提交历史配合决策记录复盘。
- 名称规范化：uv 将项目名规范为 ai-video-agent（PEP 503），Python 包名相应为 ai_video_agent（PEP 8），属于正常行为。

## 备选方案（未采用）

- pip + venv：依赖与解释器管理分散，操作繁琐。
- Poetry / Conda：功能可以，但本机已有 uv，uv 在速度与一体化管理上更省心。
- 默认 app 模板：无法满足多模块拆分需求。

## 影响

- 生成 pyproject.toml（hatchling 构建后端）、入口脚本 ai-video-agent = ai_video_agent:main、README.md、.python-version、src/ai_video_agent/__init__.py。
- 暂无第三方依赖与 git 仓库，后续迭代按需添加并补记决策。
