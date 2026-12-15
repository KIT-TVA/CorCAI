import {
  AfterViewChecked,
  Component,
  ElementRef,
  ViewChild,
  inject,
} from "@angular/core";
import { MatFormFieldModule } from "@angular/material/form-field";
import { MatInputModule } from "@angular/material/input";
import { MatChipsModule } from "@angular/material/chips";
import { MatListModule } from "@angular/material/list";
import { MatCardModule } from "@angular/material/card";
import { MatButtonModule } from "@angular/material/button";
import { MatIconModule } from "@angular/material/icon";
import { MatMenuModule } from "@angular/material/menu";
import { MatCheckboxModule } from "@angular/material/checkbox";
import { AiMessage } from "../../services/ai-chat/ai-message";
import {
  AiChatService,
  LLM_PROVIDERS,
  LLMProviderOption,
} from "../../services/ai-chat/ai-chat.service";
import {
  FormBuilder,
  FormGroup,
  FormsModule,
  ReactiveFormsModule,
} from "@angular/forms";
import { MatTooltipModule } from "@angular/material/tooltip";
import { Message } from "@openng/optimus-ui/message";
import { Toolbar } from "@openng/optimus-ui/toolbar";
import { Button } from "@openng/optimus-ui/button";
import { Textarea } from "@openng/optimus-ui/textarea";
import { Menu } from "@openng/optimus-ui/menu";
import { MenuItem } from "@openng/optimus-ui/api";
import { StrategyProposalCardComponent } from "./agents/strategist/strategy-proposal-card.component";
import { ChatEntry } from "../../services/ai-chat/chat-entry";

/**
 * Component for showing a dialog between user and the llm chat defined in the backend.
 */
@Component({
  selector: "app-ai-chat",
  imports: [
    MatChipsModule,
    MatInputModule,
    MatFormFieldModule,
    MatListModule,
    MatCardModule,
    MatButtonModule,
    MatIconModule,
    MatMenuModule,
    MatCheckboxModule,
    FormsModule,
    ReactiveFormsModule,
    MatTooltipModule,
    Message,
    Toolbar,
    Button,
    Textarea,
    Menu,
    StrategyProposalCardComponent,
  ],
  templateUrl: "./ai-chat.component.html",
  standalone: true,
  styleUrl: "./ai-chat.component.css",
})
export class AiChatComponent implements AfterViewChecked {
  private fb = inject(FormBuilder);

  @ViewChild("messageContainer")
  private messageContainer!: ElementRef<HTMLDivElement>;

  private _chatservice: AiChatService;
  private _questionGroup: FormGroup = this.fb.group({
    question: "",
  });
  private _lastEntriesSignature = "";

  modelMenuItems: MenuItem[] = LLM_PROVIDERS.map((p) => ({
    label: p.label,
    command: () => this.selectProvider(p),
  }));

  /** Inserted by Angular inject() migration for backwards compatibility */
  constructor(...args: unknown[]);

  constructor() {
    const aichatservice = inject(AiChatService);

    this._chatservice = aichatservice;
  }

  /** Scroll to the bottom when an entry is added or a Strategist entry changes status. */
  ngAfterViewChecked(): void {
    const signature = this.chatEntries
      .map((entry) => entry.kind === "strategist" ? `${entry.id}:${entry.status}` : entry.id)
      .join("|");
    if (signature !== this._lastEntriesSignature) {
      this._lastEntriesSignature = signature;
      this.scrollToBottom();
    }
  }

  private scrollToBottom(): void {
    const el = this.messageContainer?.nativeElement;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }

  public onEnter(event: Event) {
    event.preventDefault();
    this.addMessage();
  }

  public addMessage(): void {
    if (!this._questionGroup.get("question")!.value.trim()) return;
    if (
      this._chatservice.addMessage(this._questionGroup.get("question")!.value)
    ) {
      this._questionGroup.get("question")!.setValue("");
    }
  }

  public deleteHistory(): void {
    this._chatservice.deleteHistory();
  }

  public acceptStrategistEntry(entryId: string): void {
    this._chatservice.acceptStrategistEntry(entryId);
  }

  public redirectStrategistEntry(entryId: string, feedback: string): void {
    this._chatservice.redirectStrategistEntry(entryId, feedback);
  }

  public getResponseType(message: AiMessage): "info" | "secondary" {
    return message.isResponse ? "secondary" : "info";
  }

  public getChatRole(message: AiMessage): string {
    return message.isResponse ? "message-response" : "message-question";
  }

  public get messages(): AiMessage[] {
    return this._chatservice.messages;
  }

  public get chatEntries(): ChatEntry[] {
    return this._chatservice.chatEntries;
  }

  public isApplicableSynthesisMessage(message: AiMessage): boolean {
    return this._chatservice.isSynthesisResponse(message);
  }

  public applySynthesisMessage(message: AiMessage): void {
    this._chatservice.applySynthesisToTarget(message);
  }

  public getSynthesisProviderLabel(message: AiMessage): string {
    return this._chatservice.getSynthesisProviderLabel(message);
  }

  public getSynthesisStatementLabel(message: AiMessage): string {
    return this._chatservice.getSynthesisStatementLabel(message);
  }

  public get questionGroup(): FormGroup {
    return this._questionGroup;
  }

  public get selectedProviderLabel(): string {
    return this._chatservice.selectedProvider.label;
  }

  public get synthesisInProgress(): boolean {
    return this._chatservice.synthesisInProgress;
  }

  private selectProvider(provider: LLMProviderOption): void {
    this._chatservice.selectedProvider = provider;
  }
}
