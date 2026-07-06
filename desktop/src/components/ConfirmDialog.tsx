import { AnimatePresence, motion } from "framer-motion";
import { ShieldAlert } from "lucide-react";
import type { ConfirmRequest } from "../lib/types";

interface Props {
  request: ConfirmRequest | null;
  onRespond: (approved: boolean) => void;
}

export function ConfirmDialog({ request, onRespond }: Props) {
  return (
    <AnimatePresence>
      {request && (
        <motion.div
          className="fixed inset-0 z-[60] grid place-items-center"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          style={{ background: "rgba(5,5,15,0.6)", backdropFilter: "blur(8px)" }}
        >
          <motion.div
            initial={{ scale: 0.94, y: 12, opacity: 0 }}
            animate={{ scale: 1, y: 0, opacity: 1 }}
            exit={{ scale: 0.96, opacity: 0 }}
            transition={{ type: "spring", stiffness: 360, damping: 28 }}
            className="glass-strong w-[min(440px,92vw)] rounded-2xl p-6 shadow-glow-lg"
          >
            <div className="mb-4 grid h-11 w-11 place-items-center rounded-xl bg-amber-500/20 text-amber-300">
              <ShieldAlert size={22} />
            </div>
            <h2 className="text-lg font-semibold">Confirm action</h2>
            <p className="mt-2 text-[14px] leading-relaxed text-white/70">{request.description}</p>
            <div className="mt-6 flex justify-end gap-2">
              <button
                onClick={() => onRespond(false)}
                className="rounded-xl px-4 py-2 text-sm text-white/70 hover:bg-white/10"
              >
                Deny
              </button>
              <button
                onClick={() => onRespond(true)}
                className="rounded-xl bg-primary px-4 py-2 text-sm font-medium text-white shadow-glow hover:bg-primary-600"
              >
                Approve
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
