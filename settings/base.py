from datetime import timedelta

from celery.schedules import crontab

from .conf import BASE_DIR, env

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

DJANGO_APPS = [
    "jazzmin",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "django_filters",
    "django_celery_beat",
]

LOCAL_APPS = [
    "apps.core",
    "apps.users",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.reviews",
    "apps.notifications",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "settings.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "settings.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", default="shopora"),
        "USER": env("POSTGRES_USER", default="shopora"),
        "PASSWORD": env("POSTGRES_PASSWORD", default=""),
        "HOST": env("POSTGRES_HOST", default="localhost"),
        "PORT": env("POSTGRES_PORT", default="5433"),
    }
}

CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": env("REDIS_URL", default="redis://localhost:6379/0"),
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    }
}

RESPONSE_CACHE_ENABLED = env.bool("RESPONSE_CACHE_ENABLED", default=True)
RESPONSE_CACHE_TTL = 60 * 5

ORDER_PAYMENT_TIMEOUT_MINUTES = 30  # unpaid orders are cancelled after this
LOCK_TIMEOUT_SECONDS = 30  # a lock of a dead worker is freed after this
LOCK_WAIT_SECONDS = 5  # how long a request waits for a busy lock

_PWD = "django.contrib.auth.password_validation"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"{_PWD}.UserAttributeSimilarityValidator"},
    {"NAME": f"{_PWD}.MinimumLengthValidator"},
    {"NAME": f"{_PWD}.CommonPasswordValidator"},
    {"NAME": f"{_PWD}.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ru", "Русский"), ("kk", "Қазақша")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Almaty"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "users.User"

OTP_TTL_SECONDS = 300
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 60

JAZZMIN_SETTINGS = {
    "site_title": "Shopora admin",
    "site_header": "Shopora",
    "welcome_sign": "Shopora administration",
    "icons": {"users.User": "fas fa-user", "users.Profile": "fas fa-id-card"},
}

REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.users.authentication.RedisJWTAuthentication",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/min",
        "user": "300/min",
        "login": "5/min",
        "register": "10/hour",
        "otp": "10/min",
        "checkout": "10/min",
        "payment": "10/min",
        "review": "20/hour",
    },
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,  # rotation is blacklisted in Redis
}

CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/1")
CELERY_RESULT_BACKEND = CELERY_BROKER_URL
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_TIME_LIMIT = 5 * 60
CELERY_TASK_ACKS_LATE = True  # a task of a crashed worker is run again
CELERY_RESULT_EXPIRES = 60 * 60
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Periodic tasks. beat copies them to the database, where the admin can edit them.
CELERY_BEAT_SCHEDULE = {
    "orders-cancel-unpaid": {
        "task": "orders.cancel_unpaid_orders",
        "schedule": crontab(minute="*/5"),
    },
    "orders-daily-sales-report": {
        "task": "orders.daily_sales_report",
        "schedule": crontab(hour=8, minute=0),
    },
    "cart-remind-abandoned": {
        "task": "cart.remind_abandoned_carts",
        "schedule": crontab(minute=0),
    },
    "catalog-report-low-stock": {
        "task": "catalog.report_low_stock",
        "schedule": crontab(hour=9, minute=0),
    },
    "reviews-remind-to-review": {
        "task": "reviews.remind_to_review",
        "schedule": crontab(hour=12, minute=0),
    },
    "notifications-delete-old": {
        "task": "notifications.delete_old_notifications",
        "schedule": crontab(hour=3, minute=0),
    },
    "payments-purge-failed": {
        "task": "payments.purge_failed_payments",
        "schedule": crontab(hour=3, minute=30),
    },
    "users-purge-unverified": {
        "task": "users.purge_unverified_users",
        "schedule": crontab(hour=4, minute=0),
    },
    "core-cleanup-sessions": {
        "task": "core.cleanup_expired_sessions",
        "schedule": crontab(hour=4, minute=30),
    },
}

EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@shopora.local")
