import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { JarvisSocket, type ServerMessage } from "../lib/api";
import type { Attachment, ChatMessage, ConfirmRequest, VoiceState } from "../lib/types";

let idCounter = 0;
const nextId = () => `m${Date.now()}_${idCounter++}`;

export interface JarvisState {
  connected: boolean;
  messages: ChatMessage[];
  voiceState: VoiceState;
  busy: boolean;
  confirm: ConfirmRequest | null;
  activity: string | null;
  send: (text: string, attachments?: Attachment[]) => void;
  respondConfirm: (approved: boolean) => void;
}

export function useJarvis(): JarvisState {
  const socketRef = useRef<JarvisSocket | null>(null);
  const [connected, setConnected] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [activity, setActivity] = useState<string | null>(null);

  useEffect(() => {
    const socket = new JarvisSocket();
    socketRef.current = socket;
    const offStatus = socket.onStatus(setConnected);
    const offMessage = socket.onMessage((msg) => handleMessage(msg));
    socket.connect();
    return () => {
      offStatus();
      offMessage();
      socket.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const appendAssistantDelta = useCallback((text: string) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.role === "assistant" && last.streaming) {
        const updated = { ...last, content: last.content + text };
        return [...prev.slice(0, -1), updated];
      }
      return prev;
    });
  }, []);

  const handleMessage = useCallback(
    (msg: ServerMessage) => {
      switch (msg.type) {
        case "chat.start":
          setBusy(true);
          setActivity(null);
          setMessages((prev) => [
            ...prev,
            { id: nextId(), role: "assistant", content: "", streaming: true, createdAt: Date.now() },
          ]);
          break;
        case "chat.delta":
          appendAssistantDelta(msg.text);
          break;
        case "chat.done":
          setBusy(false);
          setActivity(null);
          setMessages((prev) =>
            prev.map((m) => (m.streaming ? { ...m, streaming: false } : m)),
          );
          break;
        case "chat.error":
          setBusy(false);
          appendAssistantDelta(`\n\n_Error: ${msg.message}_`);
          break;
        case "voice.state":
          setVoiceState(msg.state as VoiceState);
          break;
        case "tool":
          setActivity(`Running ${msg.tool}…`);
          break;
        case "agent.plan":
          setActivity(`Planning ${msg.steps} steps…`);
          break;
        case "agent.activity":
          setActivity(`${msg.agent} working…`);
          break;
        case "confirm.request":
          setConfirm({ id: msg.id, description: msg.description });
          break;
        default:
          break;
      }
    },
    [appendAssistantDelta],
  );

  const send = useCallback((text: string, attachments?: Attachment[]) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setMessages((prev) => [
      ...prev,
      { id: nextId(), role: "user", content: trimmed, attachments, createdAt: Date.now() },
    ]);
    socketRef.current?.send({ type: "chat", text: trimmed });
  }, []);

  const respondConfirm = useCallback(
    (approved: boolean) => {
      if (!confirm) return;
      socketRef.current?.send({ type: "confirm.response", id: confirm.id, approved });
      setConfirm(null);
    },
    [confirm],
  );

  return useMemo(
    () => ({ connected, messages, voiceState, busy, confirm, activity, send, respondConfirm }),
    [connected, messages, voiceState, busy, confirm, activity, send, respondConfirm],
  );
}
