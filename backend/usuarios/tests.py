from django.test import TestCase
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from rest_framework.test import APIClient, APITestCase
from rest_framework import status
from django.urls import reverse
from django.conf import settings
from datetime import timedelta

User = get_user_model()

class UsuarioModelTest(TestCase):
    def test_creacion_usuario_default_rol_cliente(self):
        # Crear usuario local con contraseña
        usuario = User.objects.create_user(
            email="cliente@ejemplo.com",
            nombre="Juan",
            apellido="Pérez",
            password="securepassword123",
        )
        self.assertEqual(usuario.email, "cliente@ejemplo.com")
        self.assertEqual(usuario.nombre, "Juan")
        self.assertEqual(usuario.apellido, "Pérez")
        self.assertEqual(usuario.rol, "cliente")
        self.assertTrue(usuario.active)
        self.assertTrue(usuario.is_active)
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)

    def test_contrasena_hasheada_con_argon2(self):
        usuario = User.objects.create_user(
            email="hash@ejemplo.com",
            nombre="User",
            apellido="Hash",
            password="mysecretpassword",
        )
        # Verificar que la contraseña guardada empiece con el identificador de Argon2
        self.assertTrue(usuario.password.startswith("argon2"))

    def test_creacion_roles_especificos(self):
        usuario_admin = User.objects.create_user(
            email="admin_role@ejemplo.com",
            nombre="Admin",
            apellido="User",
            password="adminpassword123",
            rol="admin",
        )
        usuario_tecnico = User.objects.create_user(
            email="tecnico_role@ejemplo.com",
            nombre="Tecnico",
            apellido="User",
            password="tecnicopassword123",
            rol="tecnico",
        )
        self.assertEqual(usuario_admin.rol, "admin")
        self.assertEqual(usuario_tecnico.rol, "tecnico")

    def test_creacion_superuser(self):
        superuser = User.objects.create_superuser(
            email="superuser@ejemplo.com",
            nombre="Super",
            apellido="Admin",
            password="superpassword123",
        )
        self.assertEqual(superuser.email, "superuser@ejemplo.com")
        self.assertEqual(superuser.rol, "admin")
        self.assertTrue(superuser.is_staff)
        self.assertTrue(superuser.is_superuser)

    def test_email_unico_error(self):
        User.objects.create_user(
            email="unico@ejemplo.com",
            nombre="Original",
            apellido="User",
            password="password123",
        )
        with self.assertRaises((IntegrityError, ValueError)):
            User.objects.create_user(
                email="unico@ejemplo.com",
                nombre="Duplicado",
                apellido="User",
                password="password456",
            )


from unittest.mock import patch
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework import status

class GoogleAuthViewTest(APITestCase):
    def setUp(self):
        self.url = reverse('google-auth')

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_exitoso_usuario_existente_oauth(self, mock_verify):
        # Mock de la validación del token de Google
        mock_verify.return_value = {
            "email": "oauth_user@ejemplo.com",
            "given_name": "OAuth",
            "family_name": "User"
        }
        
        # Crear usuario OAuth (sin contraseña local)
        user = User.objects.create_user(
            email="oauth_user@ejemplo.com",
            nombre="OAuth",
            apellido="User",
            password=None
        )
        self.assertFalse(user.has_usable_password())

        response = self.client.post(self.url, {"id_token": "valid_token_123"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_desconocido_requiere_verificacion_dni(self, mock_verify):
        mock_verify.return_value = {
            "email": "nuevo_oauth@ejemplo.com",
            "given_name": "Nuevo",
            "family_name": "OAuth",
            "email_verified": True,
        }

        response = self.client.post(self.url, {"id_token": "new_token_123"})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["code"], "dni_verification_required")
        self.assertEqual(response.data["email"], "nuevo_oauth@ejemplo.com")
        self.assertFalse(User.objects.filter(email="nuevo_oauth@ejemplo.com").exists())

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_exitoso_con_dni_cliente_precargado(self, mock_verify):
        from clientes.models import Cliente

        cliente = Cliente.objects.create(
            nombre="Laura",
            apellido="Gómez",
            tipo_documento="DNI",
            dni_cuit="34555666",
            condicion_iva="CF",
        )
        mock_verify.return_value = {
            "email": "laura.google@gmail.com",
            "given_name": "Laura",
            "family_name": "Gómez",
            "sub": "google_sub_laura_1",
            "email_verified": True,
        }

        response = self.client.post(
            self.url,
            {"id_token": "new_token_laura", "dni_cuit": "34.555.666"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        user = User.objects.get(email="laura.google@gmail.com")
        self.assertEqual(user.nombre, "Laura")
        self.assertEqual(user.apellido, "Gómez")
        self.assertEqual(user.rol, "cliente")
        self.assertFalse(user.has_usable_password())

        cliente.refresh_from_db()
        self.assertEqual(cliente.usuario, user)
        self.assertEqual(cliente.email, "laura.google@gmail.com")

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_falla_si_email_no_coincide_con_precargado(self, mock_verify):
        from clientes.models import Cliente

        Cliente.objects.create(
            nombre="Martín",
            apellido="Silva",
            email="martin.real@gmail.com",
            tipo_documento="DNI",
            dni_cuit="33111222",
            condicion_iva="CF",
        )
        mock_verify.return_value = {
            "email": "otro.correo@gmail.com",
            "given_name": "Otro",
            "family_name": "Usuario",
            "sub": "google_sub_otro",
            "email_verified": True,
        }

        response = self.client.post(
            self.url,
            {"id_token": "token_otro", "dni_cuit": "33111222"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["code"], "email_mismatch")
        self.assertFalse(User.objects.filter(email="otro.correo@gmail.com").exists())

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_fallido_cuenta_local_existente(self, mock_verify):
        mock_verify.return_value = {
            "email": "local_user@ejemplo.com",
            "given_name": "Local",
            "family_name": "User"
        }

        # Crear usuario previo con contraseña local
        User.objects.create_user(
            email="local_user@ejemplo.com",
            nombre="Local",
            apellido="User",
            password="classicpassword123"
        )

        response = self.client.post(self.url, {"id_token": "local_token_123"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["code"], "link_required")
        self.assertIn("ya se encuentra registrada con inicio de sesión local", response.data["error"])

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_token_invalido(self, mock_verify):
        mock_verify.side_effect = ValueError("Token inválido")

        response = self.client.post(self.url, {"id_token": "invalid_or_expired"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Token de Google inválido o expirado", str(response.data))

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_login_google_exitoso_cuenta_vinculada_previamente(self, mock_verify):
        mock_verify.return_value = {
            "email": "vinculado@ejemplo.com",
            "given_name": "Vinculado",
            "family_name": "User",
            "sub": "google_uid_987654"
        }

        # Crear usuario con contraseña local Y google_id vinculado
        User.objects.create_user(
            email="vinculado@ejemplo.com",
            nombre="Vinculado",
            apellido="User",
            password="localpassword123",
            google_id="google_uid_987654"
        )

        response = self.client.post(self.url, {"id_token": "valid_token_vinculado"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        from rest_framework_simplejwt.tokens import AccessToken
        access_payload = AccessToken(response.data["access"])
        self.assertEqual(access_payload["rol"], "cliente")
        self.assertEqual(access_payload["email"], "vinculado@ejemplo.com")
        self.assertEqual(access_payload["nombre"], "Vinculado")
        self.assertEqual(access_payload["apellido"], "User")


class VerificarDniViewTest(APITestCase):
    def setUp(self):
        from clientes.models import Cliente
        self.Cliente = Cliente
        self.url = reverse('verificar-dni')

    def test_verificar_dni_cliente_disponible_retorna_datos_y_email_enmascarado(self):
        self.Cliente.objects.create(
            nombre="Sofía",
            apellido="López",
            email="sofia.lopez@gmail.com",
            tipo_documento="DNI",
            dni_cuit="36123456",
            condicion_iva="CF",
        )
        response = self.client.post(self.url, {"dni_cuit": "36.123.456"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["dni_cuit"], "36123456")
        self.assertEqual(response.data["nombre"], "Sofía")
        self.assertEqual(response.data["apellido"], "López")
        self.assertTrue(response.data["tiene_email_precargado"])
        self.assertEqual(response.data["email_enmascarado"], "so***z@gmail.com")

    def test_verificar_cuit_cliente_disponible_normaliza_formato(self):
        self.Cliente.objects.create(
            nombre="Taller",
            apellido="Norte",
            tipo_documento="CUIT",
            dni_cuit="20-30123456-7",
            condicion_iva="RI",
        )
        response = self.client.post(self.url, {"dni_cuit": "20301234567"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["dni_cuit"], "20-30123456-7")
        self.assertFalse(response.data["tiene_email_precargado"])
        self.assertEqual(response.data["email_enmascarado"], "")

    def test_verificar_dni_inexistente_retorna_404(self):
        response = self.client.post(self.url, {"dni_cuit": "99888777"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data["code"], "client_not_found")

    def test_verificar_dni_ya_registrado_retorna_409(self):
        user = User.objects.create_user(
            email="ya_activo@ejemplo.com",
            nombre="Activo",
            apellido="Cliente",
            password="SecurePassword123!",
        )
        self.Cliente.objects.create(
            usuario=user,
            nombre="Activo",
            apellido="Cliente",
            tipo_documento="DNI",
            dni_cuit="31222333",
            condicion_iva="CF",
        )
        response = self.client.post(self.url, {"dni_cuit": "31222333"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["code"], "already_registered")

    def test_verificar_dni_formato_invalido_retorna_400(self):
        response = self.client.post(self.url, {"dni_cuit": "123"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("dni_cuit", response.data)


class GoogleAuthConfigViewTest(APITestCase):
    def setUp(self):
        self.url = reverse('google-auth-config')

    def test_retorna_client_id_configurado(self):
        with self.settings(GOOGLE_CLIENT_ID="123456-test.apps.googleusercontent.com"):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["client_id"], "123456-test.apps.googleusercontent.com")
        self.assertTrue(response.data["configured"])

    def test_retorna_no_configurado_cuando_vacio(self):
        with self.settings(GOOGLE_CLIENT_ID=""):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["client_id"], "")
        self.assertFalse(response.data["configured"])


class VincularGoogleViewTest(APITestCase):
    def setUp(self):
        self.url = reverse('vincular-google')
        self.user = User.objects.create_user(
            email="usuario_vincular@ejemplo.com",
            nombre="Pedro",
            apellido="Vincular",
            password="PasswordLocalSeguro123!"
        )

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_vincular_google_exitoso(self, mock_verify):
        mock_verify.return_value = {
            "email": "usuario_vincular@ejemplo.com",
            "given_name": "Pedro",
            "family_name": "Vincular",
            "sub": "google_sub_123456"
        }

        data = {
            "email": "usuario_vincular@ejemplo.com",
            "password": "PasswordLocalSeguro123!",
            "id_token": "google_id_token_mock_123"
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertIn("detail", response.data)

        # Verificar persistencia del google_id en base de datos
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_id, "google_sub_123456")

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_vincular_google_password_incorrecta_falla(self, mock_verify):
        data = {
            "email": "usuario_vincular@ejemplo.com",
            "password": "PasswordEquivocado!",
            "id_token": "google_id_token_mock_123"
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_vincular_google_email_token_no_coincide_falla(self, mock_verify):
        mock_verify.return_value = {
            "email": "otro_email_distinto@ejemplo.com",
            "sub": "google_sub_999999"
        }

        data = {
            "email": "usuario_vincular@ejemplo.com",
            "password": "PasswordLocalSeguro123!",
            "id_token": "google_id_token_mock_123"
        }
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("id_token", response.data)


from rest_framework_simplejwt.tokens import RefreshToken

class LogoutViewTest(APITestCase):
    def setUp(self):
        self.url = reverse('logout')
        self.user = User.objects.create_user(
            email="logout_test@ejemplo.com",
            nombre="Logout",
            apellido="Test",
            password="testpassword123"
        )
        self.refresh = RefreshToken.for_user(self.user)

    def test_logout_exitoso_invalida_refresh_token(self):
        refresh_str = str(self.refresh)
        response = self.client.post(self.url, {"refresh": refresh_str})
        self.assertEqual(response.status_code, status.HTTP_205_RESET_CONTENT)

        # Intentar refrescar el token debe retornar HTTP 401 Unauthorized o 400 Bad Request
        refresh_url = reverse('token-refresh')
        refresh_response = self.client.post(refresh_url, {"refresh": refresh_str})
        self.assertIn(refresh_response.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_400_BAD_REQUEST])

    def test_refresh_con_token_blacklisteado_falla(self):
        # Primero blacklistear el token
        refresh_str = str(self.refresh)
        self.client.post(self.url, {"refresh": refresh_str})

        # Segundo intento de refresco debe dar HTTP 401 o 400
        refresh_url = reverse('token-refresh')
        response = self.client.post(refresh_url, {"refresh": refresh_str})
        self.assertIn(response.status_code, [status.HTTP_401_UNAUTHORIZED, status.HTTP_400_BAD_REQUEST])

    def test_logout_con_token_invalido_responde_205(self):
        # Un refresh token inválido o expirado debe responder igualmente con HTTP 205
        response = self.client.post(self.url, {"refresh": "invalid_refresh_token_123"})
        self.assertEqual(response.status_code, status.HTTP_205_RESET_CONTENT)

    def test_logout_con_bearer_token_expirado_responde_205(self):
        # Enviar una cabecera Authorization con token expirado/inválido no debe bloquear el logout con 401
        self.client.credentials(HTTP_AUTHORIZATION='Bearer token_invalido_o_expirado_xyz')
        response = self.client.post(self.url, {"refresh": str(self.refresh)})
        self.assertEqual(response.status_code, status.HTTP_205_RESET_CONTENT)


from core.permissions import EsAdministrador, EsTecnico, EsCliente

class PermisosRolTest(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_user(
            email="admin_perm@ejemplo.com",
            nombre="Admin",
            apellido="Perm",
            password="password123",
            rol="admin"
        )
        self.tecnico_user = User.objects.create_user(
            email="tecnico_perm@ejemplo.com",
            nombre="Tecnico",
            apellido="Perm",
            password="password123",
            rol="tecnico"
        )
        self.cliente_user = User.objects.create_user(
            email="cliente_perm@ejemplo.com",
            nombre="Cliente",
            apellido="Perm",
            password="password123",
            rol="cliente"
        )
        self.otro_cliente_user = User.objects.create_user(
            email="otro_cliente_perm@ejemplo.com",
            nombre="Otro",
            apellido="Cliente",
            password="password123",
            rol="cliente"
        )

    def test_permiso_administrador_permite_solo_admin(self):
        permission = EsAdministrador()
        
        # Request con usuario admin
        request = type("MockRequest", (object,), {"user": self.admin_user})()
        self.assertTrue(permission.has_permission(request, None))

        # Request con usuario tecnico
        request = type("MockRequest", (object,), {"user": self.tecnico_user})()
        self.assertFalse(permission.has_permission(request, None))

        # Request con usuario cliente
        request = type("MockRequest", (object,), {"user": self.cliente_user})()
        self.assertFalse(permission.has_permission(request, None))

    def test_permiso_tecnico_permite_solo_tecnico(self):
        permission = EsTecnico()
        
        request = type("MockRequest", (object,), {"user": self.tecnico_user})()
        self.assertTrue(permission.has_permission(request, None))

        request = type("MockRequest", (object,), {"user": self.admin_user})()
        self.assertFalse(permission.has_permission(request, None))

        request = type("MockRequest", (object,), {"user": self.cliente_user})()
        self.assertFalse(permission.has_permission(request, None))

    def test_permiso_cliente_permite_solo_cliente(self):
        permission = EsCliente()
        
        request = type("MockRequest", (object,), {"user": self.cliente_user})()
        self.assertTrue(permission.has_permission(request, None))

        request = type("MockRequest", (object,), {"user": self.admin_user})()
        self.assertFalse(permission.has_permission(request, None))

        request = type("MockRequest", (object,), {"user": self.tecnico_user})()
        self.assertFalse(permission.has_permission(request, None))

    def test_permiso_cliente_propietario_objeto(self):
        permission = EsCliente()
        
        # Verificar has_object_permission donde el objeto es el usuario mismo
        request = type("MockRequest", (object,), {"user": self.cliente_user})()
        self.assertTrue(permission.has_object_permission(request, None, self.cliente_user))
        self.assertFalse(permission.has_object_permission(request, None, self.otro_cliente_user))

        # Verificar has_object_permission donde el objeto tiene un atributo 'cliente'
        mock_obj = type("MockObject", (object,), {"cliente": self.cliente_user})()
        self.assertTrue(permission.has_object_permission(request, None, mock_obj))

        mock_obj_otro = type("MockObject", (object,), {"cliente": self.otro_cliente_user})()
        self.assertFalse(permission.has_object_permission(request, None, mock_obj_otro))


class DevLoginViewTest(APITestCase):
    def setUp(self):
        self.url = reverse('dev-login')

    def test_dev_login_admin_exitoso(self):
        response = self.client.post(self.url, {"rol": "admin"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

        user = User.objects.get(email="dev_admin@fcc-taller.com")
        self.assertEqual(user.rol, "admin")

    def test_dev_login_rol_invalido(self):
        response = self.client.post(self.url, {"rol": "superhero"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Rol inválido", response.data["error"])


class EmailBienvenidaTest(TestCase):
    def setUp(self):
        from django.core import mail
        mail.outbox = []

    def test_enviar_email_bienvenida_background_directo(self):
        from django.core import mail
        from usuarios.signals import enviar_email_bienvenida_background

        # Ejecutar función síncronamente para validar armado y renderizado del email
        enviar_email_bienvenida_background(
            email="nuevo_cliente@taller.com",
            nombre="Lucas",
            apellido="Gómez",
            rol="cliente"
        )

        emails = [e for e in mail.outbox if e.to == ["nuevo_cliente@taller.com"]]
        self.assertTrue(len(emails) >= 1)
        email_enviado = emails[-1]
        self.assertIn("¡Bienvenido a FCC App", email_enviado.subject)
        self.assertIn("Lucas Gómez", email_enviado.subject)
        self.assertEqual(email_enviado.to, ["nuevo_cliente@taller.com"])
        self.assertIn("Lucas Gómez", email_enviado.body)
        self.assertIn("Cliente", email_enviado.body)
        
        # Verificar alternative HTML
        self.assertEqual(len(email_enviado.alternatives), 1)
        html_content, mimetype = email_enviado.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn("¡Hola Lucas Gómez!", html_content)
        self.assertIn("nuevo_cliente@taller.com", html_content)


    def test_email_bienvenida_sin_email_no_genera_error_ni_envio(self):
        from django.core import mail
        from usuarios.signals import enviar_email_bienvenida_background
        
        mail.outbox = []
        enviar_email_bienvenida_background(email="", nombre="Sin", apellido="Email")
        self.assertEqual(len(mail.outbox), 0)


class PasswordResetRequestViewTest(APITestCase):
    def setUp(self):
        self.url = reverse("password-reset-request")
        self.user = User.objects.create_user(
            email="recuperar@ejemplo.com",
            nombre="Carlos",
            apellido="Prueba",
            password="old_password_123"
        )
        from django.core import mail
        mail.outbox = []

    def test_solicitud_reset_usuario_existente_crea_token_y_envia_email(self):
        from django.core import mail
        from usuarios.models import PasswordResetToken

        mail.outbox.clear()
        response = self.client.post(self.url, {"email": "recuperar@ejemplo.com"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("detail", response.data)

        # Verificar que el token se haya creado en BD con expiración aproximada a 1 hora
        token_obj = PasswordResetToken.objects.filter(usuario=self.user).first()
        self.assertIsNotNone(token_obj)
        self.assertTrue(token_obj.is_valid())
        self.assertFalse(token_obj.usado)

    def test_solicitud_reset_usuario_inexistente_retorna_200_seguro(self):
        from usuarios.models import PasswordResetToken

        response = self.client.post(self.url, {"email": "noexiste@ejemplo.com"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # No se crea token
        self.assertFalse(PasswordResetToken.objects.filter(usuario__email="noexiste@ejemplo.com").exists())

    def test_solicitud_reset_email_invalido_retorna_400(self):
        response = self.client.post(self.url, {"email": "formato-invalido"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)


class PasswordResetConfirmViewTest(APITestCase):
    def setUp(self):
        self.url = reverse("password-reset-confirm")
        self.user = User.objects.create_user(
            email="confirmar_reset@ejemplo.com",
            nombre="Mariana",
            apellido="López",
            password="old_secure_password_123"
        )

    def test_confirmar_reset_exitoso_cambia_password_e_invalida_token(self):
        from usuarios.models import PasswordResetToken

        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)
        
        response = self.client.post(self.url, {
            "token": token_obj.token,
            "password": "NewPassword2026!",
            "password_confirm": "NewPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("detail", response.data)

        # Verificar que el usuario pueda autenticar con la nueva clave
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewPassword2026!"))

        # TK051: Verificar que el token quedó marcado como consumido (invalidado)
        token_obj.refresh_from_db()
        self.assertTrue(token_obj.usado)
        self.assertFalse(token_obj.is_valid())

    def test_reutilizar_token_consumido_retorna_400_anti_replay(self):
        from usuarios.models import PasswordResetToken

        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)
        token_obj.consumir()  # Ya fue consumido

        response = self.client.post(self.url, {
            "token": token_obj.token,
            "password": "AnotherPassword2026!",
            "password_confirm": "AnotherPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_token_expirado_retorna_400(self):
        from datetime import timedelta
        from django.utils import timezone
        from usuarios.models import PasswordResetToken

        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)
        # Forzar expiración en el pasado
        token_obj.expira_en = timezone.now() - timedelta(minutes=5)
        token_obj.save()

        response = self.client.post(self.url, {
            "token": token_obj.token,
            "password": "ExpiredPassword2026!",
            "password_confirm": "ExpiredPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_token_inexistente_retorna_400(self):
        response = self.client.post(self.url, {
            "token": "token-falso-inexistente-123",
            "password": "NewPassword2026!",
            "password_confirm": "NewPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_confirmar_reset_con_uid_y_new_password_exitoso(self):
        from usuarios.models import PasswordResetToken

        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)

        response = self.client.post(self.url, {
            "uid": str(self.user.id),
            "token": token_obj.token,
            "new_password": "AngularPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("detail", response.data)

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("AngularPassword2026!"))

        token_obj.refresh_from_db()
        self.assertTrue(token_obj.usado)

    def test_confirmar_reset_con_uid_invalido_retorna_400(self):
        from usuarios.models import PasswordResetToken

        otro_usuario = User.objects.create_user(
            email="otro@ejemplo.com",
            nombre="Otro",
            apellido="Usuario",
            password="password_123"
        )
        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)

        response = self.client.post(self.url, {
            "uid": str(otro_usuario.id),
            "token": token_obj.token,
            "password": "NewPassword2026!",
            "password_confirm": "NewPassword2026!"
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("error", response.data)

    def test_passwords_no_coinciden_retorna_400(self):
        from usuarios.models import PasswordResetToken
        token_obj = PasswordResetToken.generar_token(self.user, duracion_horas=1)

        response = self.client.post(self.url, {
            "token": token_obj.token,
            "password": "PasswordUno123!",
            "password_confirm": "PasswordDos123!"
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_confirm", response.data)


class AuthTradicionalTest(APITestCase):
    def setUp(self):
        self.login_url = reverse("login")
        self.registro_url = reverse("registro")
        self.reset_url = reverse("password-reset")
        self.confirm_url = reverse("password-reset-confirm")

        self.user_password = "securePassword123!"
        self.user = User.objects.create_user(
            email="test_auth@ejemplo.com",
            nombre="Juan",
            apellido="Pérez",
            password=self.user_password,
            rol="cliente"
        )

    def test_login_exitoso(self):
        response = self.client.post(
            self.login_url,
            {"email": "test_auth@ejemplo.com", "password": self.user_password}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)
        self.assertEqual(response.data["rol"], "cliente")
        self.assertEqual(response.data["email"], "test_auth@ejemplo.com")

    def test_login_fallido_credenciales_invalidas(self):
        response = self.client.post(
            self.login_url,
            {"email": "test_auth@ejemplo.com", "password": "wrongpassword"}
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_registro_exitoso(self):
        from clientes.models import Cliente

        cliente = Cliente.objects.create(
            nombre="Esteban",
            apellido="Quito",
            tipo_documento="DNI",
            dni_cuit="32444555",
            condicion_iva="CF",
        )
        data = {
            "dni_cuit": "32444555",
            "email": "nuevo_usuario@ejemplo.com",
            "nombre": "Esteban",
            "apellido": "Quito",
            "password": "anotherSecurePass123!"
        }
        response = self.client.post(self.registro_url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("detail", response.data)
        self.assertEqual(response.data["usuario"]["email"], "nuevo_usuario@ejemplo.com")
        self.assertEqual(response.data["usuario"]["rol"], "cliente")

        # Verificar existencia en BD y vinculación con cliente precargado
        user = User.objects.get(email="nuevo_usuario@ejemplo.com")
        cliente.refresh_from_db()
        self.assertEqual(cliente.usuario, user)
        self.assertEqual(cliente.email, "nuevo_usuario@ejemplo.com")

    def test_registro_email_duplicado_falla(self):
        from clientes.models import Cliente

        Cliente.objects.create(
            nombre="Juanito",
            apellido="Pérez",
            tipo_documento="DNI",
            dni_cuit="32999888",
            condicion_iva="CF",
        )
        data = {
            "dni_cuit": "32999888",
            "email": "test_auth@ejemplo.com", # Ya existe
            "nombre": "Juanito",
            "apellido": "Pérez",
            "password": "somePassword123!"
        }
        response = self.client.post(self.registro_url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_registro_sin_cliente_precargado_falla(self):
        data = {
            "dni_cuit": "40111222",
            "email": "no_precargado@ejemplo.com",
            "nombre": "Desconocido",
            "apellido": "Total",
            "password": "somePassword123!"
        }
        response = self.client.post(self.registro_url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("dni_cuit", response.data)
        self.assertFalse(User.objects.filter(email="no_precargado@ejemplo.com").exists())

    def test_registro_email_no_coincide_con_precargado_falla(self):
        from clientes.models import Cliente

        Cliente.objects.create(
            nombre="Clara",
            apellido="Mendez",
            email="clara.taller@ejemplo.com",
            tipo_documento="DNI",
            dni_cuit="35777888",
            condicion_iva="CF",
        )
        data = {
            "dni_cuit": "35777888",
            "email": "clara.distinto@ejemplo.com",
            "password": "somePassword123!"
        }
        response = self.client.post(self.registro_url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)


class PerfilUsuarioAPITest(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            email="admin_perfil@taller.com",
            nombre="Laura",
            apellido="Zárate",
            password="AdminPass123!",
            rol="admin"
        )
        self.cliente_user = User.objects.create_user(
            email="cliente_perfil@taller.com",
            nombre="Carlos",
            apellido="Cliente",
            password="ClientePass123!",
            rol="cliente"
        )
        self.perfil_url = reverse("perfil-usuario")

    def test_obtener_perfil_admin_exitoso(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.perfil_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "admin_perfil@taller.com")
        self.assertEqual(response.data["nombre"], "Laura")
        self.assertEqual(response.data["apellido"], "Zárate")
        self.assertEqual(response.data["rol"], "admin")

    def test_obtener_perfil_cliente_exitoso(self):
        self.client.force_authenticate(user=self.cliente_user)
        response = self.client.get(self.perfil_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], "cliente_perfil@taller.com")
        self.assertEqual(response.data["rol"], "cliente")

    def test_actualizar_perfil_nombre_apellido_exitoso(self):
        self.client.force_authenticate(user=self.admin)
        data = {
            "nombre": "Laura María",
            "apellido": "Zárate Pérez"
        }
        response = self.client.patch(self.perfil_url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["nombre"], "Laura María")
        self.assertEqual(response.data["apellido"], "Zárate Pérez")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.nombre, "Laura María")

    def test_actualizar_perfil_password_requiere_actual(self):
        self.client.force_authenticate(user=self.admin)
        data = {
            "nueva_password": "NewAdminPass456!"
        }
        response = self.client.patch(self.perfil_url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_actual", response.data)

    def test_actualizar_perfil_password_actual_incorrecta(self):
        self.client.force_authenticate(user=self.admin)
        data = {
            "password_actual": "WrongPass123!",
            "nueva_password": "NewAdminPass456!"
        }
        response = self.client.patch(self.perfil_url, data)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_actual", response.data)

    def test_actualizar_perfil_password_exitoso(self):
        self.client.force_authenticate(user=self.admin)
        data = {
            "password_actual": "AdminPass123!",
            "nueva_password": "NewAdminPass456!"
        }
        response = self.client.patch(self.perfil_url, data)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("NewAdminPass456!"))


class ListaUsuariosAdminAPITest(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(
            email="admin_list@test.com",
            password="AdminPass123!",
            rol="admin",
            nombre="Admin",
            apellido="Principal"
        )
        self.tecnico = User.objects.create_user(
            email="tecnico_list@test.com",
            password="TecnicoPass123!",
            rol="tecnico",
            nombre="Mecánico",
            apellido="Taller"
        )
        self.cliente = User.objects.create_user(
            email="cliente_list@test.com",
            password="ClientePass123!",
            rol="cliente",
            nombre="Cliente",
            apellido="Frecuente"
        )
        self.url = reverse("admin-usuarios-lista")

    def test_admin_puede_listar_usuarios_y_metricas(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("metricas", response.data)
        self.assertIn("usuarios", response.data)
        self.assertEqual(response.data["metricas"]["total_usuarios"], 3)
        self.assertEqual(response.data["metricas"]["administradores_count"], 1)
        self.assertEqual(response.data["metricas"]["tecnicos_count"], 1)
        self.assertEqual(response.data["metricas"]["clientes_count"], 1)
        self.assertEqual(len(response.data["usuarios"]), 3)

    def test_no_admin_prohibido_acceder_a_lista_usuarios(self):
        self.client.force_authenticate(user=self.tecnico)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

class SeguridadTecnicoRBACTestCase(APITestCase):
    """
    TK108: Pruebas unitarias de seguridad RBAC para el rol Técnico.
    Valida el bloqueo de facturación, mutación de clientes, vehículos y turnos (HTTP 403 Forbidden)
    y el acceso de solo lectura para consultas operativas (HTTP 200 OK).
    """
    def setUp(self):
        self.tecnico = User.objects.create_user(
            email="tecnico_rbac@taller.com",
            nombre="Técnico",
            apellido="Seguridad",
            password="TecnicoPassword123!",
            rol="tecnico"
        )
        self.admin = User.objects.create_user(
            email="admin_rbac@taller.com",
            nombre="Admin",
            apellido="Seguridad",
            password="AdminPassword123!",
            rol="admin"
        )
        self.client.force_authenticate(user=self.tecnico)

    def test_tecnico_puede_listar_clientes_vehiculos_turnos(self):
        # GET Clientes
        res_clientes = self.client.get(reverse('crear-cliente'))
        self.assertEqual(res_clientes.status_code, status.HTTP_200_OK)

        # GET Vehículos
        res_vehiculos = self.client.get(reverse('crear-vehiculo'))
        self.assertEqual(res_vehiculos.status_code, status.HTTP_200_OK)

        # GET Turnos
        res_turnos = self.client.get(reverse('turno-list'))
        self.assertEqual(res_turnos.status_code, status.HTTP_200_OK)

    def test_tecnico_bloqueado_en_creacion_modificacion_clientes(self):
        data = {
            "nombre": "Cliente",
            "apellido": "Bloqueado",
            "tipo_documento": "DNI",
            "dni_cuit": "33444555",
            "condicion_iva": "CF"
        }
        res_post = self.client.post(reverse('crear-cliente'), data)
        self.assertEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)

    def test_tecnico_bloqueado_en_creacion_modificacion_vehiculos(self):
        data = {
            "patente": "AB123CD",
            "marca": "Toyota",
            "modelo": "Corolla",
            "anio": 2022
        }
        res_post = self.client.post(reverse('crear-vehiculo'), data)
        self.assertEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)

    def test_tecnico_habilitado_creacion_bloqueado_modificacion_turnos(self):
        data = {
            "fecha_hora": "2026-10-01T10:00:00Z",
            "motivo": "Revisión técnica"
        }
        res_post = self.client.post(reverse('turno-list'), data)
        self.assertNotEqual(res_post.status_code, status.HTTP_403_FORBIDDEN)

        res_put = self.client.put(reverse('turno-detail', kwargs={'pk': 1}), data)
        self.assertEqual(res_put.status_code, status.HTTP_403_FORBIDDEN)

    def test_tecnico_bloqueado_en_modulo_facturacion(self):
        res_emitir = self.client.post(reverse('factura-emitir'), {})
        self.assertEqual(res_emitir.status_code, status.HTTP_403_FORBIDDEN)

        res_resumen = self.client.get(reverse('factura-list'))
        self.assertEqual(res_resumen.status_code, status.HTTP_403_FORBIDDEN)

class PoliticasSimpleJWTTest(TestCase):
    def test_politicas_duracion_y_rotacion_tokens(self):
        simple_jwt = getattr(settings, "SIMPLE_JWT", {})
        self.assertEqual(simple_jwt.get("ACCESS_TOKEN_LIFETIME"), timedelta(minutes=30))
        self.assertEqual(simple_jwt.get("REFRESH_TOKEN_LIFETIME"), timedelta(days=1))
        self.assertTrue(simple_jwt.get("ROTATE_REFRESH_TOKENS"))
        self.assertTrue(simple_jwt.get("BLACKLIST_AFTER_ROTATION"))


class LoginCustomErrorMessagesTest(APITestCase):
    def setUp(self):
        self.url = reverse('login')
        self.user = User.objects.create_user(
            email="test_login@ejemplo.com",
            nombre="Juan",
            apellido="Pérez",
            password="Password123*",
        )

    def test_login_credenciales_invalidas_retorna_mensaje_en_espanol(self):
        data = {
            "email": "test_login@ejemplo.com",
            "password": "PasswordIncorrecto"
        }
        res = self.client.post(self.url, data)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("detail", res.data)
        self.assertEqual(res.data["detail"], "Correo electrónico o contraseña incorrectos.")

    def test_login_usuario_inexistente_retorna_mensaje_en_espanol(self):
        data = {
            "email": "noexiste@ejemplo.com",
            "password": "Password123*"
        }
        res = self.client.post(self.url, data)
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("detail", res.data)
        self.assertEqual(res.data["detail"], "Correo electrónico o contraseña incorrectos.")


class GoogleConfiguracionDinamicaTest(TestCase):
    def test_google_client_id_configurado_como_string_sin_hardcode(self):
        client_id = getattr(settings, "GOOGLE_CLIENT_ID", "")
        self.assertIsInstance(client_id, str)
        self.assertNotEqual(client_id, "default-google-client-id-change-me")


class CustomTokenObtainPairSerializerTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="testclaims@ejemplo.com",
            nombre="Carlos",
            apellido="Gómez",
            password="password123",
            rol="cliente"
        )

    def test_claims_jwt_incluyen_nombre_y_apellido(self):
        from usuarios.serializers import CustomTokenObtainPairSerializer
        token = CustomTokenObtainPairSerializer.get_token(self.user)
        self.assertEqual(token["nombre"], "Carlos")
        self.assertEqual(token["apellido"], "Gómez")
        self.assertEqual(token["email"], "testclaims@ejemplo.com")
        self.assertEqual(token["rol"], "cliente")

    def test_validate_devuelve_nombre_y_apellido(self):
        from usuarios.serializers import CustomTokenObtainPairSerializer
        serializer = CustomTokenObtainPairSerializer(data={
            "email": "testclaims@ejemplo.com",
            "password": "password123"
        })
        self.assertTrue(serializer.is_valid())
        data = serializer.validated_data
        self.assertEqual(data["nombre"], "Carlos")
        self.assertEqual(data["apellido"], "Gómez")
        self.assertEqual(data["email"], "testclaims@ejemplo.com")
        self.assertEqual(data["rol"], "cliente")


class VinculacionAutomaticaUsuarioClienteTest(APITestCase):
    """
    TK149: Pruebas de vinculación automática entre Usuario y Cliente
    en flujos de registro local y Google OAuth.
    """
    def setUp(self):
        from clientes.models import Cliente
        self.Cliente = Cliente
        self.registro_url = reverse("registro")
        self.google_url = reverse("google-auth")

    def test_registro_usuario_vincula_cliente_huerfano_por_email(self):
        # 1. Cliente preexistente creado en mostrador sin usuario asociado
        cliente_preexistente = self.Cliente.objects.create(
            nombre="Carlos",
            apellido="Gómez",
            email="carlos.gomez@ejemplo.com",
            tipo_documento="DNI",
            dni_cuit="35123456",
            condicion_iva="CF",
            telefono="1122334455"
        )
        self.assertIsNone(cliente_preexistente.usuario)

        # 2. El cliente se registra por la web con su DNI y el mismo email
        payload = {
            "dni_cuit": "35123456",
            "email": "carlos.gomez@ejemplo.com",
            "nombre": "Carlos",
            "apellido": "Gómez",
            "password": "MiPasswordSeguro123*"
        }
        res = self.client.post(self.registro_url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 3. Validar que la ficha preexistente quedó vinculada al nuevo usuario
        cliente_preexistente.refresh_from_db()
        self.assertIsNotNone(cliente_preexistente.usuario)
        self.assertEqual(cliente_preexistente.usuario.email, "carlos.gomez@ejemplo.com")
        self.assertEqual(cliente_preexistente.dni_cuit, "35123456")

    @patch("google.oauth2.id_token.verify_oauth2_token")
    def test_google_oauth_vincula_cliente_huerfano_por_email(self, mock_verify):
        # 1. Cliente preexistente cargado en taller físico
        cliente_preexistente = self.Cliente.objects.create(
            nombre="Lucía",
            apellido="Martínez",
            email="lucia.martinez@gmail.com",
            tipo_documento="DNI",
            dni_cuit="38999888",
            condicion_iva="CF"
        )
        self.assertIsNone(cliente_preexistente.usuario)

        # 2. Ingreso por Google OAuth por primera vez
        mock_verify.return_value = {
            "email": "lucia.martinez@gmail.com",
            "given_name": "Lucía",
            "family_name": "Martínez",
            "sub": "google-sub-id-lucia-123"
        }
        res = self.client.post(self.google_url, {"id_token": "valid-token-lucia"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        # 3. Validar vinculación automática
        cliente_preexistente.refresh_from_db()
        self.assertIsNotNone(cliente_preexistente.usuario)
        self.assertEqual(cliente_preexistente.usuario.email, "lucia.martinez@gmail.com")
        self.assertEqual(cliente_preexistente.usuario.google_id, "google-sub-id-lucia-123")

    def test_registro_rechaza_usuario_sin_ficha_cliente_precargada(self):
        # TK254: Registro de un usuario sin ficha previa cargada por el administrador debe rechazarse
        payload = {
            "dni_cuit": "41999888",
            "email": "usuario.nuevo@ejemplo.com",
            "nombre": "Mariana",
            "apellido": "Ríos",
            "password": "PasswordNuevo123*"
        }
        res = self.client.post(self.registro_url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("dni_cuit", res.data)
        self.assertFalse(User.objects.filter(email="usuario.nuevo@ejemplo.com").exists())
        self.assertFalse(self.Cliente.objects.filter(dni_cuit="41999888").exists())

    def test_registro_no_sobreescribe_cliente_ya_vinculado_a_otro_usuario(self):
        # 1. Usuario original ya vinculado a su cliente
        user_original = User.objects.create_user(
            email="original@ejemplo.com",
            nombre="Original",
            apellido="Titular",
            rol="cliente",
            password="passOriginal123*"
        )
        cliente_original = self.Cliente.objects.create(
            usuario=user_original,
            nombre="Original",
            apellido="Titular",
            email="original@ejemplo.com",
            tipo_documento="DNI",
            dni_cuit="28444555"
        )

        # 2. Registrar usuario secundario
        user_segundo = User.objects.create_user(
            email="segundo@ejemplo.com",
            nombre="Segundo",
            apellido="Usuario",
            rol="cliente",
            password="passSegundo123*"
        )

        # 3. Intentar forzar vinculación
        from usuarios.signals import vincular_o_crear_cliente_usuario
        vincular_o_crear_cliente_usuario(user_segundo, crear_si_no_existe=True)

        cliente_original.refresh_from_db()
        # Verificar que el cliente original jamás cambió de usuario
        self.assertEqual(cliente_original.usuario, user_original)
        self.assertNotEqual(cliente_original.usuario, user_segundo)


class AutenticacionPermisosAPITests(APITestCase):
    """
    AUT-BE-03: Pruebas de autenticación y permisos por rol.
    Trazabilidad: HU-02 / HU-05 ↔ TEST-G-002, TEST-G-004, TEST-L-004.
    """

    def setUp(self):
        # Arrange
        self.admin = User.objects.create_user(
            email="admin_aut_be_03@test.com",
            nombre="Admin",
            apellido="Seguridad",
            rol="admin",
            password="adminpassword123"
        )
        self.tecnico = User.objects.create_user(
            email="tecnico_aut_be_03@test.com",
            nombre="Tecnico",
            apellido="Seguridad",
            rol="tecnico",
            password="tecnicopassword123"
        )
        self.cliente = User.objects.create_user(
            email="cliente_aut_be_03@test.com",
            nombre="Cliente",
            apellido="Seguridad",
            rol="cliente",
            password="clientepassword123"
        )

    def test_peticion_anonima_perfil_rechazada_con_401(self):
        """AUT-BE-03 / HU-02: Endpoint de perfil rechaza peticiones no autenticadas con 401."""
        # Arrange
        url = reverse("perfil-usuario")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_peticion_anonima_lista_admin_rechazada_con_401(self):
        """AUT-BE-03 / HU-02: Endpoint administrativo de usuarios rechaza petición anónima con 401."""
        # Arrange
        url = reverse("admin-usuarios-lista")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_peticion_anonima_clientes_rechazada_con_401(self):
        """AUT-BE-03 / HU-02: Endpoint de clientes rechaza petición anónima con 401."""
        # Arrange
        url = reverse("crear-cliente")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_peticion_anonima_facturacion_rechazada_con_401(self):
        """AUT-BE-03 / HU-02: Endpoint de facturación rechaza petición anónima con 401."""
        # Arrange
        url = reverse("factura-list")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_peticion_anonima_turnos_rechazada_con_401(self):
        """AUT-BE-03 / HU-02: Endpoint de turnos rechaza petición anónima con 401."""
        # Arrange
        url = reverse("turno-list")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_rol_cliente_rechazado_en_facturacion_con_403(self):
        """AUT-BE-03 / HU-05: Rol cliente no tiene autorización para listar facturas fiscales (403 Forbidden)."""
        # Arrange
        self.client.force_authenticate(user=self.cliente)
        url = reverse("factura-list")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rol_cliente_rechazado_en_emision_factura_con_403(self):
        """AUT-BE-03 / HU-05: Rol cliente no puede emitir comprobantes fiscales en ARCA (403 Forbidden)."""
        # Arrange
        self.client.force_authenticate(user=self.cliente)
        url = reverse("factura-emitir")

        # Act
        response = self.client.post(url, {}, format="json")

        # Assert
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rol_tecnico_rechazado_en_emision_factura_con_403(self):
        """AUT-BE-03 / HU-05: Rol técnico no tiene permiso de emisor fiscal (exclusivo admin) (403 Forbidden)."""
        # Arrange
        self.client.force_authenticate(user=self.tecnico)
        url = reverse("factura-emitir")

        # Act
        response = self.client.post(url, {}, format="json")

        # Assert
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rol_cliente_rechazado_en_lista_admin_usuarios_con_403(self):
        """AUT-BE-03 / HU-05: Rol cliente no puede consultar la lista administrativa de usuarios (403 Forbidden)."""
        # Arrange
        self.client.force_authenticate(user=self.cliente)
        url = reverse("admin-usuarios-lista")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rol_admin_autorizado_accede_correctamente_con_200(self):
        """AUT-BE-03 / HU-05: Rol admin autenticado accede exitosamente a endpoints restringidos (200 OK)."""
        # Arrange
        self.client.force_authenticate(user=self.admin)
        url = reverse("admin-usuarios-lista")

        # Act
        response = self.client.get(url)

        # Assert
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data), 1)









