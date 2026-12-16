/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Optional demo phone number, set at build time only. Never commit a real number. */
  readonly VITE_DEMO_PHONE?: string;
}
