import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

# 项目根目录：本文件在 src/ai_video_agent/infrastructure/ 下，parents[0]=infrastructure，parents[1]=ai_video_agent，parents[2]=src，parents[3]=项目根
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# 每次运行的落盘根目录：统一放在 var/runs 下，不和项目根、workspace 混在一起
RUNS_ROOT = PROJECT_ROOT / "var" / "runs"

# 视频工程技能的源文档：指导视频工程生成的 SKILL.md
VIDEO_PROJECT_SKILL_SOURCE = PROJECT_ROOT / "workspace" / "skills" / "video-project" / "SKILL.md"


@dataclass(frozen=True)
class RunPaths:
    """一次业务运行会用到的全部路径。"""

    root: Path                # 本次业务运行的根目录：var/runs/<run_id>，下面所有路径都挂在它下面
    script: Path              # 口播稿落盘文件（script.md）：用户输入的文字，分镜/字幕/配音的唯一源头
    state: Path               # 工作流状态快照（project-state.json）：记录阶段、错误、产物路径，用于断点续跑
    design: Path              # 设计规范文件（design.md）：默认设计与自定义覆盖合并后的最终设计
    video_spec: Path          # 视频规格文件（video-spec.md）：设计阶段产出的文字清单，含每幕口播、画面意图、文字元素、时长
    video_project: Path       # 视频工程目录（video-project/）：Agent 生成的 HyperFrames 工程文件都写在这里
    preview: Path             # 工程预览输出文件：video-project/output/preview.txt
    skills: Path              # 本次运行的技能目录（skills/）：给 Agent 只读使用
    video_project_skill: Path # video-project 技能文档副本：从 VIDEO_PROJECT_SKILL_SOURCE 复制到 skills/video-project/SKILL.md


# run_id 只允许字母、数字、下划线和短横线，挡掉 /、\、.. 等会逃出 RUNS_ROOT 的写法
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def create_run_id() -> str:
    """创建业务目录所需要的 run_id；注意它不是 Agent Server 中的 run_id。"""
    return uuid.uuid4().hex


def resolve_run_paths(run_id: str) -> RunPaths:
    """只允许解析程序中生成的 run_id，防止路径逃逸。"""
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(f"非法 run_id：{run_id!r}")

    root = RUNS_ROOT / run_id
    skills = root / "skills"
    video_project = root / "video-project"
    return RunPaths(
        root=root,
        script=root / "script.md",
        state=root / "project-state.json",
        design=root / "design.md",
        video_spec=root / "video-spec.md",
        video_project=video_project,
        preview=video_project / "output" / "preview.txt",
        skills=skills,
        video_project_skill=skills / "video-project" / "SKILL.md",
    )


def prepare(run_id: str) -> RunPaths:
    """准备一次业务运行的目录：创建运行根目录，并复制视频工程技能文档。"""

    # 先解析并校验 run_id，非法 run_id 会在这里直接抛错，避免创建出逃逸目录
    paths = resolve_run_paths(run_id)

    # 业务目录已存在说明该 run_id 被重复使用，直接报错，避免覆盖上一轮的运行产物
    if paths.root.exists():
        raise FileExistsError(f"业务目录已存在：{paths.root}")

    # 技能文档是 Agent 生成视频工程的依据，源文件缺失时无法准备本次运行
    if not VIDEO_PROJECT_SKILL_SOURCE.is_file():
        raise FileNotFoundError(f"缺少视频工程 Skill：{VIDEO_PROJECT_SKILL_SOURCE}")

    # 创建本次运行的根目录；复制技能文档前先确保副本所在的父目录存在
    paths.root.mkdir(parents=True)
    paths.video_project_skill.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(VIDEO_PROJECT_SKILL_SOURCE, paths.video_project_skill)

    return paths
