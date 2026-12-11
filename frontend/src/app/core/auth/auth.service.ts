import { Injectable, NgZone, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { BehaviorSubject, Observable, firstValueFrom } from 'rxjs';
import { tap } from 'rxjs/operators';
import { environment } from '../../../environments/environment';

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: unknown) => void;
          prompt: (notification?: (notification: unknown) => void) => void;
          renderButton: (parent: HTMLElement, options: unknown) => void;
          disableAutoSelect: () => void;
          revoke: (hint: string, callback: () => void) => void;
        };
        oauth2?: unknown;
      };
    };
  }
}

export interface GoogleCredentialResponse {
  credential?: string;
  select_by?: string;
}

export interface GooglePromptNotification {
  isNotDisplayed: () => boolean;
  isSkippedMoment: () => boolean;
  getNotDisplayedReason: () => string;
}

export interface VerificarDniResponse {
  dni_cuit: string;
  tipo_documento: 'DNI' | 'CUIT';
  nombre: string;
  apellido: string;
  tiene_email_precargado: boolean;
  email_enmascarado: string;
}

export interface PendingGoogleDniVerification {
  email: string;
  idToken: string;
}

export interface PerfilUsuarioResponse {
  id: string;
  email: string;
  nombre: string;
  apellido: string;
  rol: string;
  telefono?: string;
  google_vinculado?: boolean;
}

export interface ActualizarPerfilRequest {
  nombre?: string;
  apellido?: string;
  email?: string;
  telefono?: string | null;
  password_actual?: string;
  nueva_password?: string;
}

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private readonly scriptUrl = 'https://accounts.google.com/gsi/client';
  private scriptLoaded = false;
  private scriptLoadingPromise: Promise<void> | null = null;
  private googleInitPromise: Promise<void> | null = null;
  private resolvedGoogleClientId: string | null = null;

  private readonly idTokenSubject = new BehaviorSubject<string | null>(this.getStoredToken());
  readonly idToken$: Observable<string | null> = this.idTokenSubject.asObservable();
  readonly idTokenSignal = signal<string | null>(this.getStoredToken());
  readonly isSdkInitialized = signal<boolean>(false);
  readonly userRoleSignal = signal<'admin' | 'tecnico' | 'cliente' | null>(this.extractRoleFromToken(this.getStoredToken()));
  readonly authErrorSignal = signal<string | null>(null);
  readonly pendingGoogleDniSignal = signal<PendingGoogleDniVerification | null>(null);

  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly ngZone = inject(NgZone);

  constructor() {
    // Al instanciar, verificamos si ya existe un token en memoria/localStorage para sincronizar el rol
    const token = this.getStoredToken();
    if (token) {
      this.userRoleSignal.set(this.extractRoleFromToken(token));
    }
  }

  private getStoredToken(): string | null {
    if (typeof localStorage !== 'undefined') {
      return localStorage.getItem('fcc_auth_token');
    }
    return null;
  }

  /**
   * Resuelve el Google OAuth Client ID priorizando window.__env, environment y luego
   * el endpoint backend GET /api/auth/google/config/ como única fuente de verdad (.env).
   */
  private async resolveGoogleClientId(): Promise<string> {
    const windowClientId = String(
      (typeof window !== 'undefined' && (window as any).__env?.GOOGLE_CLIENT_ID) || ''
    ).trim();
    if (windowClientId) {
      this.resolvedGoogleClientId = windowClientId;
      return windowClientId;
    }

    const envClientId = (environment.googleClientId || '').trim();
    if (envClientId) {
      this.resolvedGoogleClientId = envClientId;
      return envClientId;
    }

    if (this.resolvedGoogleClientId !== null) {
      return this.resolvedGoogleClientId;
    }

    try {
      const config = await firstValueFrom(
        this.http.get<{ client_id?: string; configured?: boolean }>(
          `${environment.apiUrl}/auth/google/config/`
        )
      );
      const backendClientId = (config?.client_id || '').trim();
      this.resolvedGoogleClientId = backendClientId;
      return backendClientId;
    } catch (err) {
      console.warn('No se pudo obtener la configuración de Google OAuth desde el backend:', err);
      return '';
    }
  }

  /**
   * Inicializa el SDK de Google Identity Services consumiendo las variables de entorno
   * o la configuración pública provista por el backend.
   * Garantiza idempotencia: si ya está inicializado, no repite la inicialización.
   */
  initializeGoogleAuth(): Promise<void> {
    if (this.isSdkInitialized()) {
      return Promise.resolve();
    }

    if (this.googleInitPromise) {
      return this.googleInitPromise;
    }

    this.googleInitPromise = this.loadGoogleScript()
      .then(async () => {
        if (this.isSdkInitialized()) {
          return;
        }

        if (typeof window !== 'undefined' && window.google?.accounts?.id) {
          const clientId = await this.resolveGoogleClientId();

          if (!clientId) {
            console.warn('Google Client ID no configurado en este entorno.');
            return;
          }

          window.google.accounts.id.initialize({
            client_id: clientId,
            callback: (response: GoogleCredentialResponse) => {
              this.ngZone.run(() => this.handleCredentialResponse(response));
            },
            auto_select: false,
            cancel_on_tap_outside: true
          });

          this.isSdkInitialized.set(true);
        } else {
          throw new Error('Google Identity Services SDK no disponible en window.google');
        }
      })
      .finally(() => {
        this.googleInitPromise = null;
      });

    return this.googleInitPromise;
  }

  /**
   * Captura la respuesta del callback de Google (ID Token credential) y la transmite al servicio.
   */
  handleCredentialResponse(response: GoogleCredentialResponse): void {
    if (response && response.credential) {
      const credential = response.credential;
      this.prepareTokenForServer(credential);
    } else {
      console.error('Respuesta de credencial de Google inválida:', response);
    }
  }

  /**
   * Almacena o limpia el token JWT activo, actualizando los observadores y señales.
   */
  setToken(token: string | null): void {
    this.idTokenSubject.next(token);
    this.idTokenSignal.set(token);
    const role = this.extractRoleFromToken(token);
    this.userRoleSignal.set(role);

    if (typeof localStorage !== 'undefined') {
      if (token) {
        localStorage.setItem('fcc_auth_token', token);
      } else {
        localStorage.removeItem('fcc_auth_token');
      }
    }
  }

  /**
   * Devuelve el token actual activo.
   */
  getToken(): string | null {
    return this.idTokenSignal() || this.idTokenSubject.value || this.getStoredToken();
  }

  /**
   * Verifica si existe una sesión/token activa.
   */
  isAuthenticated(): boolean {
    return !!this.getToken();
  }

  /**
   * Decodifica el payload del JWT token almacenado utilizando base64url.
   */
  getDecodedToken(): Record<string, any> | null {
    const token = this.getToken();
    if (!token) return null;
    return this.decodeTokenString(token);
  }

  /**
   * Decodifica un string de token JWT arbitrario.
   */
  private decodeTokenString(token: string | null): Record<string, any> | null {
    if (!token) return null;
    try {
      const parts = token.split('.');
      if (parts.length !== 3) return null;
      const base64Url = parts[1];
      const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
      const jsonPayload = decodeURIComponent(
        atob(base64)
          .split('')
          .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
          .join('')
      );
      return JSON.parse(jsonPayload);
    } catch (error) {
      console.error('Error al decodificar JWT token:', error);
      return null;
    }
  }

  /**
   * Extrae el rol del usuario desde el payload del JWT decodificado (admin, tecnico, cliente).
   */
  getUserRole(): 'admin' | 'tecnico' | 'cliente' | null {
    return this.userRoleSignal() || this.extractRoleFromToken(this.getToken());
  }

  private extractRoleFromToken(token: string | null): 'admin' | 'tecnico' | 'cliente' | null {
    if (!token) return null;
    const decoded = this.decodeTokenString(token);
    if (!decoded) return null;
    const role = decoded['rol'] || decoded['role'] || decoded['user_role'];
    if (role === 'admin' || role === 'tecnico' || role === 'cliente') {
      return role;
    }
    return null;
  }

  /**
   * Cierra la sesión activa del usuario y limpia tokens.
   * Si notifyServer es true, notifica al backend para blacklistear el refresh token.
   * Si notifyServer es false (sesión ya expirada/inválida), solo limpia el estado local.
   */
  logout(notifyServer: boolean = true): void {
    const refreshToken = typeof localStorage !== 'undefined' ? localStorage.getItem('fcc_refresh_token') : null;
    if (notifyServer && refreshToken) {
      this.http.post(`${environment.apiUrl}/auth/logout/`, { refresh: refreshToken }).subscribe({
        next: () => console.log('Sesión invalidada en el servidor backend.'),
        error: (err) => console.warn('Error al invalidar token en el servidor:', err)
      });
    }
    if (typeof localStorage !== 'undefined') {
      localStorage.removeItem('fcc_refresh_token');
    }
    this.setToken(null);
  }

  /**
   * Obtiene un token JWT real desde el backend Django (/api/auth/dev-login/) para el rol seleccionado.
   */
  loginDev(role: 'admin' | 'tecnico' | 'cliente'): Observable<{ access: string; refresh: string }> {
    return this.http.post<{ access: string; refresh: string }>(`${environment.apiUrl}/auth/dev-login/`, { rol: role });
  }

  /**
   * Autenticación tradicional mediante email y contraseña.
   */
  login(email: string, password: string): Observable<{ access: string; refresh: string }> {
    return this.http.post<{ access: string; refresh: string }>(`${environment.apiUrl}/auth/login/`, { email, password }).pipe(
      tap((res) => {
        if (typeof localStorage !== 'undefined') {
          localStorage.setItem('fcc_refresh_token', res.refresh);
        }
        this.setToken(res.access);
      })
    );
  }

  /**
   * Verifica si un DNI o CUIT corresponde a un cliente precargado por el taller sin cuenta activa (TK254).
   */
  verificarDni(dniCuit: string): Observable<VerificarDniResponse> {
    return this.http.post<VerificarDniResponse>(`${environment.apiUrl}/auth/verificar-dni/`, {
      dni_cuit: dniCuit,
    });
  }

  /**
   * Registro controlado para clientes precargados por el administrador validados por DNI/CUIT (TK254).
   */
  registro(
    dniCuit: string,
    nombre: string,
    apellido: string,
    email: string,
    password: string
  ): Observable<any> {
    return this.http.post<any>(`${environment.apiUrl}/auth/registro/`, {
      dni_cuit: dniCuit,
      nombre,
      apellido,
      email,
      password,
    });
  }

  /**
   * Completa el primer acceso con Google OAuth vinculando la cuenta al cliente precargado por DNI/CUIT (TK254).
   */
  completarGoogleConDni(dniCuit: string): Observable<{ access: string; refresh: string }> {
    const pending = this.pendingGoogleDniSignal();
    const idToken = pending?.idToken || '';
    return this.http
      .post<{ access: string; refresh: string }>(`${environment.apiUrl}/auth/google/`, {
        id_token: idToken,
        dni_cuit: dniCuit,
      })
      .pipe(
        tap((res) => {
          this.pendingGoogleDniSignal.set(null);
          this.authErrorSignal.set(null);
          if (typeof localStorage !== 'undefined') {
            localStorage.setItem('fcc_refresh_token', res.refresh);
          }
          this.setToken(res.access);
        })
      );
  }

  /**
   * Cancela el flujo pendiente de verificación de DNI para Google OAuth.
   */
  cancelarGoogleDni(): void {
    this.pendingGoogleDniSignal.set(null);
    this.authErrorSignal.set(null);
  }

  /**
   * Solicitud de recuperación de contraseña.
   */
  requestPasswordReset(email: string): Observable<any> {
    return this.http.post<any>(`${environment.apiUrl}/auth/password-reset/`, { email });
  }

  /**
   * Confirmación y actualización de la nueva contraseña.
   */
  confirmPasswordReset(uid: string, token: string, newPassword: string): Observable<any> {
    return this.http.post<any>(`${environment.apiUrl}/auth/password-reset-confirm/`, {
      uid,
      token,
      password: newPassword,
      new_password: newPassword
    });
  }

  /**
   * Vincula una cuenta local existente con Google Identity Services.
   */
  vincularGoogle(email: string, password: string, idToken: string): Observable<{ access: string; refresh: string; detail?: string }> {
    return this.http.post<{ access: string; refresh: string; detail?: string }>(`${environment.apiUrl}/auth/vincular-google/`, {
      email,
      password,
      id_token: idToken
    }).pipe(
      tap((res) => {
        if (typeof localStorage !== 'undefined') {
          localStorage.setItem('fcc_refresh_token', res.refresh);
        }
        this.setToken(res.access);
      })
    );
  }

  /**
   * Obtiene la información detallada del perfil del Administrador.
   */
  obtenerPerfil(): Observable<PerfilUsuarioResponse> {
    return this.http.get<PerfilUsuarioResponse>(`${environment.apiUrl}/auth/perfil/`);
  }

  /**
   * Actualiza los datos del perfil y/o contraseña del Administrador.
   */
  actualizarPerfil(datos: ActualizarPerfilRequest): Observable<PerfilUsuarioResponse> {
    const payload: ActualizarPerfilRequest = {
      ...datos,
      ...(datos.telefono !== undefined && {
        telefono: datos.telefono && datos.telefono.trim() ? datos.telefono.trim() : null,
      }),
    };
    return this.http.patch<PerfilUsuarioResponse>(`${environment.apiUrl}/auth/perfil/`, payload);
  }

  /**
   * Envia el ID token capturado al servidor Backend Django (/api/auth/google/) para validar y emitir SimpleJWT.
   */
  private prepareTokenForServer(token: string): void {
    this.authErrorSignal.set(null);
    this.pendingGoogleDniSignal.set(null);
    this.http.post<{ access: string; refresh: string }>(`${environment.apiUrl}/auth/google/`, { id_token: token })
      .subscribe({
        next: (res) => {
          if (typeof localStorage !== 'undefined') {
            localStorage.setItem('fcc_refresh_token', res.refresh);
          }
          this.setToken(res.access);
          const role = this.getUserRole() || 'cliente';
          if (role === 'admin') {
            this.router.navigate(['/admin/dashboard']);
          } else if (role === 'tecnico') {
            this.router.navigate(['/ordenes']);
          } else {
            this.router.navigate(['/portal-cliente']);
          }
        },
        error: (err) => {
          console.error('Error al verificar credencial en el servidor Backend:', err);
          if (err.error?.code === 'dni_verification_required') {
            this.pendingGoogleDniSignal.set({
              email: err.error?.email || '',
              idToken: token,
            });
            this.authErrorSignal.set(
              err.error?.error ||
                'Ingresá tu DNI o CUIT para verificar si estás registrado como cliente del taller.'
            );
            return;
          }
          const msg = err.error?.error || err.error?.detail || 'Error al conectar con el servidor backend.';
          this.authErrorSignal.set(msg);
        }
      });
  }

  /**
   * Decodifica y retorna el objeto de usuario alojado en el JWT token.
   */
  getUserFromToken(): { id?: string; email?: string; nombre?: string; apellido?: string; role?: string } | null {
    const token = this.getStoredToken();
    if (!token) return null;
    try {
      const payloadBase64 = token.split('.')[1];
      if (!payloadBase64) return null;
      const decodedJson = atob(payloadBase64.replace(/-/g, '+').replace(/_/g, '/'));
      return JSON.parse(decodedJson);
    } catch {
      return null;
    }
  }

  /**
   * Renueva el access token expirado consumiendo el refresh token con el Backend Django (/api/auth/token/refresh/).
   * Persiste el nuevo refresh token rotado en localStorage para evitar 401 por token blacklisted.
   */
  refreshToken(): Observable<string | null> {
    const refresh = typeof localStorage !== 'undefined' ? localStorage.getItem('fcc_refresh_token') : null;
    if (!refresh) {
      return new Observable(subscriber => {
        subscriber.next(null);
        subscriber.complete();
      });
    }
    return new Observable(subscriber => {
      this.http.post<{ access: string; refresh?: string }>(`${environment.apiUrl}/auth/token/refresh/`, { refresh }).subscribe({
        next: (res) => {
          if (res.refresh && typeof localStorage !== 'undefined') {
            localStorage.setItem('fcc_refresh_token', res.refresh);
          }
          this.setToken(res.access);
          subscriber.next(res.access);
          subscriber.complete();
        },
        error: (err) => {
          console.error('Error al renovar token de acceso:', err);
          this.logout(false);
          this.router.navigate(['/autenticacion']);
          subscriber.next(null);
          subscriber.complete();
        }
      });
    });
  }

  /**
   * Despliega el flujo OAuth de Google presionado desde la acción del botón fallback.
   */
  loginWithGoogle(): void {
    this.authErrorSignal.set(null);
    if (!this.isSdkInitialized()) {
      console.warn('Intentando inicializar Google SDK antes de desplegar el prompt...');
      this.initializeGoogleAuth()
        .then(() => {
          if (!this.isSdkInitialized()) {
            this.authErrorSignal.set(
              'El inicio de sesión con Google no está configurado en este entorno.'
            );
            return;
          }
          this.promptGoogleLogin();
        })
        .catch(err => {
          console.error('Falló la inicialización al presionar login:', err);
          this.authErrorSignal.set(
            'No se pudo inicializar el servicio de autenticación con Google.'
          );
        });
      return;
    }
    this.promptGoogleLogin();
  }

  private promptGoogleLogin(): void {
    if (typeof window !== 'undefined' && window.google?.accounts?.id) {
      window.google.accounts.id.prompt((notification: unknown) => {
        const promptNotif = notification as GooglePromptNotification;
        if (promptNotif?.isNotDisplayed?.()) {
          const reason = promptNotif?.getNotDisplayedReason?.() || 'desconocido';
          console.warn('Google prompt no desplegado:', reason);
          this.ngZone.run(() => {
            this.authErrorSignal.set(
              'No se pudo abrir la ventana de Google. Verifica que tu navegador permita ventanas emergentes o utiliza el botón oficial de Google.'
            );
          });
        } else if (promptNotif?.isSkippedMoment?.()) {
          console.warn('Google prompt omitido por el usuario.');
        }
      });
    }
  }

  /**
   * Renderiza el botón oficial nativo de Google Identity Services en el contenedor provisto.
   * Retorna true si el botón se montó correctamente, o false si el SDK no está disponible/configurado.
   */
  async renderButton(
    element: HTMLElement,
    options: Record<string, unknown> = {
      type: 'standard',
      theme: 'filled_black',
      size: 'large',
      shape: 'pill',
      text: 'signin_with',
      locale: 'es',
      width: 320,
    }
  ): Promise<boolean> {
    try {
      if (!this.isSdkInitialized()) {
        await this.initializeGoogleAuth();
      }
      if (this.isSdkInitialized() && typeof window !== 'undefined' && window.google?.accounts?.id) {
        element.innerHTML = '';
        window.google.accounts.id.renderButton(element, options);
        return true;
      }
      return false;
    } catch (err) {
      console.warn('No se pudo inicializar Google SDK para renderButton:', err);
      return false;
    }
  }

  /**
   * Carga dinámicamente el script de Google Identity Services si no está pre-cargado.
   */
  private loadGoogleScript(): Promise<void> {
    if (this.scriptLoaded || (typeof window !== 'undefined' && window.google?.accounts?.id)) {
      this.scriptLoaded = true;
      return Promise.resolve();
    }

    if (this.scriptLoadingPromise) {
      return this.scriptLoadingPromise;
    }

    this.scriptLoadingPromise = new Promise((resolve, reject) => {
      if (typeof document === 'undefined') {
        resolve();
        return;
      }

      const script = document.createElement('script');
      script.src = this.scriptUrl;
      script.async = true;
      script.defer = true;
      script.onload = () => {
        this.scriptLoaded = true;
        resolve();
      };
      script.onerror = (error) => {
        this.scriptLoadingPromise = null;
        reject(new Error(`Error al cargar el script ${this.scriptUrl}: ${error}`));
      };

      document.head.appendChild(script);
    });

    return this.scriptLoadingPromise;
  }
}
