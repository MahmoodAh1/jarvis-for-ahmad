/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_JARVIS_HOST?: string;
}
interface ImportMeta {
  readonly env: ImportMetaEnv;
}
