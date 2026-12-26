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
  readResult,
} from "./lib/pipeline";
import type {
  NodeEvent,
  StepStatus,
  StepView,
  WorkflowResult,
} from "./lib/pipeline";
import { SAMPLE_SCRIPT } from "./sampleScript";

type RunPhase =
  | "idle"
  | "preparing"
  | "running"
  | "completed"
  | "failed"
  | "error";

type ServerStatus = "checking" | "online" | "offline";

const STEP_STATUS_TEXT: Record<StepStatus, string> = {
  pending: "待执行",
  active: "运行中",
  done: "完成",
  failed: "失败",
  skipped: "已跳过",
};

const RUN_STATUS_TEXT: Record<RunPhase, string> = {
  idle: "等待提交口播稿",
  preparing: "正在创建任务",
  running: "工作流运行中",
  completed: "运行完成",
  failed: "流程失败",
  error: "运行中断",
};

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
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [serverStatus, setServerStatus] = useState<ServerStatus>("checking");

  const eventIdRef = useRef(0);
  const inFlightRef = useRef(false);

  const busy = phase === "preparing" || phase === "running";
  const charCount = countChars(script);
  const tooLong = charCount > MAX_SCRIPT_CHARS;
  const canSubmit = !busy && charCount > 0 && !tooLong;
  const steps = buildSteps(events, busy);
  const showIntro =
    events.length === 0 && !busy && phase !== "failed" && phase !== "completed";
  const buttonLabel =
    phase === "preparing"
      ? "正在连接服务…"
      : phase === "running"
        ? "生成中…"
        : "开始生成";
  const serverAddress = AGENT_SERVER_URL.replace(/^https?:\/\//, "");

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
    setErrorMessage(null);
    setElapsed(0);
    setStartedAt(startedAtMs);

    try {
      const assistantId = await findAssistantId();
      const thread = await client.threads.create();
      setThreadId(thread.thread_id);
      setPhase("running");

      let streamError: string | null = null;
      let endStatus: string | null = null;
      const stream = client.runs.stream(thread.thread_id, assistantId, {
        input: { script: submitted },
        streamMode: "updates",
      });

      for await (const chunk of stream) {
        if (chunk.event === "updates") {
          const additions: NodeEvent[] = [];
          for (const [node, update] of Object.entries(chunk.data)) {
            eventIdRef.current += 1;
            additions.push({
              id: eventIdRef.current,
              node,
              update: isRecord(update) ? update : null,
            });
          }
          if (additions.length > 0) {
            setEvents((previous) => [...previous, ...additions]);
          }
        } else if (chunk.event === "error") {
          streamError = chunk.data.message || chunk.data.error || "工作流运行出错";
        } else if (chunk.event === "end") {
          endStatus = chunk.data?.status ?? null;
        }
      }

      let summary: WorkflowResult | null = null;
      try {
        const state = await client.threads.getState(thread.thread_id);
        if (isRecord(state.values)) {
          summary = readResult(state.values);
          setResult(summary);
        }
      } catch {
        // 读最终状态失败时不覆盖流里的错误，交给下面统一提示
      }

      setElapsed(Math.floor((Date.now() - startedAtMs) / 1000));

      if (streamError || (endStatus !== null && endStatus !== "success")) {
        setErrorMessage(
          streamError ??
            `运行没有正常结束（状态：${endStatus}），请重新点「开始生成」再试一次。`,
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
              data-busy={busy}
            >
              {buttonLabel}
            </button>
            {startedAt !== null && (
              <span className="elapsed" aria-hidden="true">
                {busy ? "已用时" : "用时"}{" "}
                <span className="mono">{formatDuration(elapsed)}</span>
              </span>
            )}
          </div>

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
                  {busy ? "已用时 " : "用时 "}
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

          <ol className="steps" aria-busy={busy}>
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
