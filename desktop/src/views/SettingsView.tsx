import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { SettingsInfo, UsageInfo } from "../lib/types";
import { ViewHeader } from "./ViewHeader";

export function SettingsView() {
  const [settings, setSettings] = useState<SettingsInfo | null>(null);
  const [usage, setUsage] = useState<UsageInfo | null>(null);

  useEffect(() => {
    void api.settings().then(setSettings);
    void api.usage().then(setUsage);
  }, []);

  return (
    <div className="flex h-full flex-col">
      <ViewHeader title="Settings" subtitle={settings ? `Profile: ${settings.profile}` : ""} />
      <div className="flex-1 overflow-y-auto px-6 pb-6">
        <div className="mx-auto flex max-w-2xl flex-col gap-4">
          <Card title="Models">
            {settings && (
              <dl className="grid gap-2 text-sm">
                <Row k="Chat" v={settings.models.chat} />
                <Row k="Fast" v={settings.models.fast} />
                <Row k="Vision" v={settings.models.vision} />
              </dl>
            )}
          </Card>

          <Card title="Voice">
            {settings && (
              <dl className="grid gap-2 text-sm">
                <Row k="Enabled" v={settings.voice.enabled ? "Yes" : "No"} />
                <Row k="Wake words" v={settings.voice.wake_words.join(", ")} />
                <Row k="Voice id" v={settings.voice.voice_id || "— not set —"} />
              </dl>
            )}
          </Card>

          <Card title="Usage today">
            {usage && (
              <dl className="grid gap-2 text-sm">
                <Row k="LLM calls" v={String(usage.calls)} />
                <Row k="Tokens" v={`${usage.input_tokens} in / ${usage.output_tokens} out`} />
                <Row k="Est. cost" v={`$${usage.cost_usd.toFixed(4)}`} />
              </dl>
            )}
          </Card>

          <p className="px-1 text-xs text-white/35">
            Edit <code className="rounded bg-white/10 px-1">config/config.yaml</code> or set{" "}
            <code className="rounded bg-white/10 px-1">JARVIS_*</code> environment variables to change
            these. Restart Jarvis to apply.
          </p>
        </div>
      </div>
    </div>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="glass rounded-2xl p-5">
      <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-white/50">{title}</h3>
      {children}
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex items-center justify-between border-b border-white/5 pb-1.5 last:border-0">
      <dt className="text-white/50">{k}</dt>
      <dd className="font-medium text-white/90">{v}</dd>
    </div>
  );
}
