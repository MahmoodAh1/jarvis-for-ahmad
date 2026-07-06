import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef } from "react";
import type { JarvisState } from "../../hooks/useJarvis";
import { VoiceOrb } from "../VoiceOrb";
import { Composer } from "./Composer";
import { MessageBubble } from "./MessageBubble";

export function ChatView({ jarvis }: { jarvis: JarvisState }) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [jarvis.messages]);

  const empty = jarvis.messages.length === 0;

  return (
    <div className="flex h-full flex-col">
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-6 py-6">
        {empty ? (
          <div className="flex h-full flex-col items-center justify-center gap-6 text-center">
            <VoiceOrb state={jarvis.voiceState} size={150} />
            <div>
              <h1 className="text-2xl font-semibold tracking-tight">How can I help?</h1>
              <p className="mt-2 text-white/45">
                Ask anything, control your PC, or say{" "}
                <span className="text-white/70">"Hey Jarvis"</span>. Press{" "}
                <kbd className="rounded border border-white/15 px-1.5 py-0.5 text-xs">Ctrl K</kbd> for
                commands.
              </p>
            </div>
          </div>
        ) : (
          <div className="mx-auto flex max-w-3xl flex-col gap-6">
            {jarvis.messages.map((m) => (
              <MessageBubble key={m.id} message={m} />
            ))}
          </div>
        )}
      </div>

      <div className="px-6 pb-5">
        <div className="mx-auto max-w-3xl">
          <AnimatePresence>
            {jarvis.activity && (
              <motion.div
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="mb-2 flex items-center gap-2 px-2 text-xs text-white/50"
              >
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                {jarvis.activity}
              </motion.div>
            )}
          </AnimatePresence>
          <Composer onSend={jarvis.send} busy={jarvis.busy} />
        </div>
      </div>
    </div>
  );
}
