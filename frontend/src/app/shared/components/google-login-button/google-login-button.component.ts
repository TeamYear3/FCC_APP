import {
  AfterViewInit,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  OnInit,
  Output,
  ViewChild,
  inject,
  signal,
} from '@angular/core';
import { AuthService } from '../../../core/auth/auth.service';

@Component({
  selector: 'app-google-login-button',
  standalone: true,
  imports: [],
  templateUrl: './google-login-button.component.html',
  styleUrl: './google-login-button.component.css',
})
export class GoogleLoginButtonComponent implements OnInit, AfterViewInit {
  private readonly authService = inject(AuthService, { optional: true });
  private renderScheduled = false;

  @Input() label = 'Iniciar sesión con Google';
  @Input() disabled = false;
  @Input() useNativeButton = false;
  @Output() loginClick = new EventEmitter<void>();

  @ViewChild('googleButtonContainer') googleButtonContainer?: ElementRef<HTMLDivElement>;

  readonly isNativeRendered = signal<boolean>(false);

  ngOnInit(): void {
    if (this.useNativeButton && this.authService) {
      this.tryRenderNativeButton();
    }
  }

  ngAfterViewInit(): void {
    if (this.useNativeButton && this.authService && !this.isNativeRendered()) {
      this.tryRenderNativeButton();
    }
  }

  private tryRenderNativeButton(): void {
    if (!this.authService || typeof this.authService.renderButton !== 'function' || this.renderScheduled) {
      return;
    }
    this.renderScheduled = true;
    setTimeout(async () => {
      try {
        const container = this.googleButtonContainer?.nativeElement;
        if (container && this.authService) {
          const parentWidth = container.parentElement?.clientWidth || 320;
          const buttonWidth = Math.min(Math.max(parentWidth, 240), 400);
          const rendered = await this.authService.renderButton(container, {
            type: 'standard',
            theme: 'filled_black',
            size: 'large',
            shape: 'pill',
            width: buttonWidth,
            text: 'signin_with',
            locale: 'es',
          });
          this.isNativeRendered.set(rendered !== false);
        }
      } finally {
        this.renderScheduled = false;
      }
    }, 50);
  }

  onClick(): void {
    if (!this.disabled) {
      this.loginClick.emit();
    }
  }
}

