import { AnimatePresence, motion } from "framer-motion";
import { ArrowUp, ImageIcon, Paperclip, X } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "../../lib/api";
import type { Attachment } from "../../lib/types";

interface Props {
  onSend: (text: string, attachments: Attachment[]) => void;
  busy: boolean;
}

export function Composer({ onSend, busy }: Props) {
  const [text, setText] = useState("");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const submit = () => {
    if (!text.trim() && attachments.length === 0) return;
    onSend(text, attachments);
    setText("");
    setAttachments([]);
  };

  const addFiles = async (files: FileList | File[]) => {
    for (const file of Array.from(files)) {
      const isImage = file.type.startsWith("image/");
      const previewUrl = isImage ? URL.createObjectURL(file) : undefined;
      try {
        const saved = await api.upload(file);
        setAttachments((prev) => [
          ...prev,
          { name: saved.name, path: saved.path, size: saved.size, isImage, previewUrl },
        ]);
      } catch {
        /* upload failed silently; keep UX smooth */
      }
    }
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (e.dataTransfer.files.length) void addFiles(e.dataTransfer.files);
      }}
      className={`glass-strong rounded-2xl p-2.5 transition-shadow ${
        dragging ? "ring-2 ring-primary shadow-glow" : ""
      }`}
    >
      <AnimatePresence>
        {attachments.length > 0 && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="flex flex-wrap gap-2 px-1 pb-2"
          >
            {attachments.map((a, i) => (
              <div key={a.path} className="relative">
                {a.isImage && a.previewUrl ? (
                  <img src={a.previewUrl} alt={a.name} className="h-14 w-14 rounded-lg object-cover" />
                ) : (
                  <div className="flex h-14 items-center gap-2 rounded-lg bg-white/8 px-3 text-xs">
                    <Paperclip size={14} /> {a.name}
                  </div>
                )}
                <button
                  onClick={() => setAttachments((p) => p.filter((_, j) => j !== i))}
                  className="absolute -right-1.5 -top-1.5 grid h-5 w-5 place-items-center rounded-full bg-ink-800 border border-white/15"
                >
                  <X size={11} />
                </button>
              </div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex items-end gap-2">
        <button
          onClick={() => fileInput.current?.click()}
          className="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-white/60 hover:bg-white/10 hover:text-white transition-colors"
          title="Attach files"
        >
          <ImageIcon size={18} />
        </button>
        <input
          ref={fileInput}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => e.target.files && void addFiles(e.target.files)}
        />
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          rows={1}
          placeholder={dragging ? "Drop files here…" : "Message Jarvis…"}
          className="max-h-40 flex-1 resize-none bg-transparent py-2 text-[14.5px] outline-none placeholder:text-white/35"
        />
        <motion.button
          whileTap={{ scale: 0.92 }}
          onClick={submit}
          disabled={busy || (!text.trim() && attachments.length === 0)}
          className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-primary text-white shadow-glow disabled:opacity-30 disabled:shadow-none transition-opacity"
        >
          <ArrowUp size={18} />
        </motion.button>
      </div>
    </div>
  );
}
