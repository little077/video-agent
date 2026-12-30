import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  AGENT_GRAPH_ID,
  AGENT_SERVER_URL,
  checkServerHealth,
  client,
  findAssistantId,
} from "./lib/agentServer";
import {
  MAX_SCRIPT_CHARS,
  buildSteps,
  countChars,
  isRecord,
  parseUpdatesChunk,
  readResult,
} from "./lib/pipeline";
import type {
  DesignChoice,
  NodeEvent,
  StepStatus,
  StepView,
  UpdateRecord,
  WorkflowResult,
} from "./lib/pipeline";
import { CUSTOM_DESIGN_EXAMPLE, SAMPLE_SCRIPT } from "./sampleScript";

type RunPhase =
  | "idle"
  | "preparing"
  | "running"
  | "waiting"
  | "completed"
  | "failed"
  | "error";

type ServerStatus = "checking" | "online" | "offline";

const STEP_STATUS_TEXT: Record<StepStatus, string> = {
  pending: "待执行",
  active: "运行中",
  waiting: "等待选择",
  done: "完成",
  failed: "失败",
  skipped: "已跳过",
};

const RUN_STATUS_TEXT: Record<RunPhase, string> = {
  idle: "等待提交口播稿",
  preparing: "正在创建任务",
  running: "工作流运行中",
  waiting: "等待选择设计风格",
  completed: "运行完成",
  failed: "流程失败",
  error: "运行中断",
};

interface StreamOutcome {
  error: string | null;
  endStatus: string | null;
  interrupted: boolean;
  choice: DesignChoice | null;
}

// 首次提交和中断恢复各开一段 run 流，消费方式相同：
// updates 里的节点写回交给 onNodes 追加步骤，__interrupt__ 抽成选择请求
async function consumeRunStream(
  stream: AsyncIterable<{ event: string; data: unknown }>,
  onNodes: (nodes: Array<{ node: string; update: UpdateRecord | null }>) => void,
): Promise<StreamOutcome> {
  let error: string | null = null;
  let endStatus: string | null = null;
  let interrupted = false;
  let choice: DesignChoice | null = null;

  for await (const chunk of stream) {
    if (chunk.event === "updates") {
      const parsed = parseUpdatesChunk(chunk.data);
      if (parsed.nodes.length > 0) {
        onNodes(parsed.nodes);
      }
      if (parsed.interrupted) {
        interrupted = true;
        choice = parsed.choice ?? choice;
      }
    } else if (chunk.event === "error") {
      const data = isRecord(chunk.data) ? chunk.data : {};
      const message = data.message ?? data.error;
      error = typeof message === "string" && message.length > 0 ? message : "工作流运行出错";
    } else if (chunk.event === "end") {
      const data = isRecord(chunk.data) ? chunk.data : {};
      endStatus = typeof data.status === "string" ? data.status : null;
    }
  }

  return { error, endStatus, interrupted, choice };
}

const SERVER_STATUS_TEXT: Record<ServerStatus, string> = {
  checking: "检查中",
  online: "已连接",
  offline: "未连接",
};

function formatDuration(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function describeError(error: unknown): string {
  if (error instanceof TypeError) {
    return `连不上 Agent Server（${AGENT_SERVER_URL}）。请在项目根目录先运行 uv run langgraph dev，确认服务就绪后再点「开始生成」。`;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return String(error);
}

function CheckIcon() {
  return (
    <svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true">
      <path
        d="M2.2 6.4 4.9 9l4.9-5.6"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function CrossIcon() {
  return (
    <svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true">
      <path
        d="M2.8 2.8l6.4 6.4M9.2 2.8 2.8 9.2"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

function StepItem({ step, index }: { step: StepView; index: number }) {
  const rawText = step.raw ? JSON.stringify(step.raw, null, 2) : null;

  return (
    <li
      className={`step step--${step.status}`}
      aria-current={step.status === "active" ? "step" : undefined}
    >
      <span className="step__marker" aria-hidden="true">
        {step.status === "done" && <CheckIcon />}
        {step.status === "failed" && <CrossIcon />}
      </span>
      <div className="step__head">
        <span className="step__index" aria-hidden="true">
          {String(index + 1).padStart(2, "0")}
        </span>
        <h3 className="step__title">{step.title}</h3>
        <code className="step__node">{step.nodeName}</code>
        <span className="step__status">{STEP_STATUS_TEXT[step.status]}</span>
      </div>

      {step.fields.length > 0 && (
        <dl className="step__fields">
          {step.fields.map((field) => (
            <div
              className={`kv${field.tone === "danger" ? " kv--danger" : ""}`}
              key={field.key}
            >
              <dt>{field.label}</dt>
              <dd>{field.value}</dd>
            </div>
          ))}
        </dl>
      )}

      {step.fields.length > 0 && rawText && (
        <details className="step__raw">
          <summary>原始写回数据</summary>
          <pre>{rawText}</pre>
        </details>
      )}
    </li>
  );
}

function ResultPanel({
  result,
  threadId,
}: {
  result: WorkflowResult;
  threadId: string | null;
}) {
  const rows: Array<{ label: string; value: string | null; tone?: "mono" | "path" }> = [
    { label: "run_id", value: result.runId, tone: "mono" },
    { label: "线程 ID", value: threadId, tone: "mono" },
    { label: "设计来源", value: result.designSource, tone: "mono" },
    { label: "场景数", value: String(result.sceneCount), tone: "mono" },
    { label: "口播字数", value: `${result.scriptChars} 字`, tone: "mono" },
    { label: "口播稿", value: result.scriptPath, tone: "path" },
    { label: "设计规范", value: result.designPath, tone: "path" },
    { label: "视频规格", value: result.videoSpecPath, tone: "path" },
    { label: "视频工程", value: result.projectPath, tone: "path" },
    { label: "状态快照", value: result.projectStatePath, tone: "path" },
    { label: "成片输出", value: result.outputPath, tone: "path" },
  ];
  const failed = result.stage === "FAILED";

  return (
    <section className="result" aria-labelledby="result-title">
      <div className="result__head">
        <h3 className="result__title" id="result-title">
          本次产出
        </h3>
        <span className={`stage-chip${failed ? " stage-chip--failed" : ""}`}>
          {result.stage}
        </span>
      </div>

      <dl className="result__grid">
        {rows.map((row) => (
          <div className="result__row" key={row.label}>
            <dt>{row.label}</dt>
            <dd className={row.value ? (row.tone ?? "") : "is-empty"}>
              {row.value ?? "未生成"}
            </dd>
          </div>
        ))}
      </dl>

      {result.errors.length > 0 && (
        <div className="result__errors" role="alert">
          <h4>错误记录</h4>
          <ul>
            {result.errors.map((message, index) => (
              <li key={index}>{message}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [script, setScript] = useState(SAMPLE_SCRIPT);
  const [phase, setPhase] = useState<RunPhase>("idle");
  const [events, setEvents] = useState<NodeEvent[]>([]);
  const [threadId, setThreadId] = useState<string | null>(null);
  const [result, setResult] = useState<WorkflowResult | null>(null);
  const [choice, setChoice] = useState<DesignChoice | null>(null);
  const [designChoice, setDesignChoice] = useState<"default" | "custom">("default");
  const [customDesign, setCustomDesign] = useState(CUSTOM_DESIGN_EXAMPLE);
  const [designError, setDesignError] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking");

  const eventIdRef = useRef(0);
  const inFlightRef = useRef(false);
  const assistantIdRef = useRef<string | null>(null);

  // streaming：当前有 run 流在跑；busy：整个任务占着界面（含中断等用户选择）
  const streaming = phase === "preparing" || phase === "running";
  const busy = streaming || phase === "waiting";
  const charCount = countChars(script);
  const tooLong = charCount > MAX_SCRIPT_CHARS;
  const canSubmit = !busy && charCount > 0 && !tooLong;
  const steps = buildSteps(events, streaming, phase === "waiting");
  const showIntro =
    events.length === 0 && !busy && phase !== "failed" && phase !== "completed";
  const buttonLabel =
    phase === "preparing"
      ? "正在连接服务…"
      : phase === "running"
        ? "生成中…"
        : phase === "waiting"
          ? "等待选择…"
          : "开始生成";
  const serverAddress = AGENT_SERVER_URL.replace(/^https?:\/\//, "");

  const pushNodeEvents = (nodes: Array<{ node: string; update: UpdateRecord | null }>) => {
    const additions: NodeEvent[] = nodes.map(({ node, update }) => {
      eventIdRef.current += 1;
      return { id: eventIdRef.current, node, update };
    });
    setEvents((previous) => [...previous, ...additions]);
  };

  // 一段 run 流结束后的统一收尾：读取最新状态，再决定「等选择 / 出错 / 完成 / 失败」
  const finishRun = async (thread: string, startedAtMs: number, outcome: StreamOutcome) => {
    let summary: WorkflowResult | null = null;
    try {
      const state = await client.threads.getState(thread);
      if (isRecord(state.values)) {
        summary = readResult(state.values);
        setResult(summary);
      }
    } catch {
      // 读最终状态失败时不覆盖流里的错误，交给下面统一提示
    }

    setElapsed(Math.floor((Date.now() - startedAtMs) / 1000));

    // 中断时 end 事件的 status 仍是 success，必须先认 __interrupt__ 再判正常收尾
    if (outcome.interrupted) {
      if (outcome.choice) {
        setChoice(outcome.choice);
        setPhase("waiting");
      } else {
        setErrorMessage("工作流暂停了，但没有读到可识别的选择请求，请重新点「开始生成」再试一次。");
        setPhase("error");
      }
      return;
    }
    if (outcome.error || (outcome.endStatus !== null && outcome.endStatus !== "success")) {
      setErrorMessage(
        outcome.error ??
          `运行没有正常结束（状态：${outcome.endStatus}），请重新点「开始生成」再试一次。`,
      );
      setPhase("error");
      return;
    }
    if (summary === null) {
      setErrorMessage("工作流已经结束，但没有读到最终状态，请重新点「开始生成」再试一次。");
      setPhase("error");
      return;
    }
    setPhase(summary.stage === "FAILED" ? "failed" : "completed");
  };

  // 每 15 秒探活一次，页面一打开也立刻探一次
  useEffect(() => {
    let disposed = false;
    const probe = async () => {
      const healthy = await checkServerHealth(AbortSignal.timeout(4000));
      if (!disposed) {
        setServerStatus(healthy ? "online" : "offline");
      }
    };
    void probe();
    const timer = window.setInterval(() => void probe(), 15000);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, []);

  // 运行期间每秒刷新一次用时
  useEffect(() => {
    if (startedAt === null || (phase !== "preparing" && phase !== "running")) {
      return;
    }
    const tick = () => setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [phase, startedAt]);

  const handleStart = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (inFlightRef.current) {
      return;
    }
    const submitted = script.trim();
    if (submitted.length === 0 || countChars(submitted) > MAX_SCRIPT_CHARS) {
      return;
    }

    inFlightRef.current = true;
    const startedAtMs = Date.now();
    eventIdRef.current = 0;
    setPhase("preparing");
    setEvents([]);
    setThreadId(null);
    setResult(null);
    setChoice(null);
    setDesignChoice("default");
    setCustomDesign(CUSTOM_DESIGN_EXAMPLE);
    setDesignError(null);
    setErrorMessage(null);
    setElapsed(0);
    setStartedAt(startedAtMs);

    try {
      const assistantId = await findAssistantId();
      assistantIdRef.current = assistantId;
      const thread = await client.threads.create();
      setThreadId(thread.thread_id);
      setPhase("running");

      const stream = client.runs.stream(thread.thread_id, assistantId, {
        input: { script: submitted },
        streamMode: "updates",
      });
      const outcome = await consumeRunStream(stream, pushNodeEvents);
      await finishRun(thread.thread_id, startedAtMs, outcome);
    } catch (error) {
      setElapsed(Math.floor((Date.now() - startedAtMs) / 1000));
      setErrorMessage(describeError(error));
      setPhase("error");
    } finally {
      inFlightRef.current = false;
    }
  };

  // 中断后恢复：resume 的值会作为 user_choice 节点的写回并入状态，
  // 默认设计只提交 design_source；自定义设计还要提交 design_markdown 覆盖白名单字段
  const handleConfirmChoice = async () => {
    const thread = threadId;
    const assistantId = assistantIdRef.current;
    if (!thread || !assistantId || phase !== "waiting" || inFlightRef.current) {
      return;
    }
    const markdown = customDesign.trim();
    if (designChoice === "custom" && markdown.length === 0) {
      setDesignError("自定义设计必须填写 design_markdown，只写需要覆盖的允许字段。");
      return;
    }
    const payload =
      designChoice === "default"
        ? { design_source: "default" }
        : { design_source: "custom", design_markdown: markdown };

    inFlightRef.current = true;
    const startedAtMs = startedAt ?? Date.now();
    setErrorMessage(null);
    setDesignError(null);
    setPhase("running");

    try {
      const stream = client.runs.stream(thread, assistantId, {
        command: { resume: payload },
        streamMode: "updates",
      });
      const outcome = await consumeRunStream(stream, pushNodeEvents);
      // 不合法的答案会被执行器拒绝且不写入状态，线程仍停在 user_choice 中断上：
      // 回到 waiting 并保留已填内容，改完 Markdown 可以直接再次提交
      if (outcome.error) {
        const state = await client.threads.getState(thread).catch(() => null);
        if (isRecord(state?.values) && state.values.stage === "WAITING_FOR_DESIGN") {
          setElapsed(Math.floor((Date.now() - startedAtMs) / 1000));
          setDesignError(outcome.error);
          setPhase("waiting");
          return;
        }
      }
      await finishRun(thread, startedAtMs, outcome);
    } catch (error) {
      setElapsed(Math.floor((Date.now() - startedAtMs) / 1000));
      setErrorMessage(describeError(error));
      setPhase("error");
    } finally {
      inFlightRef.current = false;
    }
  };

  return (
    <div className="page">
      <header className="masthead">
        <div className="brand">
          <span className="brand__mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="22" height="22">
              <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" />
              <circle cx="18.5" cy="5" r="2.2" fill="var(--signal)" />
            </svg>
          </span>
          <div className="brand__text">
            <h1 className="brand__name">AI Video Agent</h1>
            <p className="brand__sub">从口播稿到视频工程的生成工作流</p>
          </div>
        </div>

        <div
          className={`server-chip server-chip--${serverStatus}`}
          title={`Agent Server：${AGENT_SERVER_URL}（在项目根目录运行 uv run langgraph dev 启动）`}
        >
          <span className="server-chip__dot" aria-hidden="true" />
          <span>{SERVER_STATUS_TEXT[serverStatus]}</span>
          <code>{serverAddress}</code>
        </div>
      </header>

      <main className="workspace">
        <form className="composer" onSubmit={handleStart}>
          <div className="composer-head">
            <label className="composer-label" htmlFor="script-input">
              口播稿
            </label>
            <button
              type="button"
              className="ghost-btn"
              onClick={() => setScript(SAMPLE_SCRIPT)}
              disabled={busy || script === SAMPLE_SCRIPT}
            >
              载入示例
            </button>
          </div>

          <div className="sheet">
            <textarea
              id="script-input"
              className="sheet__input"
              value={script}
              onChange={(event) => setScript(event.target.value)}
              placeholder="把口播稿贴进来，例如一段故事或一段旁白……"
              aria-describedby="script-hint"
              aria-invalid={tooLong}
              spellCheck={false}
            />
            <div className="sheet__meta">
              <span className={tooLong ? "counter counter--over" : "counter"}>
                {charCount.toLocaleString("zh-CN")} 字
                <span className="counter__limit">
                  {" "}
                  / 上限 {MAX_SCRIPT_CHARS.toLocaleString("zh-CN")}
                </span>
              </span>
              <span className="sheet__hint" id="script-hint">
                按去除首尾空白后的字数计
              </span>
            </div>
          </div>

          {tooLong && (
            <p className="field-error" role="alert">
              超出上限 {charCount - MAX_SCRIPT_CHARS} 字，请删减后再开始。
            </p>
          )}

          <div className="actions">
            <button
              type="submit"
              className="primary-btn"
              disabled={!canSubmit}
              data-busy={streaming}
            >
              {buttonLabel}
            </button>
            {startedAt !== null && (
              <span className="elapsed" aria-hidden="true">
                {streaming ? "已用时" : "用时"}{" "}
                <span className="mono">{formatDuration(elapsed)}</span>
              </span>
            )}
          </div>

          {phase === "waiting" && choice && (
            <div className="choice" role="group" aria-labelledby="choice-question">
              <p className="choice__eyebrow">
                <span className="choice__dot" aria-hidden="true" />
                工作流已暂停，等待你的选择
              </p>
              <h3 className="choice__question" id="choice-question">
                {choice.question}
              </h3>
              {choice.instruction && (
                <p className="choice__instruction">{choice.instruction}</p>
              )}
              <div className="choice__options">
                {choice.options.map((option) => {
                  const selected = designChoice === option.value;
                  return (
                    <button
                      key={option.value}
                      type="button"
                      className={`choice__option${selected ? " choice__option--selected" : ""}`}
                      aria-pressed={selected}
                      onClick={() => {
                        setDesignChoice(option.value === "custom" ? "custom" : "default");
                        setDesignError(null);
                      }}
                    >
                      <span className="choice__option-head">
                        <span className="choice__option-label">{option.label}</span>
                        <code className="choice__option-value">{option.value}</code>
                      </span>
                      <span className="choice__option-desc">{option.description}</span>
                    </button>
                  );
                })}
              </div>

              {designChoice === "custom" && (
                <div className="choice__custom">
                  <label className="choice__custom-label" htmlFor="custom-design">
                    自定义设计覆盖（Markdown）
                  </label>
                  <textarea
                    id="custom-design"
                    className="choice__custom-input"
                    value={customDesign}
                    onChange={(event) => setCustomDesign(event.target.value)}
                    maxLength={4000}
                    spellCheck={false}
                  />
                  <p className="choice__custom-hint">
                    只写需要覆盖的白名单字段（Canvas.safe_area / Colors / Typography /
                    Motion），其余字段继承默认设计；aspect_ratio 和 fps 不允许修改。
                  </p>
                </div>
              )}

              {designError && (
                <p className="field-error" role="alert">
                  {designError}
                </p>
              )}

              <div className="choice__actions">
                <button
                  type="button"
                  className="primary-btn choice__confirm"
                  onClick={() => void handleConfirmChoice()}
                >
                  确认设计并继续
                </button>
              </div>
            </div>
          )}

          {errorMessage && (
            <div className="notice notice--error" role="alert">
              <p className="notice__title">本次运行没有完成</p>
              <p className="notice__body">{errorMessage}</p>
            </div>
          )}

          <p className="composer-foot">
            生成前先在项目根目录启动 Agent Server（<code>uv run langgraph dev</code>
            ），页面会直连 <code>{AGENT_GRAPH_ID}</code> 图，一次完整生成通常要几分钟。
          </p>
        </form>

        <section className="pipeline" aria-labelledby="pipeline-title">
          <div className="pipeline__head">
            <h2 className="pipeline__title" id="pipeline-title">
              制作流水线
            </h2>
            <div className="run-status" data-phase={phase}>
              <span aria-live="polite">{RUN_STATUS_TEXT[phase]}</span>
              {startedAt !== null && (
                <span className="run-status__time" aria-hidden="true">
                  {streaming ? "已用时 " : "用时 "}
                  {formatDuration(elapsed)}
                </span>
              )}
            </div>
          </div>

          {showIntro && (
            <p className="pipeline__intro">
              提交口播稿后，这里会按执行顺序点亮{" "}
              <code>{AGENT_GRAPH_ID}</code>{" "}
              的每个节点，并把节点写回的关键字段摊开。DeepAgent 生成规格与工程通常要几分钟，期间留在本页即可。
            </p>
          )}

          <ol className="steps" aria-busy={streaming}>
            {steps.map((step, index) => (
              <StepItem key={step.key} step={step} index={index} />
            ))}
          </ol>

          {result && <ResultPanel result={result} threadId={threadId} />}
        </section>
      </main>
    </div>
  );
}
