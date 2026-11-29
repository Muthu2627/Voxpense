import { createContext, useContext } from "react";

// Lets any screen open the voice panel (the Speak buttons, Home's "Tap and speak").
// Provided by AppShell, which owns the panel.
export const VoiceContext = createContext({ openVoice: () => {} });

export function useVoice() {
  return useContext(VoiceContext);
}
