import { ComponentFixture, TestBed } from '@angular/core/testing';
import { GoogleLoginButtonComponent } from './google-login-button.component';
import { By } from '@angular/platform-browser';
import { vi } from 'vitest';
import { AuthService } from '../../../core/auth/auth.service';

describe('GoogleLoginButtonComponent', () => {
  let component: GoogleLoginButtonComponent;
  let fixture: ComponentFixture<GoogleLoginButtonComponent>;
  let mockAuthService: {
    renderButton: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    TestBed.resetTestingModule();
    mockAuthService = {
      renderButton: vi.fn().mockResolvedValue(true),
    };

    await TestBed.configureTestingModule({
      imports: [GoogleLoginButtonComponent],
      providers: [
        { provide: AuthService, useValue: mockAuthService },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(GoogleLoginButtonComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('should emit loginClick event when clicked and not disabled', () => {
    const emitSpy = vi.spyOn(component.loginClick, 'emit');
    const buttonElement = fixture.debugElement.query(By.css('button'));
    buttonElement.triggerEventHandler('click', null);
    expect(emitSpy).toHaveBeenCalled();
  });

  it('should not emit loginClick event when clicked and disabled', () => {
    fixture.componentRef.setInput('disabled', true);
    fixture.detectChanges();

    const emitSpy = vi.spyOn(component.loginClick, 'emit');
    component.onClick();
    expect(emitSpy).not.toHaveBeenCalled();
  });

  it('should preserve the same DOM container when useNativeButton renders successfully (TK253)', async () => {
    const containerBefore = component.googleButtonContainer?.nativeElement;
    fixture.componentRef.setInput('useNativeButton', true);
    fixture.detectChanges();
    component.ngOnInit();

    await new Promise((resolve) => setTimeout(resolve, 80));
    fixture.detectChanges();

    expect(mockAuthService.renderButton).toHaveBeenCalledWith(containerBefore, expect.any(Object));
    expect(component.isNativeRendered()).toBe(true);
    expect(component.googleButtonContainer?.nativeElement).toBe(containerBefore);
    expect(fixture.debugElement.query(By.css('button'))).toBeNull();
  });

  it('should keep fallback button visible when renderButton resolves false (TK253)', async () => {
    mockAuthService.renderButton.mockResolvedValue(false);
    fixture.componentRef.setInput('useNativeButton', true);
    fixture.detectChanges();
    component.ngOnInit();

    await new Promise((resolve) => setTimeout(resolve, 80));
    fixture.detectChanges();

    expect(component.isNativeRendered()).toBe(false);
    expect(fixture.debugElement.query(By.css('button'))).not.toBeNull();
  });
});

