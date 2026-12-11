from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    VerificarDniView,
    GoogleAuthConfigView,
    GoogleAuthView,
    VincularGoogleView,
    LogoutView,
    DevLoginView,
    LoginView,
    RegistroView,
    PasswordResetRequestView,
    PasswordResetView,
    PasswordResetConfirmView,
    BusquedaUniversalView,
    PerfilUsuarioView,
    ListaUsuariosAdminView,
)

urlpatterns = [
    path("auth/verificar-dni/", VerificarDniView.as_view(), name="verificar-dni"),
    path("auth/google/config/", GoogleAuthConfigView.as_view(), name="google-auth-config"),
    path("auth/google/", GoogleAuthView.as_view(), name="google-auth"),
    path("auth/vincular-google/", VincularGoogleView.as_view(), name="vincular-google"),
    path("auth/dev-login/", DevLoginView.as_view(), name="dev-login"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/registro/", RegistroView.as_view(), name="registro"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/password-reset/", PasswordResetRequestView.as_view(), name="password-reset-request"),
    path("auth/password-reset-solicitud/", PasswordResetRequestView.as_view(), name="password-reset"),
    path("auth/password-reset-confirm/", PasswordResetConfirmView.as_view(), name="password-reset-confirm"),

    path("auth/perfil/", PerfilUsuarioView.as_view(), name="perfil-usuario"),
    path("admin/usuarios/", ListaUsuariosAdminView.as_view(), name="admin-usuarios-lista"),
    path("busqueda-universal/", BusquedaUniversalView.as_view(), name="busqueda-universal"),
]


