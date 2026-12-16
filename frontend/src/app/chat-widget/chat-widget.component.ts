import { Component, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService } from '../core/api.service';

interface ChatMessage {
  from: 'bot' | 'user';
  text: string;
  recs?: any[];
}

@Component({
  selector: 'app-chat-widget',
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
    @if (open()) {
      <div class="chat-panel">
        <div class="chat-head">
          <strong>Cloud Kitchen Assistant</strong>
          <button class="close" (click)="open.set(false)">×</button>
        </div>
        <div class="chat-body">
          @for (m of messages(); track $index) {
            <div class="msg" [class.user]="m.from === 'user'">
              <div class="bubble">{{ m.text }}</div>
              @if (m.recs?.length) {
                <div class="recs">
                  @for (r of m.recs; track r.id) {
                    <a class="rec" [routerLink]="['/kitchens', r.kitchen?.id]">
                      <img [src]="r.image_url" [alt]="r.name" />
                      <span class="rec-info">
                        <strong>{{ r.name }}</strong>
                        <em>{{ r.kitchen?.name }} · {{ '$' + r.price }}</em>
                        @if (r.reason) { <small>{{ r.reason }}</small> }
                      </span>
                    </a>
                  }
                </div>
              }
            </div>
          }
          @if (busy()) { <div class="msg"><div class="bubble muted">Thinking…</div></div> }
        </div>
        @if (prompts().length && messages().length <= 1) {
          <div class="prompts">
            @for (p of prompts(); track p) {
              <button class="prompt" (click)="send(p)">{{ p }}</button>
            }
          </div>
        }
        <div class="chat-input">
          <input [(ngModel)]="draft" (keyup.enter)="send()"
                 placeholder="Ask for food recommendations…" [disabled]="busy()" />
          <button (click)="send()" [disabled]="busy() || !draft.trim()">➤</button>
        </div>
      </div>
    }
    <button class="fab" (click)="toggle()" [class.open]="open()">🍔</button>
  `,
  styles: [`
    .fab { position: fixed; bottom: 1.25rem; right: 1.25rem; width: 56px; height: 56px;
      border-radius: 50%; border: 0; background: #e8590c; color: #fff; font-size: 1.4rem;
      cursor: pointer; box-shadow: 0 4px 14px rgba(0,0,0,.25); z-index: 100; }
    .fab.open { transform: rotate(90deg); }
    .chat-panel { position: fixed; bottom: 5.5rem; right: 1.25rem; width: 360px;
      max-width: calc(100vw - 2rem); height: 480px; max-height: 70vh;
      background: #fff; border: 1px solid #e9ecef; border-radius: 14px;
      box-shadow: 0 8px 30px rgba(0,0,0,.2); display: flex; flex-direction: column; z-index: 100; }
    .chat-head { display: flex; justify-content: space-between; align-items: center;
      padding: .7rem 1rem; border-bottom: 1px solid #eee; }
    .close { border: 0; background: none; font-size: 1.4rem; cursor: pointer; color: #868e96; }
    .chat-body { flex: 1; overflow-y: auto; padding: .75rem; display: flex;
      flex-direction: column; gap: .6rem; }
    .msg { display: flex; }
    .msg.user { justify-content: flex-end; }
    .bubble { background: #f1f3f5; border-radius: 12px; padding: .55rem .8rem;
      font-size: .9rem; max-width: 85%; white-space: pre-line; }
    .msg.user .bubble { background: #e8590c; color: #fff; }
    .bubble.muted { color: #868e96; font-style: italic; }
    .recs { display: flex; flex-direction: column; gap: .4rem; margin-top: .5rem; }
    .rec { display: flex; gap: .6rem; align-items: center; border: 1px solid #eee;
      border-radius: 10px; padding: .4rem; text-decoration: none; color: inherit; }
    .rec:hover { border-color: #e8590c; }
    .rec img { width: 44px; height: 44px; object-fit: cover; border-radius: 8px; background: #f1f3f5; }
    .rec-info { display: flex; flex-direction: column; font-size: .82rem; }
    .rec-info em { color: #868e96; font-style: normal; }
    .rec-info small { color: #e8590c; }
    .prompts { display: flex; flex-wrap: wrap; gap: .4rem; padding: .5rem .75rem;
      border-top: 1px solid #f1f3f5; }
    .prompt { font-size: .78rem; border: 1px solid #e8590c; color: #e8590c;
      background: #fff; border-radius: 999px; padding: .3rem .65rem; cursor: pointer; }
    .prompt:hover { background: #fff4e6; }
    .chat-input { display: flex; gap: .5rem; padding: .6rem .75rem;
      border-top: 1px solid #eee; }
    .chat-input input { flex: 1; border: 1px solid #dee2e6; border-radius: 8px;
      padding: .5rem .7rem; font: inherit; font-size: .9rem; }
    .chat-input button { border: 0; background: #e8590c; color: #fff; border-radius: 8px;
      padding: 0 .9rem; cursor: pointer; }
    .chat-input button:disabled { opacity: .5; }
  `],
})
export class ChatWidgetComponent {
  private api = inject(ApiService);

  open = signal(false);
  busy = signal(false);
  draft = '';
  messages = signal<ChatMessage[]>([]);
  prompts = signal<string[]>([]);
  greeted = false;

  toggle() {
    const now = !this.open();
    this.open.set(now);
    if (now && !this.greeted) {
      this.greeted = true;
      this.send('hi');
    }
  }

  send(text?: string) {
    const msg = (text ?? this.draft).trim();
    if (!msg || this.busy()) return;
    this.draft = '';
    this.messages.update(m => [...m, { from: 'user', text: msg }]);
    this.busy.set(true);
    this.api.chat(msg).subscribe({
      next: r => {
        this.busy.set(false);
        this.messages.update(m => [...m, {
          from: 'bot', text: r.reply || '…', recs: r.recommendations || [],
        }]);
        if (r.quick_prompts?.length) this.prompts.set(r.quick_prompts);
      },
      error: () => {
        this.busy.set(false);
        this.messages.update(m => [...m, {
          from: 'bot', text: 'Sorry, I hit a snag — try again in a moment.',
        }]);
      },
    });
  }
}
