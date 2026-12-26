import { Client } from "@langchain/langgraph-sdk";

const rawUrl: string =
  import.meta.env.VITE_AGENT_SERVER_URL || "http://localhost:2024";

// 去掉结尾的斜杠，拼 /ok 或交给 SDK 时不会出现双斜杠
export const AGENT_SERVER_URL = rawUrl.replace(/\/+$/, "");

// 和 langgraph.json 里 graphs 的键保持一致（也可以在 frontend/.env 里用 VITE_AGENT_GRAPH_ID 覆盖）
export const AGENT_GRAPH_ID: string =
  import.meta.env.VITE_AGENT_GRAPH_ID || "video_workflow";

// 本地 dev server 没有鉴权，apiKey 传 null 就不会带 Authorization 头
export const client = new Client({ apiUrl: AGENT_SERVER_URL, apiKey: null });

// 探活：/ok 是 Agent Server 的健康检查接口，返回 {"ok": true} 表示服务可用
export async function checkServerHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const response = await fetch(`${AGENT_SERVER_URL}/ok`, { signal });
    if (!response.ok) {
      return false;
    }
    const data = (await response.json()) as { ok?: boolean };
    return data.ok === true;
  } catch {
    return false;
  }
}

// langgraph dev 启动时会为 langgraph.json 里的每张图建一个默认 assistant，
// 提交 run 时需要它的 assistant_id
export async function findAssistantId(): Promise<string> {
  const assistants = await client.assistants.search({
    graphId: AGENT_GRAPH_ID,
  });
  const assistant = assistants[0];
  if (!assistant) {
    throw new Error(
      `服务上没有找到图「${AGENT_GRAPH_ID}」的 assistant，请确认 langgraph.json 里的图名与 VITE_AGENT_GRAPH_ID 一致`,
    );
  }
  return assistant.assistant_id;
}
