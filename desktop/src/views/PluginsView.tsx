import { motion } from "framer-motion";
import { Puzzle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { PluginInfo } from "../lib/types";
import { ViewHeader } from "./ViewHeader";

const STATE_STYLE: Record<string, string> = {
  running: "text-emerald-300 bg-emerald-500/15",
  failed: "text-red-300 bg-red-500/15",
  stopped: "text-white/50 bg-white/10",
};

export function PluginsView() {
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);

  useEffect(() => {
    void api.plugins().then(setPlugins);
  }, []);

  return (
    <div className="flex h-full flex-col">
      <ViewHeader title="Plugins" subtitle={`${plugins.length} discovered`} />
      <div className="flex-1 overflow-y-auto px-6 pb-6">
        <div className="mx-auto grid max-w-3xl gap-3 sm:grid-cols-2">
          {plugins.map((p, i) => (
            <motion.div
              key={p.name}
              initial={{ opacity: 0, scale: 0.97 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: Math.min(i * 0.04, 0.3) }}
              className="glass rounded-2xl p-4"
            >
              <div className="flex items-start justify-between">
                <div className="grid h-10 w-10 place-items-center rounded-xl bg-primary/20 text-primary">
                  <Puzzle size={18} />
                </div>
                <span
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                    STATE_STYLE[p.state] ?? "text-white/60 bg-white/10"
                  }`}
                >
                  {p.state}
                </span>
              </div>
              <h3 className="mt-3 font-medium">{p.name}</h3>
              <p className="text-xs text-white/40">v{p.version} · {p.source}</p>
              {p.detail && <p className="mt-1 text-xs text-red-300/80">{p.detail}</p>}
            </motion.div>
          ))}
        </div>
      </div>
    </div>
  );
}
