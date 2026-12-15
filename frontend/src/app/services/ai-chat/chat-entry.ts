import type { AiMessage } from "./ai-message";
import type { StrategistEntry } from "./agents/strategist/strategist.types";

export interface ChatMessageEntry {
  kind: "message";
  id: string;
  message: AiMessage;
}

export type ChatEntry = ChatMessageEntry | StrategistEntry;
