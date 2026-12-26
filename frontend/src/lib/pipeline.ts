// 把 LangGraph 的 updates 流整理成前端要渲染的「步骤视图」。
// 这里只做纯数据转换，不碰网络和 React，方便单独核对每个节点的展示结果。

export type UpdateRecord = Record<string, unknown>;

export interface NodeEvent {
  id: number;
  node: string;
  // 节点被跳过时（上游已 FAILED）写回为空，LangGraph 会给出 null 或 {}，统一记成 null
  update: UpdateRecord | null;
}

export type StepStatus = "pending" | "active" | "done" | "failed" | "skipped";

export interface StepField {
  key: string;
  label: string;
  value: string;
  tone: "normal" | "danger";
}

export interface StepView {
  key: string;
  title: string;
  nodeName: string;
  status: StepStatus;
  fields: StepField[];
  raw: UpdateRecord | null;
}

export interface WorkflowResult {
  runId: string | null;
  stage: string;
  scriptChars: number;
  designSource: string;
  scriptPath: string | null;
  videoSpecPath: string | null;
  projectPath: string | null;
  projectStatePath: string | null;
  outputPath: string | null;
  sceneCount: number;
  errors: string[];
}

export const MAX_SCRIPT_CHARS = 20000;

interface NodeSpec {
  node: string;
  title: string;
}

// 与 application/workflow.py 里 add_node 的顺序一一对应：
// 固定主干 → validate 之后二选一的分支 → 最后保存状态快照
const LEADING_STEPS: NodeSpec[] = [
  { node: "initialize_run", title: "初始化运行" },
  { node: "save_script", title: "保存口播稿" },
  { node: "prepare_design", title: "准备设计" },
  { node: "generate_video_spec", title: "生成视频规格" },
  { node: "begin_project_build", title: "准备搭建工程" },
  { node: "build_video_project", title: "搭建视频工程" },
  { node: "validate_demo_outputs", title: "校验产出" },
];

const RENDER_STEP: NodeSpec = { node: "render_demo", title: "渲染出片" };
const FAIL_STEP: NodeSpec = { node: "fail_demo", title: "失败收尾" };
// 还没走到分支时的占位行：校验之后只会进入 render_demo 或 fail_demo 其中一条
const BRANCH_PLACEHOLDER: NodeSpec = {
  node: "render_demo / fail_demo",
  title: "渲染出片 或 失败收尾",
};
const FINAL_STEP: NodeSpec = { node: "save_project_state", title: "保存状态快照" };

const KNOWN_NODES = new Set(
  [...LEADING_STEPS, RENDER_STEP, FAIL_STEP, FINAL_STEP].map((spec) => spec.node),
);

const FIELD_LABELS: Record<string, string> = {
  stage: "阶段",
  design_source: "设计来源",
  scene_count: "场景数",
  run_id: "run_id",
  script_path: "口播稿",
  video_spec_path: "视频规格",
  project_path: "视频工程",
  project_state_path: "状态快照",
  output_path: "成片",
  errors: "错误",
};

const FIELD_ORDER = Object.keys(FIELD_LABELS);

// script 是整篇口播稿、thread_id 是框架线程标识，都不适合铺在步骤行里
const HIDDEN_FIELDS = new Set(["script", "thread_id"]);

export function isRecord(value: unknown): value is UpdateRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

// 与后端 Pydantic 的长度校验口径一致：按 Unicode 码点计数
export function countChars(text: string): number {
  return Array.from(text.trim()).length;
}

// 把 Windows 绝对路径 ...\var\runs\<run_id>\xxx 收成仓库相对路径，展示更短也更稳
function shortenPath(value: string): string {
  const match = /(var[\\/]runs[\\/].*)$/.exec(value);
  return match ? match[1].replace(/\\/g, "/") : value;
}

function formatField(key: string, value: unknown): StepField | null {
  const label = FIELD_LABELS[key] ?? key;

  if (value === null || value === undefined) {
    return null;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return null;
    }
    const text = value
      .map((item) => (typeof item === "string" ? item : JSON.stringify(item)))
      .join("；");
    return { key, label, value: text, tone: key === "errors" ? "danger" : "normal" };
  }
  if (typeof value === "object") {
    if (Object.keys(value).length === 0) {
      return null;
    }
    return { key, label, value: JSON.stringify(value), tone: "normal" };
  }
  if (typeof value === "string") {
    if (value.length === 0) {
      return null;
    }
    const text = key.endsWith("_path") ? shortenPath(value) : value;
    return { key, label, value: text, tone: value === "FAILED" ? "danger" : "normal" };
  }
  return { key, label, value: String(value), tone: "normal" };
}

export function summarizeUpdate(update: UpdateRecord | null): StepField[] {
  if (!update) {
    return [];
  }

  const keys = Object.keys(update).filter((key) => !HIDDEN_FIELDS.has(key));
  // 先按约定的阅读顺序排，没登记的新字段按后端返回顺序接在后面
  keys.sort((a, b) => {
    const orderA = FIELD_ORDER.indexOf(a);
    const orderB = FIELD_ORDER.indexOf(b);
    return (
      (orderA === -1 ? FIELD_ORDER.length : orderA) -
      (orderB === -1 ? FIELD_ORDER.length : orderB)
    );
  });

  const fields: StepField[] = [];
  for (const key of keys) {
    const field = formatField(key, update[key]);
    if (field) {
      fields.push(field);
    }
  }
  return fields;
}

function statusOf(event: NodeEvent | undefined): StepStatus {
  if (!event) {
    return "pending";
  }
  if (!event.update || Object.keys(event.update).length === 0) {
    return "skipped";
  }
  return event.update.stage === "FAILED" ? "failed" : "done";
}

export function buildSteps(events: NodeEvent[], running: boolean): StepView[] {
  // 同一节点只认最后一条事件（理论上每个节点只跑一次，取最后一条更稳）
  const lastByNode = new Map<string, NodeEvent>();
  const extraNodes: string[] = [];
  for (const event of events) {
    if (!lastByNode.has(event.node) && !KNOWN_NODES.has(event.node)) {
      extraNodes.push(event.node);
    }
    lastByNode.set(event.node, event);
  }

  // 分支行哪个节点先出现就显示哪个，都还没出现时用占位标题
  const branchSpec: NodeSpec = lastByNode.has(RENDER_STEP.node)
    ? RENDER_STEP
    : lastByNode.has(FAIL_STEP.node)
      ? FAIL_STEP
      : BRANCH_PLACEHOLDER;

  const specs: Array<NodeSpec & { key: string }> = [
    ...LEADING_STEPS.map((spec) => ({ ...spec, key: spec.node })),
    // 分支行用固定的 key，避免占位行切换成 render_demo/fail_demo 时整行重建
    { ...branchSpec, key: "branch" },
    { ...FINAL_STEP, key: FINAL_STEP.node },
    ...extraNodes.map((node) => ({ node, title: node, key: node })),
  ];

  const steps: StepView[] = specs.map((spec) => {
    const event = lastByNode.get(spec.node);
    return {
      key: spec.key,
      title: spec.title,
      nodeName: spec.node,
      status: statusOf(event),
      fields: summarizeUpdate(event?.update ?? null),
      raw: event?.update ?? null,
    };
  });

  if (running) {
    const activeIndex = steps.findIndex((step) => step.status === "pending");
    if (activeIndex !== -1) {
      steps[activeIndex] = { ...steps[activeIndex], status: "active" };
    }
  }

  return steps;
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asStringList(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.filter((item): item is string => typeof item === "string");
}

function asPath(value: unknown): string | null {
  const text = asString(value);
  return text ? shortenPath(text) : null;
}

// 把 threads.getState 返回的 values 收成「本次产出」面板要展示的字段
export function readResult(values: Record<string, unknown>): WorkflowResult {
  const script = typeof values.script === "string" ? values.script : "";
  return {
    runId: asString(values.run_id),
    stage: asString(values.stage) ?? "UNKNOWN",
    scriptChars: countChars(script),
    designSource: asString(values.design_source) ?? "default",
    scriptPath: asPath(values.script_path),
    videoSpecPath: asPath(values.video_spec_path),
    projectPath: asPath(values.project_path),
    projectStatePath: asPath(values.project_state_path),
    outputPath: asPath(values.output_path),
    sceneCount: typeof values.scene_count === "number" ? values.scene_count : 0,
    errors: asStringList(values.errors),
  };
}
