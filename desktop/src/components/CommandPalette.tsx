import { AnimatePresence, motion } from "framer-motion";
import { Command, MessageSquare, Brain, Puzzle, Settings2, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import type { View } from "../App";

export interface PaletteAction {
  id: string;
  label: string;
  hint?: string;
  icon: React.ReactNode;
  run: () => void;
}

interface Props {
  open: boolean;
  onClose: () => void;
  onNavigate: (view: View) => void;
  onAsk: (text: string) => void;
}

export function CommandPalette({ open, onClose, onNavigate, onAsk }: Props) {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);

  const actions = useMemo<PaletteAction[]>(
    () => [
      { id: "chat", label: "Go to Chat", icon: <MessageSquare size={18} />, run: () => onNavigate("chat") },
      { id: "memory", label: "Browse Memory", icon: <Brain size={18} />, run: () => onNavigate("memory") },
      { id: "plugins", label: "Plugin Manager", icon: <Puzzle size={18} />, run: () => onNavigate("plugins") },
      { id: "settings", label: "Open Settings", icon: <Settings2 size={18} />, run: () => onNavigate("settings") },
    ],
    [onNavigate],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return actions;
    return actions.filter((a) => a.label.toLowerCase().includes(q));
  }, [actions, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setIndex(0);
    }
  }, [open]);

  useEffect(() => setIndex(0), [query]);

  const canAsk = query.trim().length > 0 && filtered.length === 0;

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") return onClose();
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setIndex((i) => Math.min(i + 1, Math.max(filtered.length - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (canAsk) {
        onAsk(query.trim());
        onClose();
      } else if (filtered[index]) {
        filtered[index].run();
        onClose();
      }
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-start justify-center pt-[16vh]"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          onClick={onClose}
          style={{ background: "rgba(5,5,15,0.55)", backdropFilter: "blur(6px)" }}
        >
          <motion.div
            className="glass-strong w-[min(640px,92vw)] rounded-2xl shadow-glow-lg overflow-hidden"
            initial={{ y: -14, scale: 0.97, opacity: 0 }}
            animate={{ y: 0, scale: 1, opacity: 1 }}
            exit={{ y: -10, scale: 0.98, opacity: 0 }}
            transition={{ type: "spring", stiffness: 380, damping: 30 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-3 px-5 py-4 border-b border-white/10">
              <Search size={18} className="text-white/50" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder="Search commands or ask Jarvis…"
                className="flex-1 bg-transparent outline-none text-[15px] placeholder:text-white/35"
              />
              <kbd className="text-[11px] text-white/40 px-1.5 py-0.5 rounded border border-white/15">esc</kbd>
            </div>
            <div className="max-h-[46vh] overflow-y-auto py-2">
              {filtered.map((a, i) => (
                <button
                  key={a.id}
                  onMouseEnter={() => setIndex(i)}
                  onClick={() => {
                    a.run();
                    onClose();
                  }}
                  className={`w-full flex items-center gap-3 px-5 py-2.5 text-left transition-colors ${
                    i === index ? "bg-white/10" : "hover:bg-white/5"
                  }`}
                >
                  <span className="text-white/70">{a.icon}</span>
                  <span className="text-[14px]">{a.label}</span>
                </button>
              ))}
              {canAsk && (
                <button
                  onClick={() => {
                    onAsk(query.trim());
                    onClose();
                  }}
                  className="w-full flex items-center gap-3 px-5 py-3 text-left bg-primary/15 hover:bg-primary/25"
                >
                  <Command size={18} className="text-primary" />
                  <span className="text-[14px]">
                    Ask Jarvis: <span className="text-white/70">"{query.trim()}"</span>
                  </span>
                </button>
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
