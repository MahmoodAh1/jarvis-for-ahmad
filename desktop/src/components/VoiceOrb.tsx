import { motion } from "framer-motion";
import { useMemo } from "react";
import type { VoiceState } from "../lib/types";

const STATE_META: Record<VoiceState, { color: string; ring: string; label: string }> = {
  idle: { color: "#4f46e5", ring: "rgba(99,102,241,0.35)", label: "Idle" },
  listening: { color: "#22d3ee", ring: "rgba(34,211,238,0.45)", label: "Listening" },
  thinking: { color: "#eab308", ring: "rgba(234,179,8,0.45)", label: "Thinking" },
  speaking: { color: "#8b5cf6", ring: "rgba(139,92,246,0.5)", label: "Speaking" },
};

interface Props {
  state: VoiceState;
  size?: number;
  showWave?: boolean;
}

/** Animated gradient orb with a reactive waveform; the app's signature element. */
export function VoiceOrb({ state, size = 120, showWave = true }: Props) {
  const meta = STATE_META[state];
  const active = state === "listening" || state === "speaking";
  const bars = useMemo(() => Array.from({ length: 5 }, (_, i) => i), []);

  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }}>
      {/* Outer breathing halo */}
      <motion.div
        className="absolute rounded-full"
        style={{ width: size, height: size, background: meta.ring, filter: "blur(18px)" }}
        animate={{ scale: active ? [1, 1.18, 1] : [1, 1.06, 1], opacity: active ? [0.7, 1, 0.7] : [0.4, 0.6, 0.4] }}
        transition={{ duration: active ? 1.6 : 4, repeat: Infinity, ease: "easeInOut" }}
      />
      {/* Core orb */}
      <motion.div
        className="relative rounded-full shadow-orb"
        style={{
          width: size * 0.62,
          height: size * 0.62,
          background: `radial-gradient(circle at 30% 25%, #ffffff55, ${meta.color} 45%, #1e1b4b 100%)`,
        }}
        animate={{ scale: active ? [1, 1.05, 1] : 1 }}
        transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut" }}
      >
        {showWave && (
          <div className="absolute inset-0 grid place-items-center gap-[3px]" style={{ display: "flex" }}>
            {bars.map((i) => (
              <motion.span
                key={i}
                className="w-[3px] rounded-full bg-white/85"
                animate={{
                  height: active ? [6, 6 + (i % 2 === 0 ? 20 : 12) + i * 3, 6] : 6,
                }}
                transition={{
                  duration: 0.7 + i * 0.08,
                  repeat: Infinity,
                  ease: "easeInOut",
                  delay: i * 0.06,
                }}
                style={{ opacity: active ? 1 : 0.35 }}
              />
            ))}
          </div>
        )}
      </motion.div>
    </div>
  );
}

export function stateLabel(state: VoiceState): string {
  return STATE_META[state].label;
}
