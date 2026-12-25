import { setPendingRepairTarget } from "./features/answer-ui/repairTarget";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setApiToken } from "./apiToken";
import {
  callToolRun,
  archiveSession,
  cancelChatResearchRuns,
  cancelChatTurn,
  checkSearchProviderHealth,
  createNewSession,
  personalNotes,
  revokeSessionMemoryConsent,
  loadApiSnapshot,
  createToolRun,
  createRagQueryRun,
  createRagWriteRun,
  searchWechat,
  resetWechat,
  markWechatRead,
  sendChatStream,
  steerResearchRun,
  queueResearchFollowup,
  completeResearchFollowup,
  sendWechatMessage,
  sendWechatMessageStream,
  saveInteractiveState,
  loadInteractiveState
} from "./api";
import type { ChatSettings, RagSettings } from "./types";
import { clearPendingRestoreTarget, setPendingRestoreTarget } from "./features/answer-ui/restoreTarget";

const chatSettings: ChatSettings = {
  selectedRole: "auto",
  selectedMode: "auto",
  selectedModel: "flash",
  relationshipMode: "standard",
  contextMode: ""
};

const ragSettings: RagSettings = {
  retrievalMode: "hybrid",
  topK: 5,
  minScore: 0.01,
  chatTopK: 3
};

afterEach(() => {
  clearPendingRestoreTarget();
  setPendingRepairTarget(null);
});

function sseResponse(chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) {
          controller.enqueue(encoder.encode(chunk));
        }
        controller.close();
      }
    }),
    {
      status: 200,
      headers: { "Content-Type": "text/event-stream" }
    }
  );
}

describe("shared SSE transport framing", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each(["chat", "wechat"] as const)("decodes split UTF-8 and final unterminated frame for %s", async (endpoint) => {
    const raw = 'event: token\r\ndata: {"text":"中文"}\r\n\r\n'
      + 'event: done\r\ndata: {"reply":"中文","session_id":"s"}';
    const bytes = new TextEncoder().encode(raw);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new ReadableStream<Uint8Array>({
      start(controller) {
        for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
        controller.close();
      }
    }), { status: 200, headers: { "Content-Type": "text/event-stream" } })));
    const tokens: string[] = [];
    const done = vi.fn();
    const options = { ragEnabled: false, chatSettings, ragSettings };
    const handlers = { onToken: (token: string) => tokens.push(token), onDone: done };
    const response = endpoint === "chat"
      ? await sendChatStream("test", [], options, handlers)
      : await sendWechatMessageStream("test", options, handlers);
    expect(tokens).toEqual(["中文"]);
    expect(done).toHaveBeenCalledTimes(1);
    expect(response.reply).toBe("中文");
    expect(response.session_id).toBe("s");
  });
});

describe("sendChatStream", () => {
  it("reuses the same message payload when SSE falls back to non-stream chat", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 200 }))
      .mockResolvedValueOnce(new Response(
        JSON.stringify({ reply: "fallback", session_id: "session-fallback", route: {}, rag: null }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      ));
    vi.stubGlobal("fetch", fetchMock);

    const response = await sendChatStream(
      "原问题", [],
      { ragEnabled: false, chatSettings, ragSettings, attachmentIds: ["att-1"] }
    );

    expect(response.reply).toBe("fallback");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [, firstInit] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const [, secondInit] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    const payload = JSON.parse(String(firstInit.body));
    expect(JSON.parse(String(secondInit.body))).toEqual(payload);
    expect(payload.attachment_ids).toEqual(["att-1"]);
    expect(payload).not.toHaveProperty("task_intent");
  });

  it("binds repair identity to its session and consumes it even after network failure", async () => {
    const fetchMock = vi.fn().mockRejectedValueOnce(new Error("offline"))
      .mockImplementation(async () => sseResponse(['event: done\ndata: {"session_id":"s","reply":"ok"}\n\n']));
    vi.stubGlobal("fetch", fetchMock);
    const options = { ragEnabled: false, chatSettings, ragSettings, sessionId: "s" };
    setPendingRepairTarget({ id: "scene", revision: 1 }, "s");
    await expect(sendChatStream("repair", [], options, {})).rejects.toThrow();
    await sendChatStream("repair", [], options, {});
    await sendChatStream("ordinary", [], options, {});
    setPendingRepairTarget({ id: "scene", revision: 1 }, "other");
    await sendChatStream("another session", [], options, {});
    const bodies = fetchMock.mock.calls.map(([, init]) => JSON.parse(String(init.body)));
    expect(bodies[0].interactive_repair).toEqual({ id: "scene", revision: 1 });
    expect(bodies[1].interactive_repair).toEqual({ id: "scene", revision: 1 });
    expect(bodies[2].interactive_repair).toBeNull();
    expect(bodies[3].interactive_repair).toBeNull();
  });

  it("retains the provider termination reason on the returned route", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse([
      'event: token\ndata: {"text":"partial"}\n\n',
      'event: done\ndata: {"session_id":"s","reply":"partial","generation":{"status":"output_limit","finish_reason":"length"}}\n\n',
    ])));
    const response = await sendChatStream("test", [], { ragEnabled: false, chatSettings, ragSettings }, {});
    expect(response.route.generation).toEqual({ status: "output_limit", finish_reason: "length" });
  });

  it("streams reasoning separately from the answer text", async () => {
    const onReasoning = vi.fn();
    const onToken = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse([
      'event: reasoning\ndata: {"text":"先核对条件"}\n\n',
      'event: token\ndata: {"text":"最终回答"}\n\n',
      'event: done\ndata: {"session_id":"s","reply":"最终回答"}\n\n',
    ])));

    const response = await sendChatStream(
      "test", [], { ragEnabled: false, chatSettings, ragSettings }, { onReasoning, onToken }
    );

    expect(onReasoning).toHaveBeenCalledWith("先核对条件");
    expect(onToken).toHaveBeenCalledWith("最终回答");
    expect(response.reply).toBe("最终回答");
  });

  it("does not report an EOF without a terminal event as a completed answer", async () => {
    const onError = vi.fn();
    const onToken = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse(['event: token\ndata: {"text":"partial"}\n\n'])));
    await expect(sendChatStream("test", [], { ragEnabled: false, chatSettings, ragSettings }, { onError, onToken })).rejects.toThrow("连接在回答完成前中断");
    expect(onToken).toHaveBeenCalledWith("partial");
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ generation: { status: "connection_error", finish_reason: "unknown" } }));
  });

  it("returns the committed done.reply rather than streamed unpublished candidate text", async () => {
    const onDone = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse([
      'event: token\ndata: {"text":"unverified draft"}\n\n',
      'event: done\ndata: {"session_id":"s","turn_id":"t","reply":"verified final answer"}\n\n',
    ])));

    const response = await sendChatStream(
      "test", [], { ragEnabled: false, chatSettings, ragSettings }, { onDone }
    );
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ reply: "verified final answer" }));
    expect(response.reply).toBe("verified final answer");
  });

  it("returns the durable cancelled partial even when no token reached the browser", async () => {
    const onCancelled = vi.fn();
    vi.stubGlobal("fetch", vi.fn(async () => sseResponse([
      'event: session\ndata: {"session_id":"s","turn_id":"t"}\n\n',
      'event: cancelled\ndata: {"partial":"saved partial","turn_id":"t"}\n\n',
    ])));

    const response = await sendChatStream(
      "test", [], { ragEnabled: false, chatSettings, ragSettings }, { onCancelled }
    );
    expect(onCancelled).toHaveBeenCalledWith(expect.objectContaining({ partial: "saved partial" }));
    expect(response.reply).toBe("saved partial");
  });

  it("sends the chosen older version once and never on the next message", async () => {
    setPendingRestoreTarget({ id: "orders", revision: 2, title: "库存探索" });
    const fetchMock = vi.fn(async () => sseResponse(['event: done\ndata: {"session_id":"s","reply":"ok"}\n\n']));
    vi.stubGlobal("fetch", fetchMock);

    await sendChatStream("基于这个版本改", [], { ragEnabled: false, chatSettings, ragSettings }, {});
    await sendChatStream("再改一次", [], { ragEnabled: false, chatSettings, ragSettings }, {});

    const bodies = (fetchMock.mock.calls as unknown as [string, RequestInit][]).map(
      ([, init]) => JSON.parse(String(init.body))
    );
    expect(bodies[0].interactive_restore).toEqual({ id: "orders", revision: 2 });
    expect(bodies[1].interactive_restore).toBeNull();
  });

  it("stores a snapshot and reads it back for one component", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({
      component_id: "orders", revision: 2, state: { step: 7 }, updated_at: "t",
    }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);

    await saveInteractiveState("session-1", "orders", 2, { step: 7 });
    await loadInteractiveState("session-1", "orders", 2);

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toContain("/sessions/session-1/interactive-state");
    expect(calls[0][1].method).toBe("PUT");
    expect(JSON.parse(String(calls[0][1].body))).toEqual({
      component_id: "orders", revision: 2, state: { step: 7 },
    });
    expect(calls[1][0]).toContain("/sessions/session-1/interactive-state/orders?revision=2");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends supplement text and selected attachments in one idempotent request", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: "run-live" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    }));
    vi.stubGlobal("fetch", fetchMock);
    await steerResearchRun("run-live", "use the diagram", { requestId: "steer-1", attachmentIds: ["att-1"] });
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toEqual({ content: "use the diagram", request_id: "steer-1", attachment_ids: ["att-1"] });
  });

  it.each([409, 503])("replays only a transient queue receipt failure (%s)", async status => {
    const fetchMock = vi.fn(async () => new Response("failure", { status }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(completeResearchFollowup("run", "queued", "saved")).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(status === 503 ? 3 : 1);
  });

  it.each(["saved", "wrong"])("checks the exact saved queue turn after two missing receipts (%s)", async turn => {
    const snapshot = { id: "run", research_context: { conversation_queue: [
      { id: "queued", status: "completed", turn_id: turn },
      { id: "other", status: "completed", turn_id: "saved" },
    ] } };
    const fetchMock = vi.fn().mockRejectedValueOnce(new TypeError("lost")).mockRejectedValueOnce(new TypeError("lost"))
      .mockResolvedValueOnce(Response.json(snapshot));
    vi.stubGlobal("fetch", fetchMock);
    const receipt = completeResearchFollowup("run", "queued", "saved");
    if (turn === "saved") await expect(receipt).resolves.toEqual(snapshot);
    else await expect(receipt).rejects.toThrow("lost");
    expect(fetchMock.mock.calls.map(([, init]) => init?.method ?? "GET")).toEqual(["POST", "POST", "GET"]);
    expect(fetchMock.mock.calls[2][0]).toMatch(/\/research-runs\/run$/);
  });

  it("saves attachments with the queued question identity", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ id: "run-live" }), {
      status: 200, headers: { "Content-Type": "application/json" },
    }));
    vi.stubGlobal("fetch", fetchMock);
    await queueResearchFollowup("run-live", "later diagram", "queue-1", ["att-1"]);
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toEqual({ content: "later diagram", request_id: "queue-1", attachment_ids: ["att-1"] });
  });

  it("parses backend SSE events that send route and rag as direct objects", async () => {
    const tokens: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        sseResponse([
          'event: route\ndata: {"role":"march7","mode":"苏格拉底"}\n\n',
          'event: rag\ndata: {"status":"found","query":"RAG","retrieval_mode":"hybrid","reason":"","context":"","sources":"","result_count":1,"results":[],"debug":{},"attempts":[],"rewritten_query":"RAG"}\n\n',
          'event: token\ndata: {"text":"RAG"}\n\n',
          'event: token\ndata: {"text":" 是检索增强生成。"}\n\n',
          'event: usage\ndata: {"estimated":true,"output_chars":12}\n\n',
          'event: done\ndata: {"session_id":"session-1","reply":"RAG 是检索增强生成。"}\n\n'
        ])
      )
    );

    const response = await sendChatStream(
      "解释 RAG",
      [{ role: "user", content: "解释 RAG", avatarRole: "user" }],
      { ragEnabled: true, chatSettings, ragSettings },
      { onToken: (token) => tokens.push(token) }
    );

    expect(response.session_id).toBe("session-1");
    expect(response.route.role).toBe("march7");
    expect(response.rag.query).toBe("RAG");
    expect(response.reply).toBe("RAG 是检索增强生成。");
    expect(tokens).toEqual(["RAG", " 是检索增强生成。"]);
  });

  it("returns the server turn id from streaming session and done events", async () => {
    const sessions: Array<{ sessionId: string; turnId?: string; operationId?: string }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        sseResponse([
          'event: session\ndata: {"session_id":"session-turn","turn_id":"turn_abc","operation_id":"op_abc"}\n\n',
          'event: token\ndata: {"text":"ok"}\n\n',
          'event: done\ndata: {"session_id":"session-turn","turn_id":"turn_abc","reply":"ok"}\n\n'
        ])
      )
    );

    const response = await sendChatStream(
      "turn-aware",
      [],
      { ragEnabled: false, chatSettings, ragSettings },
      {
        onSession: (sessionId, meta) =>
          sessions.push({
            sessionId,
            turnId: meta?.turnId,
            operationId: meta?.operationId
          })
      }
    );

    expect(response.session_id).toBe("session-turn");
    expect(response.turn_id).toBe("turn_abc");
    expect(sessions).toEqual([
      { sessionId: "session-turn", turnId: "turn_abc", operationId: "op_abc" }
    ]);
  });

  it("delivers formal research progress before the chat session is ready", async () => {
    const progress: Array<Record<string, unknown>> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        sseResponse([
          'event: research\ndata: {"run_id":"research-1","status":"running","stage":"searching","provider_status":"","stop_reason":"","error":"","query_attempt_count":0,"selected_source_count":0,"version":1}\n\n',
          'event: session\ndata: {"session_id":"session-research","turn_id":"turn-research"}\n\n',
          'event: done\ndata: {"session_id":"session-research","turn_id":"turn-research","reply":"done"}\n\n'
        ])
      )
    );

    await sendChatStream(
      "research",
      [],
      { ragEnabled: false, chatSettings, ragSettings, turnId: "turn-research" },
      { onResearch: (value) => progress.push(value) }
    );

    expect(progress).toEqual([
      expect.objectContaining({ run_id: "research-1", stage: "searching", version: 1 })
    ]);
  });

  it("sends scene and conversation instruction in the chat payload", async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) =>
      sseResponse([
        'event: done\ndata: {"session_id":"session-2","reply":"done"}\n\n'
      ])
    );
    vi.stubGlobal("fetch", fetchMock);

    await sendChatStream(
      "直接回答",
      [{ role: "user", content: "上文", avatarRole: "user" }],
      {
        ragEnabled: false,
        chatSettings: { ...chatSettings, contextMode: "deep" },
        ragSettings: { ...ragSettings, minScore: 0.42 },
        keepCurrentRole: true,
        previousMode: "苏格拉底",
        conversationInstruction: "不要转交给其他角色。",
        webContext: "recovered sources",
        webContextRunId: "research-recovered-1",
        scene: "single"
      }
    );

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(String(init.body));
    expect(body.scene).toBe("single");
    expect(body.conversation_instruction).toBe("不要转交给其他角色。");
    expect(body.web_context).toBe("recovered sources");
    expect(body.web_context_run_id).toBe("research-recovered-1");
    expect(body.performance_mode).toBeNull();
    expect(body.context_mode).toBe("deep");
    expect(body.previous_mode).toBe("苏格拉底");
    expect(body.rag_min_score).toBe(0.42);
    expect(body.rag_search_top_k).toBe(ragSettings.topK);
    expect(body.rag_chat_top_k).toBe(ragSettings.chatTopK);
    expect(body.keep_current_role).toBe(true);
    expect(body.chat_history[0].avatarRole).toBe("user");
  });

  it("passes an abort signal to the streaming request", async () => {
    const fetchMock = vi.fn(async () =>
      sseResponse([
        'event: done\ndata: {"session_id":"session-3","reply":"done"}\n\n'
      ])
    );
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    await sendChatStream(
      "stop-aware",
      [],
      { ragEnabled: false, chatSettings, ragSettings },
      {},
      { signal: controller.signal }
    );

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(init.signal).toBe(controller.signal);
  });
});

describe("request headers keep the runtime token", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    setApiToken("");
  });

  it("does not let a caller's Content-Type drop the auth header", async () => {
    setApiToken("runtime-token");
    const fetchMock = vi.fn(
      async (_input: RequestInfo | URL, _init?: RequestInit) =>
        new Response(
          JSON.stringify({
            turn_id: "turn-1",
            thread_id: "thread-1",
            status: "cancelled",
            cancel_stage: "streaming",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await cancelChatTurn("turn-1", "op-1");

    const init = fetchMock.mock.calls[0]?.[1];
    const headers = (init?.headers ?? {}) as Record<string, string>;
    expect(headers["X-Study-Agent-Token"]).toBe("runtime-token");
    expect(headers["Content-Type"]).toBe("application/json");
  });
});

describe("cancelChatResearchRuns", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("cancels durable research runs by the preallocated turn owner", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ runs: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" }
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(cancelChatResearchRuns("turn / 1")).resolves.toEqual([]);

    expect(fetchMock).toHaveBeenCalledWith(
      "/research-runs/owners/turns/turn%20%2F%201/cancel",
      expect.objectContaining({ method: "POST" })
    );
  });
});

describe("local knowledge tool calls", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses the same invocation snapshot for preview and call", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          tool_name: "retrieve_local_knowledge",
          status: "preview",
          output: {},
          reason: "ok",
          elapsed_ms: 0,
          run_id: "preview-1"
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);
    const invocation = {
      query: "RAG",
      retrievalMode: "hybrid" as const,
      topK: 7,
      minScore: 0.33
    };

    await createToolRun(invocation);
    await callToolRun("preview-1");

    const [, previewInit] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const [callUrl, callInit] = fetchMock.mock.calls[1] as unknown as [string, RequestInit];
    const previewBody = JSON.parse(String(previewInit.body));
    expect(previewBody.tool_name).toBe("retrieve_local_knowledge");
    expect(previewBody.args).toEqual({
      query: "RAG",
      retrieval_mode: "hybrid",
      top_k: 7,
      min_score: 0.33
    });
    expect(callUrl).toBe("/tool-runs/preview-1/call");
    expect(callInit.body).toBeUndefined();
  });
});

describe("RAG API calls", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses search topK for standalone RAG queries", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          query: "RAG",
          retrieval_mode: "hybrid",
          status: "found",
          reason: "",
          context: "",
          sources: "",
          results: [],
          result_count: 0,
          debug: {},
          attempts: [],
          rewritten_query: "RAG"
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    await createRagQueryRun("RAG", { ...ragSettings, topK: 8, chatTopK: 2 });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/rag-runs/query");
    const body = JSON.parse(String(init.body));
    expect(body.top_k).toBe(8);
  });

  it("uses the durable upload endpoint and exposes its stage results", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          id: "rag-upload-1",
          kind: "upload",
          status: "partial",
          result: {
            documents: 1,
            chunks: 2,
            index_path: "logs/rag_index.json",
            stages: [
              { name: "local", status: "completed", documents: 1, chunks: 2 },
              { name: "vector", status: "failed", detail: "vector offline" }
            ]
          }
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await createRagWriteRun(
      [new File(["hello"], "note.md", { type: "text/markdown" })],
      "upload"
    );

    const [url] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/rag-runs/upload");
    const stages = (response.result as { stages: Array<{ name: string; status: string }> }).stages;
    expect(stages[0].name).toBe("local");
    expect(stages[1].status).toBe("failed");
  });
});

describe("wechat API calls", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends chat RAG settings with group messages", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          reply: "ok",
          content: "group",
          state: {},
          session_id: "wechat-session",
          group_thread_id: "group-1",
          rag: { status: "found" }
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    await sendWechatMessage("hello", {
      groupThreadId: "group-1",
      ragEnabled: true,
      chatSettings,
      ragSettings: { ...ragSettings, topK: 9, chatTopK: 4, minScore: 0.37 }
    });

    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(String(init.body));
    expect(body.rag_min_score).toBe(0.37);
    expect(body.rag_chat_top_k).toBe(4);
    expect(body.rag_top_k).toBe(4);
  });

  it("parses streaming group message events", async () => {
    const tokens: string[] = [];
    const fetchMock = vi.fn(async () =>
      sseResponse([
        'event: rag\ndata: {"status":"found","result_count":1}\n\n',
        'event: token\ndata: {"text":"【纳西妲】\\n"}\n\n',
        'event: token\ndata: {"text":"先看结构。"}\n\n',
        'event: done\ndata: {"reply":"【纳西妲】\\n先看结构。","content":"group content","state":{"mode":"interactive_group"},"session_id":"wechat-session","rag":{"status":"found"}}\n\n'
      ])
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await sendWechatMessageStream(
      "hello",
      {
        groupThreadId: "group-1",
        ragEnabled: true,
        chatSettings,
        ragSettings: { ...ragSettings, minScore: 0.37 }
      },
      { onToken: (token) => tokens.push(token) }
    );

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const body = JSON.parse(String(init.body));
    expect(url).toBe("/wechat/message/stream");
    expect(body.rag_min_score).toBe(0.37);
    expect(tokens).toEqual(["【纳西妲】\n", "先看结构。"]);
    expect(response.reply).toBe("【纳西妲】\n先看结构。");
    expect(response.content).toBe("group content");
    expect(response.session_id).toBe("wechat-session");
  });

  it("parses streaming group reasoning separately from reply tokens", async () => {
    const tokens: string[] = [];
    const reasoning: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async () =>
      sseResponse([
        'event: reasoning\ndata: {"text":"先看上下文"}\n\n',
        'event: token\ndata: {"text":"【纳西妲】\\n答案"}\n\n',
        'event: done\ndata: {"reply":"【纳西妲】\\n答案","content":"group content","messages":[{"speaker":"纳西妲","content":"答案","reasoning":"先看上下文","reasoning_ms":1500}],"reasoning":"先看上下文","reasoning_ms":1500,"state":{},"session_id":"wechat-session","rag":{}}\n\n'
      ])
    ));

    const response = await sendWechatMessageStream(
      "hello",
      { groupThreadId: "group-1", ragEnabled: false, chatSettings, ragSettings },
      { onToken: (token) => tokens.push(token), onReasoning: (text) => reasoning.push(text) }
    );

    expect(reasoning).toEqual(["先看上下文"]);
    expect(tokens).toEqual(["【纳西妲】\n答案"]);
    expect(response.reply).toBe("【纳西妲】\n答案");
    expect(response.reasoning).toBe("先看上下文");
    expect(response.reasoning_ms).toBe(1500);
    expect(response.messages).toEqual([
      { speaker: "纳西妲", content: "答案", reasoning: "先看上下文", reasoning_ms: 1500 },
    ]);
  });
});

describe("wechat search API", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("queries messages with GET query parameters", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ keyword: "RAG", results: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" }
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await searchWechat("RAG", 12, "group-1");

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    const parsed = new URL(url, "http://local");
    expect(parsed.pathname).toBe("/wechat/messages");
    expect(parsed.searchParams.get("keyword")).toBe("RAG");
    expect(parsed.searchParams.get("max_results")).toBe("12");
    expect(parsed.searchParams.get("group_thread_id")).toBe("group-1");
    expect(init.method).toBeUndefined();
    expect(response.keyword).toBe("RAG");
  });

  it("creates group threads and patches read state with REST methods", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({
        group_thread_id: "group-1",
        state: {},
        content: "",
        unread: "",
        has_unread: false,
        started: false,
        message_count: 0,
        unread_count: 0,
        summary: "",
      }), { status: 200, headers: { "Content-Type": "application/json" } })
    );
    vi.stubGlobal("fetch", fetchMock);

    await resetWechat("group-old");
    await markWechatRead("group-1");

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toBe("/wechat/threads?group_thread_id=group-old");
    expect(calls[0][1].method).toBe("POST");
    expect(calls[1][0]).toBe("/wechat/threads/group-1");
    expect(calls[1][1].method).toBe("PATCH");
  });
});

describe("session API calls", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("archives a session by id", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({ session_id: "abc", kind: "archived", path: "session.md", archived: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" }
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await archiveSession("abc");

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/sessions/abc/archive");
    expect(init.method).toBe("POST");
    expect(response.archived).toBe(true);
  });
});

describe("loadApiSnapshot", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const payloads: Record<string, unknown> = {
    "/health": { status: "ok", service: "study-agent", rag_index_exists: true },
    "/rag/status": { index_exists: true, documents: 7, chunks: 9, index_path: "", vector_backend: { name: "local" } },
    "/tools": { tools: [] },
    "/workflows/runs": { runs: [] },
    "/sessions": { sessions: [] },
    "/runtime/settings": { settings: {}, options: {}, runtime_profile: {}, warnings: [] },
    "/memory": { writable: false, memory_mode: "preview", safe_mode: false, reason: "preview", context_mode: "light", groups: {}, files: [] },
    "/wechat": { state: {}, content: "", unread: "", has_unread: false, started: false, message_count: 0, unread_count: 0, summary: "" }
  };

  const jsonResponse = (payload: unknown): Response => new Response(
    JSON.stringify(payload),
    { status: 200, headers: { "Content-Type": "application/json" } }
  );

  it("keeps healthy API data when one auxiliary endpoint fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/workflows/runs")) {
          return new Response("workflow down", { status: 500, statusText: "Internal Server Error" });
        }
        const path = new URL(url, "http://localhost").pathname;
        return jsonResponse(payloads[path]);
      })
    );

    const snapshot = await loadApiSnapshot();

    expect(snapshot.health?.status).toBe("ok");
    expect(snapshot.error).toBe("");
    expect(snapshot.errors.workflows).toContain("500");
  });

  it("preserves last-good RAG data when a later refresh fails", async () => {
    let ragUnavailable = false;
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = new URL(url, "http://localhost").pathname;
      if (path === "/rag/status" && ragUnavailable) {
        return new Response("RAG unavailable", { status: 503, statusText: "Service Unavailable" });
      }
      return jsonResponse(payloads[path]);
    }));

    const first = await loadApiSnapshot();
    ragUnavailable = true;
    const second = await loadApiSnapshot();

    expect(first.ragStatus?.documents).toBe(7);
    expect(second.ragStatus).toEqual(first.ragStatus);
    expect(second.errors.rag).toContain("503");
    expect(second.health?.status).toBe("ok");
  });

  it("discards an older refresh that completes after a newer one", async () => {
    let healthRequests = 0;
    let releaseOldHealth: (response: Response) => void = () => { throw new Error("missing old health request"); };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const path = new URL(url, "http://localhost").pathname;
      if (path === "/health") {
        healthRequests += 1;
        if (healthRequests === 1) {
          return await new Promise<Response>(resolve => { releaseOldHealth = resolve; });
        }
        return jsonResponse({ status: "ok", service: "newer", rag_index_exists: true });
      }
      return jsonResponse(payloads[path]);
    }));

    const oldRequest = loadApiSnapshot();
    const newRequest = loadApiSnapshot();
    const current = await newRequest;
    releaseOldHealth(jsonResponse({ status: "ok", service: "older", rag_index_exists: true }));
    const superseded = await oldRequest;

    expect(current.health?.service).toBe("newer");
    expect(superseded.health?.service).toBe("newer");
  });
});

describe("checkSearchProviderHealth", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("only probes providers when explicitly requested and forwards cancellation", async () => {
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(JSON.stringify({
      status: "ready",
      preferred_provider: "searxng",
      probed: true,
      checked_at: "2026-08-13T00:00:00Z",
      providers: [],
    }), { status: 200, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    const health = await checkSearchProviderHealth({ signal: controller.signal });

    expect(health.status).toBe("ready");
    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0]?.[0]).toContain("/health/providers/probe");
    expect((fetchMock.mock.calls[0]?.[1] as RequestInit | undefined)?.method).toBe("POST");
    expect((fetchMock.mock.calls[0]?.[1] as RequestInit).signal).toBe(controller.signal);
  });
});

describe("REST resource methods", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("creates sessions and updates memory with resource methods", async () => {
    const fetchMock = vi.fn(async () =>
      new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
    vi.stubGlobal("fetch", fetchMock);

    await createNewSession();
    await personalNotes({
      revision: "r1",
      original: null,
      replacement: { topic: "脚本", text: "每天省两秒" },
    });
    await revokeSessionMemoryConsent("session/1");

    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toBe("/sessions");
    expect(calls[0][1].method).toBe("POST");
    expect(calls[1][0]).toBe("/memory/personal");
    expect(calls[1][1].method).toBe("PATCH");
    expect(calls[2][0]).toBe("/sessions/session%2F1/memory-consent");
    expect(calls[2][1].method).toBe("DELETE");
  });
});
