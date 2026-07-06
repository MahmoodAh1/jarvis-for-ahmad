import { AnimatePresence, motion } from "framer-motion";
import { WifiOff } from "lucide-react";
import { useEffect, useState } from "react";
import { ChatView } from "./components/chat/ChatView";
import { CommandPalette } from "./components/CommandPalette";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { Sidebar } from "./components/Sidebar";
import { useJarvis } from "./hooks/useJarvis";
import { MemoryView } from "./views/MemoryView";
import { PluginsView } from "./views/PluginsView";
import { SettingsView } from "./views/SettingsView";

export type View = "chat" | "memory" | "plugins" | "settings";

export default function App() {
  const jarvis = useJarvis();
  const [view, setView] = useState<View>("chat");
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="app-bg flex h-screen w-screen overflow-hidden text-white">
      <Sidebar
        view={view}
        onNavigate={setView}
        connected={jarvis.connected}
        voiceState={jarvis.voiceState}
      />

      <main className="relative flex-1 overflow-hidden">
        <AnimatePresence mode="wait">
          <motion.div
            key={view}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.22, ease: "easeOut" }}
            className="h-full"
          >
            {view === "chat" && <ChatView jarvis={jarvis} />}
            {view === "memory" && <MemoryView />}
            {view === "plugins" && <PluginsView />}
            {view === "settings" && <SettingsView />}
          </motion.div>
        </AnimatePresence>

        {!jarvis.connected && <DisconnectedBanner />}
      </main>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onNavigate={setView}
        onAsk={(text) => {
          setView("chat");
          jarvis.send(text);
        }}
      />
      <ConfirmDialog request={jarvis.confirm} onRespond={jarvis.respondConfirm} />
    </div>
  );
}

function DisconnectedBanner() {
  return (
    <motion.div
      initial={{ opacity: 0, y: -10 }}
      animate={{ opacity: 1, y: 0 }}
      className="absolute left-1/2 top-4 z-40 flex -translate-x-1/2 items-center gap-2 rounded-full glass-strong px-4 py-2 text-sm text-white/70 shadow-glow"
    >
      <WifiOff size={15} className="text-red-300" />
      Connecting to the Jarvis backend…
    </motion.div>
  );
}
