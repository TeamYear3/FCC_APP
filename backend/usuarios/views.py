from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from core.permissions import EsAdministrador
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import get_user_model
from rest_framework_simplejwt.exceptions import TokenError
from django.conf import settings
from django.template.loader import render_to_string
import threading
import logging
from core.utils.email_service import send_email_service
from .models import PasswordResetToken
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.db import transaction
from rest_framework_simplejwt.views import TokenObtainPairView
from .serializers import (
    GoogleAuthSerializer,
    LogoutSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    CustomTokenObtainPairSerializer,
    RegistroUsuarioSerializer,
    VerificarDniSerializer,
    enmascarar_email,
    PasswordResetSerializer,
    PerfilUsuarioSerializer,
    ActualizarPerfilSerializer,
    VincularGoogleSerializer,
)

logger = logging.getLogger(__name__)
Usuario = get_user_model()



def enviar_email_recuperacion_background(email, nombre, enlace_reset):
    """
    Función utilitaria en segundo plano para enviar el email con el enlace
    de restablecimiento de contraseña de 1 hora de duración.
    """
    try:
        subject = "Recuperación de Contraseña - FCC App"
        message = (
            f"Hola {nombre},\n\n"
            f"Hemos recibido una solicitud para restablecer tu contraseña en FCC App.\n"
            f"Para crear una nueva clave, ingresa al siguiente enlace (válido por 1 hora):\n"
            f"{enlace_reset}\n\n"
            f"Si no solicitaste este cambio, puedes ignorar este mensaje de forma segura.\n\n"
            f"Atentamente,\n"
            f"El equipo de FCC App"
        )
        context = {
            "nombre_usuario": nombre,
            "enlace_reset": enlace_reset,
        }
        try:
            html_message = render_to_string("usuarios/email_recuperacion.html", context)
        except Exception:
            html_message = (
                f"<html><body style='font-family: sans-serif; background: #0B0B0B; color: #FFF; padding: 20px;'>"
                f"<div style='max-width: 600px; margin: auto; background: #1E1E1E; padding: 30px; border-radius: 12px; border-left: 4px solid #FFCC00;'>"
                f"<h1 style='color: #FFCC00;'>Recuperación de Contraseña</h1>"
                f"<p>Hola <strong>{nombre}</strong>,</p>"
                f"<p>Ingresa al siguiente enlace para restablecer tu contraseña (expira en 1 hora):</p>"
                f"<p><a href='{enlace_reset}' style='background: #FFCC00; color: #0B0B0B; padding: 10px 20px; border-radius: 20px; text-decoration: none; font-weight: bold;'>Restablecer Contraseña</a></p>"
                f"</div></body></html>"
            )

        send_email_service(
            subject=subject,
            message=message,
            recipient_list=[email],
            html_message=html_message
        )
    except Exception as e:
        logger.error(f"Error al enviar correo de recuperación para {email}: {str(e)}", exc_info=True)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = PasswordResetRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"].strip().lower()
        user = Usuario.objects.filter(email__iexact=email).first()

        if user:
            token_obj = PasswordResetToken.generar_token(user, duracion_horas=1)
            portal_base_url = getattr(settings, "CLIENT_PORTAL_URL", "https://fccapp.com").rstrip("/")
            enlace_reset = f"{portal_base_url}/autenticacion?action=reset&uid={user.id}&token={token_obj.token}"
            nombre_usuario = f"{user.nombre} {user.apellido}".strip() or user.email

            threading.Thread(
                target=enviar_email_recuperacion_background,
                args=(user.email, nombre_usuario, enlace_reset),
                daemon=True
            ).start()

        # Respuesta genérica para mitigar User Enumeration Attacks
        return Response(
            {"detail": "Si el correo está registrado en la plataforma, recibirás las instrucciones para restablecer tu contraseña."},
            status=status.HTTP_200_OK
        )


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        token_str = serializer.validated_data["token"].strip()
        uid_str = serializer.validated_data.get("uid")
        nueva_password = serializer.validated_data["password"]

        token_obj = PasswordResetToken.objects.filter(token=token_str).first()
        if not token_obj or not token_obj.is_valid():
            return Response(
                {"error": "El enlace de recuperación es inválido, ya fue utilizado o ha expirado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Validación de coherencia si se envía uid
        if uid_str:
            uid_str = str(uid_str).strip()
            user_id_str = str(token_obj.usuario.id)
            uid_matches = (uid_str == user_id_str)
            if not uid_matches:
                try:
                    from django.utils.http import urlsafe_base64_decode
                    from django.utils.encoding import force_str
                    decoded_uid = force_str(urlsafe_base64_decode(uid_str))
                    uid_matches = (decoded_uid == user_id_str)
                except Exception:
                    uid_matches = False

            if not uid_matches:
                return Response(
                    {"error": "El identificador de usuario no coincide con el token de recuperación provisto."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        user = token_obj.usuario
        user.set_password(nueva_password)
        user.save()

        # Consumo e invalidación inmediata del token (TK051)
        token_obj.consumir()

        return Response(
            {"detail": "La contraseña ha sido actualizada correctamente. Ya puedes iniciar sesión con tu nueva clave."},
            status=status.HTTP_200_OK
        )


class VerificarDniView(APIView):
    """
    TK254: Verifica si un DNI o CUIT pertenece a un cliente precargado por el Administrador
    que aún no tiene cuenta de usuario activa en el portal.
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = VerificarDniSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        from clientes.models import Cliente

        dni_cuit = serializer.validated_data["dni_cuit"]
        cliente = Cliente.objects.filter(dni_cuit=dni_cuit).first()

        if not cliente:
            return Response(
                {
                    "error": "No encontramos un cliente registrado con ese DNI/CUIT. Para crear tu cuenta, primero debés estar dado de alta en el taller.",
                    "code": "client_not_found",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        if cliente.usuario_id is not None:
            return Response(
                {
                    "error": "Este DNI/CUIT ya posee una cuenta activa. Iniciá sesión o recuperá tu contraseña.",
                    "code": "already_registered",
                },
                status=status.HTTP_409_CONFLICT,
            )

        return Response(
            {
                "dni_cuit": cliente.dni_cuit,
                "tipo_documento": cliente.tipo_documento,
                "nombre": cliente.nombre,
                "apellido": cliente.apellido,
                "tiene_email_precargado": bool(cliente.email),
                "email_enmascarado": enmascarar_email(cliente.email) if cliente.email else "",
            },
            status=status.HTTP_200_OK,
        )


class GoogleAuthConfigView(APIView):
    """
    Expone de forma segura el Google OAuth Client ID (dato público) configurado en el entorno
    para que el frontend no dependa de valores hardcodeados.
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        client_id = (getattr(settings, "GOOGLE_CLIENT_ID", "") or "").strip()
        return Response(
            {
                "client_id": client_id,
                "configured": bool(client_id),
            },
            status=status.HTTP_200_OK,
        )


class GoogleAuthView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = GoogleAuthSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        # Payload validado
        idinfo = serializer.validated_data["id_token"]
        dni_cuit = serializer.validated_data.get("dni_cuit")
        email = (idinfo.get("email") or "").strip().lower()
        if not email:
            return Response(
                {"error": "El token de Google no contiene un correo electrónico válido."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if idinfo.get("email_verified") is False:
            return Response(
                {"error": "La cuenta de Google no tiene un correo electrónico verificado."},
                status=status.HTTP_400_BAD_REQUEST
            )

        google_sub = idinfo.get("sub", "")
        nombre = idinfo.get("given_name", "")
        apellido = idinfo.get("family_name", "")

        try:
            user = Usuario.objects.get(email__iexact=email)

            # 1. Si la cuenta ya tiene este google_id vinculado, permitir acceso directo
            if user.google_id and user.google_id == google_sub:
                pass
            # 2. Si tiene contraseña local y NO tiene google_id vinculado, requerir vinculación
            elif user.has_usable_password() and not user.google_id:
                return Response(
                    {
                        "error": "Esta cuenta de correo ya se encuentra registrada con inicio de sesión local.",
                        "code": "link_required",
                        "email": email
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
            # 3. Si no tenía contraseña local ni google_id, asociar google_id
            elif not user.google_id and google_sub:
                user.google_id = google_sub
                user.save()

        except Usuario.DoesNotExist:
            from clientes.models import Cliente

            if dni_cuit:
                cliente = Cliente.objects.filter(dni_cuit=dni_cuit).first()
                if not cliente:
                    return Response(
                        {
                            "error": "No encontramos un cliente registrado con ese DNI/CUIT en el taller.",
                            "code": "client_not_found",
                        },
                        status=status.HTTP_404_NOT_FOUND,
                    )
                if cliente.usuario_id is not None:
                    return Response(
                        {
                            "error": "Este DNI/CUIT ya posee una cuenta activa. Iniciá sesión con tu cuenta registrada.",
                            "code": "already_registered",
                        },
                        status=status.HTTP_409_CONFLICT,
                    )
                if cliente.email and cliente.email.strip().lower() != email:
                    return Response(
                        {
                            "error": "El correo de Google no coincide con el correo registrado en tu ficha del taller.",
                            "code": "email_mismatch",
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )
            else:
                cliente = Cliente.objects.filter(
                    email__iexact=email,
                    usuario__isnull=True,
                ).first()
                if not cliente:
                    return Response(
                        {
                            "error": "No encontramos una ficha de cliente asociada a este correo. Ingresá tu DNI o CUIT para verificar si estás registrado en el taller.",
                            "code": "dni_verification_required",
                            "email": email,
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )

            with transaction.atomic():
                cliente_locked = Cliente.objects.select_for_update().get(pk=cliente.pk)
                if cliente_locked.usuario_id is not None:
                    return Response(
                        {
                            "error": "Este DNI/CUIT ya posee una cuenta activa.",
                            "code": "already_registered",
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

                user = Usuario.objects.create_user(
                    email=email,
                    nombre=(cliente_locked.nombre or nombre).strip(),
                    apellido=(cliente_locked.apellido or apellido).strip(),
                    password=None,
                    rol="cliente",
                    google_id=google_sub or None,
                )

                campos_actualizados = []
                if cliente_locked.usuario_id != user.id:
                    cliente_locked.usuario = user
                    campos_actualizados.append("usuario")
                if not cliente_locked.email:
                    cliente_locked.email = email
                    campos_actualizados.append("email")
                if campos_actualizados:
                    cliente_locked.save(update_fields=campos_actualizados)

        # Generar JWT locales con claims personalizados para el Frontend
        refresh = RefreshToken.for_user(user)
        refresh["rol"] = user.rol
        refresh["email"] = user.email
        refresh["nombre"] = user.nombre
        refresh["apellido"] = user.apellido

        return Response({
            "access": str(refresh.access_token),
            "refresh": str(refresh)
        }, status=status.HTTP_200_OK)


class VincularGoogleView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = VincularGoogleSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data["user"]
        idinfo = serializer.validated_data["idinfo"]
        google_sub = idinfo.get("sub")

        # Vincular identificador de Google al usuario existente
        user.google_id = google_sub
        user.save()

        refresh = RefreshToken.for_user(user)
        refresh["rol"] = user.rol
        refresh["email"] = user.email
        refresh["nombre"] = user.nombre
        refresh["apellido"] = user.apellido

        return Response({
            "detail": "Cuenta vinculada exitosamente con Google.",
            "access": str(refresh.access_token),
            "refresh": str(refresh)
        }, status=status.HTTP_200_OK)


class LogoutView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = LogoutSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        refresh_token = serializer.validated_data["refresh"]
        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
        except (TokenError, Exception):
            # Responder de forma consistente aunque el token ya esté expirado o sea inválido
            pass

        return Response(
            {"detail": "Sesión cerrada correctamente."},
            status=status.HTTP_205_RESET_CONTENT
        )


class DevLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        rol = request.data.get("rol", "cliente")
        if rol not in ["admin", "tecnico", "cliente"]:
            return Response({"error": "Rol inválido"}, status=status.HTTP_400_BAD_REQUEST)

        email = f"dev_{rol}@fcc-taller.com"
        user, _ = Usuario.objects.get_or_create(
            email=email,
            defaults={
                "nombre": "Usuario",
                "apellido": rol.capitalize(),
                "rol": rol
            }
        )
        if user.rol != rol:
            user.rol = rol
            user.save()

        refresh = RefreshToken.for_user(user)
        refresh["rol"] = user.rol
        refresh["email"] = user.email

        return Response({
            "access": str(refresh.access_token),
            "refresh": str(refresh)
        }, status=status.HTTP_200_OK)


class LoginView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [AllowAny]


class RegistroView(APIView):
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = RegistroUsuarioSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        user = serializer.save()
        return Response(
            {
                "detail": "Usuario registrado exitosamente.",
                "usuario": {
                    "email": user.email,
                    "nombre": user.nombre,
                    "apellido": user.apellido,
                    "rol": user.rol
                }
            },
            status=status.HTTP_201_CREATED
        )


# Alias para compatibilidad
PasswordResetView = PasswordResetRequestView



from django.db.models import Q
from rest_framework.permissions import IsAuthenticated

class BusquedaUniversalView(APIView):
    """
    TK065: Endpoint GET /api/busqueda-universal/?q={query}
    Realiza una búsqueda transversal multi-entidad en tiempo real cruzando Clientes, Vehículos y Órdenes.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        query = request.query_params.get('q', '').strip()
        if not query or len(query) < 2:
            return Response({
                'clientes': [],
                'vehiculos': [],
                'ordenes': []
            }, status=status.HTTP_200_OK)

        from clientes.models import Cliente
        from vehiculos.models import Vehiculo
        from ordenes.models import OrdenTrabajo

        rol_usuario = getattr(request.user, 'rol', 'cliente')
        es_admin = (rol_usuario == 'admin')
        es_tecnico = (rol_usuario == 'tecnico')

        # 1. Búsqueda de Clientes
        clientes_qs = Cliente.objects.filter(
            Q(nombre__icontains=query) |
            Q(apellido__icontains=query) |
            Q(dni_cuit__icontains=query) |
            Q(usuario__email__icontains=query)
        ).distinct()[:5]

        def _url_cliente(c_id):
            if es_admin:
                return f"/admin/clientes/editar/{c_id}"
            elif es_tecnico:
                return "/admin/clientes"
            return "/portal-cliente"

        clientes = [
            {
                'id': str(c.id),
                'titulo': f"{c.nombre} {c.apellido}".strip(),
                'subtitulo': f"{c.tipo_documento}: {c.dni_cuit}",
                'tipo': 'cliente',
                'url': _url_cliente(c.id)
            }
            for c in clientes_qs
        ]

        # 2. Búsqueda de Vehículos
        vehiculos_qs = Vehiculo.objects.filter(
            Q(patente__icontains=query) |
            Q(numero_chasis__icontains=query) |
            Q(marca__icontains=query) |
            Q(modelo__icontains=query)
        ).distinct()[:5]

        def _url_vehiculo(v_id):
            if es_admin or es_tecnico:
                return f"/admin/vehiculos/{v_id}/historial"
            return "/portal-cliente"

        vehiculos = [
            {
                'id': str(v.id),
                'titulo': f"{v.marca} {v.modelo} ({v.patente})",
                'subtitulo': f"Chasis: {v.numero_chasis or 'N/A'}",
                'tipo': 'vehiculo',
                'url': _url_vehiculo(v.id)
            }
            for v in vehiculos_qs
        ]

        # 3. Búsqueda de Órdenes de Trabajo
        ordenes_qs = OrdenTrabajo.objects.filter(
            Q(numero_ot__icontains=query) |
            Q(vehiculo__patente__icontains=query) |
            Q(vehiculo__cliente__nombre__icontains=query) |
            Q(vehiculo__cliente__apellido__icontains=query)
        ).distinct()[:5]

        def _url_orden():
            if es_admin or es_tecnico:
                return "/admin/ordenes"
            return "/portal-cliente"

        ordenes = [
            {
                'id': str(o.id),
                'titulo': f"Orden {o.numero_ot}",
                'subtitulo': f"Estado: {o.get_estado_display()} - Patente: {o.vehiculo.patente if o.vehiculo else 'N/A'}",
                'tipo': 'orden',
                'url': _url_orden()
            }
            for o in ordenes_qs
        ]

        return Response({
            'clientes': clientes,
            'vehiculos': vehiculos,
            'ordenes': ordenes
        }, status=status.HTTP_200_OK)


class PerfilUsuarioView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        serializer = PerfilUsuarioSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, *args, **kwargs):
        serializer = ActualizarPerfilSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        updated_user = serializer.update(request.user, serializer.validated_data)
        res_serializer = PerfilUsuarioSerializer(updated_user)
        return Response(res_serializer.data, status=status.HTTP_200_OK)


class ListaUsuariosAdminView(APIView):
    permission_classes = [IsAuthenticated, EsAdministrador]

    def get(self, request, *args, **kwargs):
        usuarios_qs = Usuario.objects.all().order_by('-creado_en')

        total_usuarios = usuarios_qs.count()
        admins_count = usuarios_qs.filter(rol='admin').count()
        tecnicos_count = usuarios_qs.filter(rol='tecnico').count()
        clientes_count = usuarios_qs.filter(rol='cliente').count()
        activos_count = usuarios_qs.filter(active=True).count()

        usuarios_data = [
            {
                'id': str(u.id),
                'email': u.email,
                'nombre': u.nombre or '',
                'apellido': u.apellido or '',
                'nombre_completo': f"{u.nombre} {u.apellido}".strip() or u.email,
                'rol': u.rol,
                'is_active': u.active,
                'last_login': u.last_login.isoformat() if u.last_login else None,
                'creado_en': u.creado_en.isoformat() if hasattr(u, 'creado_en') and u.creado_en else None,
            }
            for u in usuarios_qs
        ]

        return Response({
            'metricas': {
                'total_usuarios': total_usuarios,
                'administradores_count': admins_count,
                'tecnicos_count': tecnicos_count,
                'clientes_count': clientes_count,
                'activos_count': activos_count
            },
            'usuarios': usuarios_data
        }, status=status.HTTP_200_OK)






