import { motion } from "framer-motion";
import { Brain, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { MemoryRecord } from "../lib/types";
import { ViewHeader } from "./ViewHeader";

const TYPE_COLOR: Record<string, string> = {
  semantic: "text-sky-300 bg-sky-500/15",
  episodic: "text-amber-300 bg-amber-500/15",
  procedural: "text-violet-300 bg-violet-500/15",
  profile: "text-emerald-300 bg-emerald-500/15",
};

export function MemoryView() {
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      setRecords(await api.memory());
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    void load();
  }, []);

  return (
    <div className="flex h-full flex-col">
      <ViewHeader
        title="Memory"
        subtitle={`${records.length} things Jarvis remembers about you`}
        action={
          <button
            onClick={() => void load()}
            className="flex items-center gap-2 rounded-lg glass px-3 py-1.5 text-sm hover:bg-white/10"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} /> Refresh
          </button>
        }
      />
      <div className="flex-1 overflow-y-auto px-6 pb-6">
        {records.length === 0 && !loading ? (
          <Empty />
        ) : (
          <div className="mx-auto flex max-w-3xl flex-col gap-2.5">
            {records.map((r, i) => (
              <motion.div
                key={r.id}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: Math.min(i * 0.02, 0.3) }}
                className="glass flex items-start gap-3 rounded-xl px-4 py-3"
              >
                <span
                  className={`mt-0.5 rounded-md px-2 py-0.5 text-[11px] font-medium ${
                    TYPE_COLOR[r.type] ?? "text-white/60 bg-white/10"
                  }`}
                >
                  {r.type}
                </span>
                <p className="flex-1 text-[14px] text-white/85">{r.content}</p>
                <span className="text-[11px] text-white/35">imp {r.importance}</span>
              </motion.div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Empty() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-white/40">
      <Brain size={40} className="opacity-50" />
      <p>No memories yet — they build up as you chat.</p>
    </div>
  );
}
