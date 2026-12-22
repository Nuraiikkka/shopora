# Shopora

Backend of an online shop: Django 5.2, Django REST Framework, PostgreSQL,
Redis and Celery. Customers browse the catalog, fill a cart, check out and pay.
Sellers manage their own products and ship orders. Admins see everything.

- JWT login by email, with email confirmation by a one-time code (OTP)
- Three roles (`customer`, `seller`, `admin`) with custom permission classes
- Catalog with categories, product images, stock, filters, search, sorting
- Cart, checkout in one database transaction with row locks, order status flow
- Payments through a stub provider, refunds
- Reviews (only after delivery) and in-app notifications
- Redis: response cache, rate limiting, OTP, token blacklist, user language, locks
- Celery: deferred and periodic tasks in every app
- Languages: English, Russian, Kazakh
- Jazzmin admin panel for every model

## Stack

| Part | Tool |
| --- | --- |
| API | Django 5.2, DRF, SimpleJWT |
| Database | PostgreSQL 16 |
| Cache, locks, limits | Redis 7 (django-redis) |
| Background work | Celery 5 + django-celery-beat |
| Tests and style | pytest, pytest-django, ruff |

## Quick start

You need Python 3.12 and Docker (for PostgreSQL and Redis).

```bash
git clone https://github.com/Nuraiikkka/shopora.git
cd shopora
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

Open `.env` and fill the two empty values: `SECRET_KEY` and `POSTGRES_PASSWORD`.
A key can be made with:

```bash
python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
```

Start the services and prepare the database:

```bash
docker compose up -d
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Demo data (users, catalog, orders, reviews):

```bash
python manage.py seed_demo --password "choose-a-password"
```

Without `--password` a random one is generated and printed once. The demo users
are `admin@`, `seller1@`, `seller2@`, `customer1@` ... `customer5@` on the domain
`demo.shopora.test`. `seed_demo --reset` removes the demo data and builds it again.

Open:

- API: http://127.0.0.1:8000/api/
- Admin: http://127.0.0.1:8000/admin/

> If Redis is already installed on your machine, it may take port 6379 before
> Docker does. Stop it, or change the port in `docker-compose.yml` and in
> `REDIS_URL` of `.env`.

### Background tasks

The API works without them, but emails, status checks and cleanups need a worker.
Run each command in its own terminal:

```bash
celery -A settings.celery worker -l info
celery -A settings.celery beat -l info
```

Beat keeps its schedule in the database (django-celery-beat), so the periodic
tasks can also be changed in the admin panel.

## Settings

| Module | Used for |
| --- | --- |
| `settings.env.local` | development (default in `.env.example`) |
| `settings.env.prod` | production: DEBUG off, secure cookies, HTTPS headers |
| `settings.env.test` | tests: in-memory cache, fast hasher, Celery runs at once |

All secrets come from environment variables or `.env`. The file is not in git.

## Tests and style

```bash
pytest
ruff check .
ruff format --check .
```

The tests use `settings.env.test` (see `pytest.ini`). Redis behaviour that
needs the real server (locks) has its own tests that skip when Redis is down.

## Project layout

```
settings/            base, conf, celery, urls, env/{local,prod,test}
apps/core/           base model, pagination, cache, locks, decorators, mixins, i18n helpers
apps/users/          custom User, Profile, JWT, OTP, roles
apps/catalog/        Category, Product, ProductImage, Stock
apps/cart/           Cart, CartItem
apps/orders/         Order, OrderItem, OrderStatusHistory, status rules, checkout service
apps/payments/       Payment, stub provider, refunds
apps/reviews/        Review, product rating
apps/notifications/  Notification, broadcast
locale/              en, ru, kk translations
docs/                ER diagram and Postman collection
```

Every app has `models`, `serializers`, `views`, `urls`, `permissions`, `admin`,
`tasks` and tests. Business logic lives in `services.py` (orders, payments,
reviews, notifications), views stay thin.

Rules used everywhere: one endpoint is one serializer, GET filters are
validated by a filter serializer, an update is `PATCH` only, and a delete has
its own `/delete/` URL.

## Database

![ER diagram](docs/er-diagram.png)

The picture is generated from the models, so it always matches the code:

```bash
python docs/make_er_diagram.py     # needs Graphviz (the `dot` command)
```

## API

Base path `/api/`. Send `Authorization: Bearer <access token>`.
Lists are paginated: `{"count", "next", "previous", "results"}`.
Errors have the shape `{"detail": "..."}` or `{"field": ["..."]}`.

### Users (`/api/users/`)

| Method | Path | Who | What |
| --- | --- | --- | --- |
| POST | `register/` | anyone | create an account, sends an OTP code |
| POST | `verify-email/` | anyone | confirm the code |
| POST | `resend-otp/` | anyone | send a new code (60 s cooldown) |
| POST | `login/` | anyone | get access and refresh tokens |
| POST | `token/refresh/` | anyone | new tokens, the old refresh stops working |
| POST | `logout/` | user | blacklist the tokens in Redis |
| GET | `me/` | user | own profile |
| PATCH | `me/update/` | user | change name, phone, language |
| POST | `change-password/` | user | change password, all old tokens die |
| GET | `/` | admin | list users (`role`, `is_active`, `search`, `ordering`) |

### Catalog (`/api/catalog/`)

| Method | Path | Who | What |
| --- | --- | --- | --- |
| GET | `categories/` | anyone | list (`parent`, `search`) |
| GET | `categories/<id>/` | anyone | category with its children |
| POST | `categories/create/` | admin | create |
| PATCH | `categories/<id>/update/` | admin | change |
| DELETE | `categories/<id>/delete/` | admin | delete (409 if not empty) |
| GET | `products/` | anyone | list with filters, search, sorting |
| GET | `products/<id>/` | anyone | detail with images and stock |
| GET | `products/mine/` | seller | own products |
| POST | `products/create/` | seller | create with stock |
| PATCH | `products/<id>/update/` | seller | change own product |
| DELETE | `products/<id>/delete/` | seller | hide (soft delete) |
| PATCH | `products/<id>/stock/` | seller | change quantity |
| POST | `products/<id>/images/` | seller | upload an image |
| DELETE | `product-images/<id>/delete/` | seller | remove an image |

### Cart, orders, payments

| Method | Path | Who | What |
| --- | --- | --- | --- |
| GET | `/api/cart/` | customer | cart with totals |
| POST | `/api/cart/items/` | customer | add a product |
| PATCH | `/api/cart/items/<id>/` | customer | change quantity |
| DELETE | `/api/cart/items/<id>/delete/` | customer | remove an item |
| DELETE | `/api/cart/clear/` | customer | empty the cart |
| POST | `/api/orders/checkout/` | customer | cart to order (stock is reserved) |
| GET | `/api/orders/` | user | own orders; seller sees orders with own products |
| GET | `/api/orders/<id>/` | user | detail with status history |
| POST | `/api/orders/<id>/cancel/` | customer | cancel a pending order |
| POST | `/api/orders/<id>/status/` | seller, admin | ship, deliver |
| POST | `/api/payments/orders/<id>/pay/` | customer | pay an order |
| GET | `/api/payments/` | user | payments |
| GET | `/api/payments/<id>/` | user | one payment |
| POST | `/api/payments/<id>/refund/` | admin | refund |

Order statuses: `pending` to `paid` or `cancelled`, `paid` to `shipped` or
`refunded`, `shipped` to `delivered`. Stock goes back to the shelf when an order
is cancelled or refunded.

### Reviews and notifications

| Method | Path | Who | What |
| --- | --- | --- | --- |
| GET | `/api/reviews/` | anyone | list (`product`, rating filters) |
| GET | `/api/reviews/mine/` | customer | own reviews |
| POST | `/api/reviews/create/` | customer | only for a delivered product |
| GET | `/api/reviews/<id>/` | anyone | detail |
| PATCH | `/api/reviews/<id>/update/` | author | change |
| DELETE | `/api/reviews/<id>/delete/` | author, admin | delete |
| GET | `/api/reviews/products/<id>/rating/` | anyone | average and star split |
| GET | `/api/notifications/` | user | own notifications |
| GET | `/api/notifications/unread-count/` | user | number of unread |
| PATCH | `/api/notifications/<id>/read/` | user | mark as read |
| POST | `/api/notifications/read-all/` | user | mark all as read |
| DELETE | `/api/notifications/<id>/delete/` | user | delete |
| POST | `/api/notifications/broadcast/` | admin | message to a whole role |

Every endpoint is also in the Postman collection (see below).

## Languages

Send `Accept-Language: en`, `ru` or `kk`. A logged-in user gets the language of
their profile instead (it is kept in Redis, so no extra query). Messages, emails
and notifications are translated with gettext (`locale/`). Names and
descriptions of categories and products are stored in `name`, `name_ru`,
`name_kk` (and `description*`); the API returns the requested language and falls
back to English.

After changing translatable strings:

```bash
python manage.py makemessages -l ru -l kk -l en --no-location --no-obsolete \
  -i ".venv" -i "*/tests/*" -i "conftest.py"
python manage.py compilemessages -l en -l ru -l kk
```

## Redis and Celery

Redis is used for:

- response cache of public lists with version-based invalidation (header `X-Cache: HIT` or `MISS`)
- rate limits: login 5 per minute, register 10 per hour, checkout and payment 10 per minute
- OTP codes and their cooldown
- JWT blacklist and the per-user token version
- the user language
- locks that make checkout safe when two people buy the last item

Celery tasks (each app has at least one deferred and one periodic):

| App | Deferred | Periodic |
| --- | --- | --- |
| core | send email | clean expired sessions (daily) |
| users | send OTP message | remove unverified accounts (daily) |
| catalog | low stock alert | low stock report for sellers (daily) |
| cart | cart reminder | remind about abandoned carts (hourly) |
| orders | order confirmation | cancel unpaid orders (every 5 min), daily sales report |
| payments | payment receipt | purge old failed payments (daily) |
| reviews | tell the seller about a review | remind to review a delivered order (daily) |
| notifications | notification email | delete old notifications (daily) |

The exact schedule is `CELERY_BEAT_SCHEDULE` in `settings/base.py`.

## Postman

`docs/postman/shopora.postman_collection.json` has every endpoint in 9 folders.

1. Import the file into Postman.
2. Run `python manage.py seed_demo --password "choose-a-password"`.
3. Put the same password into the collection variable `password`
   (and change `base_url` if the server is not on port 8000).
4. Send the three **Login** requests first. They save the tokens into
   collection variables, and the other requests use them.
5. Run the folders in order, or use the Collection Runner on the whole collection.

Each request has tests for the expected status code, and ids that later
requests need (product, order, payment, review) are saved automatically.
The image upload request needs a file chosen in its Body tab.

## Production notes

- Use `settings.env.prod`, set `DEBUG=False`, a real `ALLOWED_HOSTS` and a strong `SECRET_KEY`.
- Run with a WSGI server (gunicorn or uwsgi) behind HTTPS, not `runserver`.
- Run a Celery worker and beat as separate processes.
- Back up PostgreSQL. Redis holds only cache, limits and tokens.
