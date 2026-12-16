import { Component, inject } from '@angular/core';
import { RouterLink, RouterOutlet } from '@angular/router';
import { CartService } from './core/cart.service';
import { AuthService } from './core/auth.service';
import { ChatWidgetComponent } from './chat-widget/chat-widget.component';

@Component({
  imports: [RouterOutlet, RouterLink, ChatWidgetComponent],
  selector: 'app-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {
  protected readonly cartCount = inject(CartService).count;
  protected readonly auth = inject(AuthService);
}
