import { Component, OnInit, effect, inject, signal } from '@angular/core';

import { Router, ActivatedRoute } from '@angular/router';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import {
  AuthService,
  PendingGoogleDniVerification,
  VerificarDniResponse,
} from '../../core/auth/auth.service';
import { GoogleLoginButtonComponent } from '../../shared/components/google-login-button/google-login-button.component';
import { FieldErrorComponent } from '../../shared/components/field-error/field-error.component';
import { extractApiErrorMessage } from '../../core/utils/error-formatter.util';

@Component({
  selector: 'app-autenticacion',
  standalone: true,
  imports: [ReactiveFormsModule, GoogleLoginButtonComponent, FieldErrorComponent],
  templateUrl: './autenticacion.component.html',
  styleUrl: './autenticacion.component.css',
})
export class AutenticacionComponent implements OnInit {
  private readonly authService = inject(AuthService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly fb = inject(FormBuilder);

  readonly mode = signal<'login' | 'registro' | 'google-dni' | 'reset-request' | 'reset-confirm'>('login');
  readonly registroStep = signal<'dni' | 'datos'>('dni');
  readonly clienteVerificado = signal<VerificarDniResponse | null>(null);
  readonly pendingGoogleDni = signal<PendingGoogleDniVerification | null>(null);
  readonly errorMessage = signal<string | null>(null);
  readonly successMessage = signal<string | null>(null);
  readonly isInitializing = signal<boolean>(true);
  readonly isSubmitting = signal<boolean>(false);

  // Señales de visibilidad de contraseñas (TK139)
  readonly showLoginPassword = signal<boolean>(false);
  readonly showRegisterPassword = signal<boolean>(false);
  readonly showRegisterConfirmPassword = signal<boolean>(false);
  readonly showResetPassword = signal<boolean>(false);
  readonly showResetConfirmPassword = signal<boolean>(false);

  loginForm!: FormGroup;
  verificarDniForm!: FormGroup;
  googleDniForm!: FormGroup;
  registroForm!: FormGroup;
  resetRequestForm!: FormGroup;
  resetConfirmForm!: FormGroup;

  resetUid: string | null = null;
  resetToken: string | null = null;

  constructor() {
    effect(() => {
      const err = this.authService.authErrorSignal();
      if (err) {
        this.errorMessage.set(err);
      }
    });

    effect(() => {
      const pending = this.authService.pendingGoogleDniSignal?.();
      this.pendingGoogleDni.set(pending ?? null);
      if (pending) {
        this.mode.set('google-dni');
        this.googleDniForm?.reset();
      }
    });

    this.initForms();
  }

  private initForms(): void {
    const dniValidators = [Validators.required, Validators.pattern(/^[\d.\-\s]{7,15}$/)];

    this.loginForm = this.fb.group({
      email: ['', [Validators.required, Validators.email]],
      password: ['', [Validators.required, Validators.minLength(6)]],
    });

    this.verificarDniForm = this.fb.group({
      dni_cuit: ['', dniValidators],
    });

    this.googleDniForm = this.fb.group({
      dni_cuit: ['', dniValidators],
    });

    this.registroForm = this.fb.group(
      {
        nombre: ['', [Validators.required, Validators.minLength(2)]],
        apellido: ['', [Validators.required, Validators.minLength(2)]],
        email: ['', [Validators.required, Validators.email]],
        password: ['', [Validators.required, Validators.minLength(6)]],
        confirmPassword: ['', [Validators.required]],
      },
      { validators: this.passwordMatchValidator },
    );

    this.resetRequestForm = this.fb.group({
      email: ['', [Validators.required, Validators.email]],
    });

    this.resetConfirmForm = this.fb.group(
      {
        password: ['', [Validators.required, Validators.minLength(6)]],
        confirmPassword: ['', [Validators.required]],
      },
      { validators: this.passwordMatchValidator },
    );
  }

  private passwordMatchValidator(g: FormGroup) {
    return g.get('password')?.value === g.get('confirmPassword')?.value ? null : { mismatch: true };
  }

  ngOnInit(): void {
    this.authService
      .initializeGoogleAuth()
      .then(() => {
        this.isInitializing.set(false);
      })
      .catch((err) => {
        console.error('Error al inicializar SDK de Google:', err);
        this.errorMessage.set(
          'No se pudo inicializar el servicio de autenticación con Google Identity Services.',
        );
        this.isInitializing.set(false);
      });

    this.route.queryParams.subscribe((params) => {
      this.resetUid = params['uid'] || params['uidb64'] || null;
      this.resetToken = params['token'] || null;

      if (this.resetToken) {
        this.mode.set('reset-confirm');
      }
    });
  }

  onGoogleLogin(): void {
    this.clearMessages();
    this.authService.loginWithGoogle();
  }

  changeMode(newMode: 'login' | 'registro' | 'google-dni' | 'reset-request' | 'reset-confirm'): void {
    this.clearMessages();
    this.mode.set(newMode);
    this.resetPasswordVisibility();

    if (newMode === 'login') this.loginForm.reset();
    if (newMode === 'registro') {
      this.registroStep.set('dni');
      this.clienteVerificado.set(null);
      this.verificarDniForm.reset();
      this.registroForm.reset();
    }
    if (newMode === 'google-dni') this.googleDniForm.reset();
    if (newMode === 'reset-request') this.resetRequestForm.reset();
    if (newMode === 'reset-confirm') this.resetConfirmForm.reset();
  }

  volverAPasoDni(): void {
    this.clearMessages();
    this.registroStep.set('dni');
    this.clienteVerificado.set(null);
    this.registroForm.reset();
  }

  cancelarGoogleDni(): void {
    this.authService.cancelarGoogleDni?.();
    this.changeMode('login');
  }

  toggleLoginPassword(): void {
    this.showLoginPassword.update((v) => !v);
  }

  toggleRegisterPassword(): void {
    this.showRegisterPassword.update((v) => !v);
  }

  toggleRegisterConfirmPassword(): void {
    this.showRegisterConfirmPassword.update((v) => !v);
  }

  toggleResetPassword(): void {
    this.showResetPassword.update((v) => !v);
  }

  toggleResetConfirmPassword(): void {
    this.showResetConfirmPassword.update((v) => !v);
  }

  private resetPasswordVisibility(): void {
    this.showLoginPassword.set(false);
    this.showRegisterPassword.set(false);
    this.showRegisterConfirmPassword.set(false);
    this.showResetPassword.set(false);
    this.showResetConfirmPassword.set(false);
  }

  private navigateByRole(): void {
    const role = this.authService.getUserRole() || 'cliente';
    if (role === 'admin') {
      this.router.navigate(['/admin/dashboard']);
    } else if (role === 'tecnico') {
      this.router.navigate(['/ordenes']);
    } else {
      this.router.navigate(['/portal-cliente']);
    }
  }

  onLoginSubmit(): void {
    if (this.loginForm.invalid) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const { email, password } = this.loginForm.value;
    this.authService.login(email, password).subscribe({
      next: () => {
        this.isSubmitting.set(false);
        this.navigateByRole();
      },
      error: (err) => {
        this.isSubmitting.set(false);
        const msg = extractApiErrorMessage(err, 'Correo electrónico o contraseña incorrectos.');
        this.errorMessage.set(msg);
      },
    });
  }

  onVerificarDniSubmit(): void {
    if (this.verificarDniForm.invalid) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const dniCuit = String(this.verificarDniForm.value.dni_cuit || '').trim();
    this.authService.verificarDni(dniCuit).subscribe({
      next: (res) => {
        this.isSubmitting.set(false);
        this.clienteVerificado.set(res);
        this.registroForm.reset({
          nombre: res.nombre || '',
          apellido: res.apellido || '',
          email: '',
          password: '',
          confirmPassword: '',
        });
        this.registroStep.set('datos');
      },
      error: (err) => {
        this.isSubmitting.set(false);
        const msg = extractApiErrorMessage(
          err,
          'No encontramos un cliente precargado con ese DNI o CUIT.',
        );
        this.errorMessage.set(msg);
      },
    });
  }

  onRegistroSubmit(): void {
    const cliente = this.clienteVerificado();
    if (this.registroForm.invalid || !cliente) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const { nombre, apellido, email, password } = this.registroForm.value;
    this.authService
      .registro(cliente.dni_cuit, nombre || cliente.nombre, apellido || cliente.apellido, email, password)
      .subscribe({
        next: () => {
          this.isSubmitting.set(false);
          this.changeMode('login');
          this.successMessage.set('Registro exitoso. Ya puedes iniciar sesión.');
        },
        error: (err) => {
          this.isSubmitting.set(false);
          const msg = extractApiErrorMessage(err, 'No se pudo completar el registro.');
          this.errorMessage.set(msg);
        },
      });
  }

  onGoogleDniSubmit(): void {
    if (this.googleDniForm.invalid) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const dniCuit = String(this.googleDniForm.value.dni_cuit || '').trim();
    this.authService.completarGoogleConDni(dniCuit).subscribe({
      next: () => {
        this.isSubmitting.set(false);
        this.navigateByRole();
      },
      error: (err) => {
        this.isSubmitting.set(false);
        const msg = extractApiErrorMessage(
          err,
          'No se pudo verificar tu DNI/CUIT con la cuenta de Google.',
        );
        this.errorMessage.set(msg);
      },
    });
  }

  onResetRequestSubmit(): void {
    if (this.resetRequestForm.invalid) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const { email } = this.resetRequestForm.value;
    this.authService.requestPasswordReset(email).subscribe({
      next: (res) => {
        this.isSubmitting.set(false);
        this.successMessage.set(
          res.detail || 'Se envió un correo de recuperación si la cuenta existe.',
        );
        this.resetRequestForm.reset();
      },
      error: (err) => {
        this.isSubmitting.set(false);
        const msg = extractApiErrorMessage(
          err,
          'No se pudo solicitar la recuperación de contraseña.',
        );
        this.errorMessage.set(msg);
      },
    });
  }

  onResetConfirmSubmit(): void {
    if (this.resetConfirmForm.invalid || !this.resetToken) return;
    this.clearMessages();
    this.isSubmitting.set(true);

    const { password } = this.resetConfirmForm.value;
    this.authService.confirmPasswordReset(this.resetUid || '', this.resetToken, password).subscribe({
      next: (res) => {
        this.isSubmitting.set(false);
        this.changeMode('login');
        this.successMessage.set(
          res.detail || 'Contraseña restablecida correctamente. Ya puedes iniciar sesión.',
        );

        this.router.navigate([], {
          queryParams: { uid: null, uidb64: null, token: null, action: null },
          queryParamsHandling: 'merge',
        });
      },
      error: (err) => {
        this.isSubmitting.set(false);
        const msg = extractApiErrorMessage(
          err,
          'Token inválido o expirado. Vuelve a solicitar la recuperación.',
        );
        this.errorMessage.set(msg);
      },
    });
  }

  private clearMessages(): void {
    this.errorMessage.set(null);
    this.successMessage.set(null);
  }
}
