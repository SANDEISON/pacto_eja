import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from core.menu import (
    forms_management_access,
    activity_management_access,
    evaluator_opportunities_access,
    evaluator_portal_access,
    evaluator_section_access,
    management_access,
    review_management_access,
    staff_only,
    reports_access,
)


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


def env_flag(name, default=False):
    """Lê uma variável de ambiente booleana aceitando formatos comuns."""
    fallback = "true" if default else "false"
    return os.environ.get(name, fallback).lower() in {"1", "true", "yes"}


def env_list(name, default=""):
    """Converte uma variável separada por vírgulas em uma lista sem itens vazios."""
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


INSECURE_DEFAULT_SECRET_KEY = "django-insecure-change-me-in-production"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", INSECURE_DEFAULT_SECRET_KEY)
DEBUG = env_flag("DJANGO_DEBUG", default=True)
if not DEBUG and SECRET_KEY == INSECURE_DEFAULT_SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG=False")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# Public path used by the STI reverse proxy. The proxy must strip this prefix
# before forwarding the request to Gunicorn.
FORCE_SCRIPT_NAME = os.environ.get("DJANGO_FORCE_SCRIPT_NAME", "").rstrip("/") or None
# Canonical public address, including the deployment prefix, for shared PDFs.
PUBLIC_BASE_URL = os.environ.get(
    "DJANGO_PUBLIC_BASE_URL", "https://www.ce.ufpb.br/catedraunescoeja/eventos"
).strip().rstrip("/")

INSTALLED_APPS = [
    "django_components",
    "django_adminlte4",  # must precede django.contrib.admin so the theme overrides win
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "core",
    "formularios",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.RequiredPasswordChangeMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "pacto_eja.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": False,
        "OPTIONS": {
            "loaders": [
                "django_components.template_loader.Loader",
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "django_adminlte4.context_processors.adminlte",
            ],
        },
    }
]

WSGI_APPLICATION = "pacto_eja.wsgi.application"
ASGI_APPLICATION = "pacto_eja.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "db_pacto_eja"),
        "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
        "USER": os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Maceio"
USE_I18N = True
USE_TZ = True

STATIC_URL = f"{FORCE_SCRIPT_NAME}/static/" if FORCE_SCRIPT_NAME else "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = f"{FORCE_SCRIPT_NAME}/media/" if FORCE_SCRIPT_NAME else "/media/"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedStaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Em desenvolvimento, a senha temporária é impressa no terminal. Em produção,
# configure o backend SMTP e as credenciais por variáveis de ambiente.
EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND",
    (
        "django.core.mail.backends.console.EmailBackend"
        if DEBUG
        else "django.core.mail.backends.smtp.EmailBackend"
    ),
)
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_flag("DJANGO_EMAIL_USE_TLS", default=not DEBUG)
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.environ.get(
    "DJANGO_DEFAULT_FROM_EMAIL",
    "Pacto EJA <nao-responda@pactoeja.local>",
)

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

LOGIN_URL = "accounts:signin"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "accounts:signin"

ADMINLTE = {
    "title": "Pacto EJA",
    "title_postfix": " | Educação que transforma",
    "logo": "<b>Pacto</b> EJA",
    "logo_alt_text": "Pacto EJA",
    "logo_img": "img/logo.svg",
    "logo_img_alt": "Pacto EJA",
    "logo_img_class": "brand-image",
    "admin_brand": "Pacto EJA — Administração",
    "admin_enabled": True,
    "assets_mode": "static",
    "sidebar_theme": "light",
    "classes_sidebar": "bg-white shadow-sm",
    "classes_body": "bg-body-tertiary",
    "navbar_search": False,
    "color_mode_toggle": True,
    "sidebar_docs_url": None,
    "footer_left": "<strong>Pacto EJA</strong> — Programa de Formação de Educadores",
    "footer_right": "Educação que transforma",
    "menu": [
        {"text": "Início", "route": "dashboard", "icon": "bi bi-house-door-fill"},
        {"header": "AVALIAÇÃO", "can": evaluator_section_access},
        {"text": "Chamadas para avaliadores", "route": "chamadas_avaliadores", "icon": "bi bi-megaphone-fill", "can": evaluator_opportunities_access},
        {"text": "Meus trabalhos para avaliar", "route": "minhas_avaliacoes", "icon": "bi bi-clipboard2-check-fill", "can": evaluator_portal_access},
        {"header": "GESTÃO", "can": reports_access},
        {"text": "Eventos e atividades", "route": "atividade_list", "icon": "bi bi-calendar2-event-fill", "can": activity_management_access},
        {"text": "Chamadas e avaliações", "route": "chamada_avaliadores_list", "icon": "bi bi-person-check-fill", "can": review_management_access},
        # {"text": "Educadores", "route": "educator_list", "icon": "bi bi-people-fill", "can": educator_management_access},
        {
            "text": "Relatórios",
            "icon": "bi bi-bar-chart-fill",
            "can": reports_access,
            "submenu": [
                {"text": "Atividades", "route": "reports", "icon": "bi bi-calendar2-check", "can": reports_access},
                {"text": "Certificados", "route": "reports_certificados", "icon": "bi bi-award", "can": reports_access},
            ],
        },
        {"header": "SISTEMA", "can": management_access},
        {
            "text": "Administrar",
            "icon": "bi bi-briefcase-fill",
            "can": management_access,
            "submenu": [
                {"text": "Formulários", "route": "formularios_lista", "icon": "bi bi-ui-checks", "can": forms_management_access},
                # {"text": "Usuários", "route": "user_list", "icon": "bi bi-people", "can": "auth.view_user"},
                {"text": "Perfis de acesso", "route": "group_list", "icon": "bi bi-collection", "can": "auth.view_group"},
                {"text": "Cidades", "route": "city_list", "icon": "bi bi-buildings", "can": "core.view_cidade"},
                {"text": "Cores/raças", "route": "race_color_list", "icon": "bi bi-palette", "can": "core.view_corraca"},
                {"text": "Cursos para certificados", "route": "certificate_course_list", "icon": "bi bi-award", "can": ["core.view_cursocertificado", "core.change_cursocertificado"]},
                {"text": "Gêneros", "route": "educator_gender_list", "icon": "bi bi-gender-ambiguous", "can": ["core.view_educadorgenero", "core.change_educadorgenero"]},
                {"text": "Educadores", "route": "educator_model_list", "icon": "bi bi-person-badge", "can": "core.view_educador"},
                {"text": "Escolas", "route": "school_list", "icon": "bi bi-building", "can": "core.view_escola"},
                {"text": "Estados", "route": "state_list", "icon": "bi bi-map", "can": "core.view_estado"},
                {"text": "Eixo da proposta", "route": "proposal_axis_list", "icon": "bi bi-diagram-2", "can": ["core.view_eixoproposta", "core.change_eixoproposta"]},
                {"text": "Níveis", "route": "level_list", "icon": "bi bi-mortarboard", "can": "core.view_nivel"},
                {"text": "Funções da equipe", "route": "team_role_list", "icon": "bi bi-person-badge", "can": ["core.view_funcaoequipe", "core.change_funcaoequipe"]},
                {"text": "Equipes dos eventos", "route": "event_team_list", "icon": "bi bi-people-fill", "can": ["core.view_equipeevento", "core.change_equipeevento"]},
                {"text": "Tipos de evento", "route": "event_type_list", "icon": "bi bi-calendar-event", "can": ["core.view_tipoevento", "core.change_tipoevento"]},
                {"text": "Modalidades", "route": "modality_list", "icon": "bi bi-diagram-3", "can": "core.view_modalidade"},
                {"text": "Situações", "route": "situation_list", "icon": "bi bi-ui-checks", "can": "core.view_situacao"},
                {"text": "Salas", "route": "room_list", "icon": "bi bi-door-open", "can": ["core.view_sala", "core.change_sala"]},
                {"text": "Temáticas das salas", "route": "room_theme_list", "icon": "bi bi-tags", "can": ["core.view_tematicasala", "core.change_tematicasala"]},
            ],
        },
        {"text": "Meu perfil", "route": "profile", "icon": "bi bi-person-circle"},
        {"text": "Sair", "route": "accounts:logout", "icon": "bi bi-box-arrow-right", "method": "post"},
    ],
}
