import { Injectable } from '@angular/core';
import { AiMessage, LLMMessage } from '../ai-message';
import { ChatEntry } from '../chat-entry';
import { StrategistEntry } from '../agents/strategist/strategist.types';

/**
 * Service to persist the current message history of the ai-chat service in the session Storage
 */
@Injectable({
  providedIn: 'root'
})
export class AiChatStorageService {

  private static readonly historyKey = "aiChatHistory"
  private static readonly entriesKey = "aiChatEntries"

  constructor() { }

  /**
   * Save the messages to session storage.
   * @param messages The messages to save to session storage.
   */
  public persistHistory(messages : AiMessage[]) {
    const history : LLMMessage[] = []

    for (const message of messages) {
      history.push(message.export())
    }

    sessionStorage.setItem(AiChatStorageService.historyKey, JSON.stringify(history))
  }

  /**
   * Read the history from session storage.
   * @returns The history in the session storage.
   */
  public readHistory() : AiMessage[] {
    const history : AiMessage[] = []
    let freeId : number = 0

    const storageContent : string | null = sessionStorage.getItem(AiChatStorageService.historyKey)
    if (!storageContent) return history

    const storageHistory : LLMMessage[] = JSON.parse(storageContent)

    for (const message of storageHistory) {
      history.push(new AiMessage(freeId, message.content, message.role === "assistant"))
      freeId += 1
    }

    return history
  }

  public persistEntries(entries: ChatEntry[]): void {
    const stored = entries.map((entry) => entry.kind === "message"
      ? { kind: "message", id: entry.id, messageId: entry.message.id }
      : entry);
    sessionStorage.setItem(AiChatStorageService.entriesKey, JSON.stringify(stored));
  }

  public readEntries(messages: AiMessage[]): ChatEntry[] {
    const content = sessionStorage.getItem(AiChatStorageService.entriesKey);
    if (!content) {
      return messages.map((message) => ({
        kind: "message",
        id: `message-${message.id}`,
        message,
      }));
    }
    const byId = new Map(messages.map((message) => [message.id, message]));
    const stored = JSON.parse(content) as Array<Record<string, unknown>>;
    const entries: ChatEntry[] = [];
    for (const entry of stored) {
      const kind = entry["kind"];
      const messageId = entry["messageId"];
      if (kind === "message" && typeof messageId === "number") {
        const message = byId.get(messageId);
        if (message) entries.push({ kind: "message", id: String(entry["id"]), message });
      } else if (kind === "strategist") {
        entries.push(entry as unknown as StrategistEntry);
      }
    }
    return entries;
  }

  public clearEntries(): void {
    sessionStorage.removeItem(AiChatStorageService.entriesKey);
  }
}
