import type {
  MemoryRecord,
  PluginInfo,
  SettingsInfo,
  ToolInfo,
  UsageInfo,
} from "./types";

// The Python backend binds 127.0.0.1:8765 by default (see ApiServer).
const HOST = import.meta.env.VITE_JARVIS_HOST ?? "127.0.0.1:8765";
export const HTTP_BASE = `http://${HOST}`;
export const WS_URL = `ws://${HOST}/ws`;

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${HTTP_BASE}${path}`);
  if (!res.ok) throw new Error(`${path} -> ${res.status}`);
  return res.json() as Promise<T>;
}

export const api = {
  usage: () => getJson<UsageInfo>("/api/usage"),
  tools: () => getJson<ToolInfo[]>("/api/tools"),
  memory: () => getJson<MemoryRecord[]>("/api/memory"),
  plugins: () => getJson<PluginInfo[]>("/api/plugins"),
  settings: () => getJson<SettingsInfo>("/api/settings"),
  async upload(file: File) {
    const form = new FormData();
    form.append("file", file);
    const res = await fetch(`${HTTP_BASE}/api/upload`, { method: "POST", body: form });
    if (!res.ok) throw new Error("upload failed");
    return res.json() as Promise<{ path: string; size: number; name: string }>;
  },
};

export type ServerMessage =
  | { type: "ready"; profile: string }
  | { type: "chat.start" }
  | { type: "chat.delta"; text: string }
  | { type: "chat.done" }
  | { type: "chat.error"; message: string }
  | { type: "voice.state"; state: string }
  | { type: "tool"; tool: string; is_error: boolean; preview: string }
  | { type: "agent.plan"; steps: number }
  | { type: "agent.activity"; agent: string }
  | { type: "confirm.request"; id: string; description: string }
  | { type: "error"; message: string }
  | { type: "pong" };

type Handler = (msg: ServerMessage) => void;

/** Resilient WebSocket client with auto-reconnect. */
export class JarvisSocket {
  private ws: WebSocket | null = null;
  private handlers = new Set<Handler>();
  private statusHandlers = new Set<(connected: boolean) => void>();
  private reconnectTimer: number | null = null;
  private closed = false;

  connect() {
    this.closed = false;
    this.open();
  }

  private open() {
    this.ws = new WebSocket(WS_URL);
    this.ws.onopen = () => this.statusHandlers.forEach((h) => h(true));
    this.ws.onclose = () => {
      this.statusHandlers.forEach((h) => h(false));
      if (!this.closed) this.scheduleReconnect();
    };
    this.ws.onerror = () => this.ws?.close();
    this.ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as ServerMessage;
        this.handlers.forEach((h) => h(msg));
      } catch {
        /* ignore malformed frames */
      }
    };
  }

  private scheduleReconnect() {
    if (this.reconnectTimer != null) return;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      this.open();
    }, 1200);
  }

  send(data: Record<string, unknown>) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(data));
  }

  onMessage(handler: Handler) {
    this.handlers.add(handler);
    return () => this.handlers.delete(handler);
  }

  onStatus(handler: (connected: boolean) => void) {
    this.statusHandlers.add(handler);
    return () => this.statusHandlers.delete(handler);
  }

  close() {
    this.closed = true;
    this.ws?.close();
  }
}
