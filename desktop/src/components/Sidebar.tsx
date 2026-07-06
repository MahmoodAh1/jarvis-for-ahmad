import { motion } from "framer-motion";
import { Brain, MessageSquare, Puzzle, Settings2 } from "lucide-react";
import type { View } from "../App";
import type { VoiceState } from "../lib/types";
import { VoiceOrb, stateLabel } from "./VoiceOrb";

const NAV: { id: View; label: string; icon: React.ReactNode }[] = [
  { id: "chat", label: "Chat", icon: <MessageSquare size={19} /> },
  { id: "memory", label: "Memory", icon: <Brain size={19} /> },
  { id: "plugins", label: "Plugins", icon: <Puzzle size={19} /> },
  { id: "settings", label: "Settings", icon: <Settings2 size={19} /> },
];

interface Props {
  view: View;
  onNavigate: (v: View) => void;
  connected: boolean;
  voiceState: VoiceState;
}

export function Sidebar({ view, onNavigate, connected, voiceState }: Props) {
  return (
    <aside className="flex w-[76px] flex-col items-center gap-2 border-r border-white/8 py-5">
      <div className="mb-3">
        <VoiceOrb state={voiceState} size={52} showWave={false} />
      </div>

      <nav className="flex flex-1 flex-col items-center gap-1.5">
        {NAV.map((item) => {
          const active = view === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onNavigate(item.id)}
              className="group relative grid h-11 w-11 place-items-center rounded-xl text-white/55 transition-colors hover:text-white"
              title={item.label}
            >
              {active && (
                <motion.span
                  layoutId="nav-active"
                  className="absolute inset-0 rounded-xl bg-white/10 shadow-glow"
                  transition={{ type: "spring", stiffness: 400, damping: 32 }}
                />
              )}
              <span className={`relative z-10 ${active ? "text-white" : ""}`}>{item.icon}</span>
            </button>
          );
        })}
      </nav>

      <div className="flex flex-col items-center gap-1">
        <span
          className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-400" : "bg-red-400"}`}
          title={connected ? "Connected" : "Disconnected"}
        />
        <span className="text-[9px] uppercase tracking-wider text-white/35">
          {stateLabel(voiceState)}
        </span>
      </div>
    </aside>
  );
}
