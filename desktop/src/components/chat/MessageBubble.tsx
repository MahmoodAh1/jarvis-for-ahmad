import { motion } from "framer-motion";
import { Sparkles, User } from "lucide-react";
import type { ChatMessage } from "../../lib/types";
import { Markdown } from "./Markdown";

export function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.28, ease: "easeOut" }}
      className={`flex gap-3 ${isUser ? "flex-row-reverse" : ""}`}
    >
      <div
        className={`mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-full ${
          isUser ? "bg-white/10" : "bg-gradient-to-br from-primary to-primary-deep shadow-glow"
        }`}
      >
        {isUser ? <User size={16} /> : <Sparkles size={16} />}
      </div>
      <div className={`max-w-[76%] ${isUser ? "items-end" : "items-start"} flex flex-col`}>
        {message.attachments && message.attachments.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-2">
            {message.attachments.map((a) =>
              a.isImage && a.previewUrl ? (
                <img
                  key={a.path}
                  src={a.previewUrl}
                  alt={a.name}
                  className="h-24 w-24 rounded-xl object-cover border border-white/10"
                />
              ) : (
                <div key={a.path} className="rounded-lg bg-white/8 px-3 py-2 text-xs text-white/70">
                  {a.name}
                </div>
              ),
            )}
          </div>
        )}
        <div
          className={`rounded-2xl px-4 py-2.5 ${
            isUser
              ? "bg-primary/20 border border-primary/25"
              : "glass border border-white/10"
          }`}
        >
          {isUser ? (
            <p className="whitespace-pre-wrap text-[14.5px] leading-relaxed">{message.content}</p>
          ) : message.content ? (
            <Markdown content={message.content} />
          ) : (
            <TypingDots />
          )}
          {message.streaming && message.content && (
            <span className="ml-0.5 inline-block h-4 w-[2px] translate-y-0.5 animate-pulse bg-white/70" />
          )}
        </div>
      </div>
    </motion.div>
  );
}

function TypingDots() {
  return (
    <div className="flex items-center gap-1 py-1">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="h-1.5 w-1.5 rounded-full bg-white/60"
          animate={{ opacity: [0.3, 1, 0.3], y: [0, -2, 0] }}
          transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15 }}
        />
      ))}
    </div>
  );
}
