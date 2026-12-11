"""
Finding the visitor's real IP address, for the login lockout (django-axes).

On this computer (runserver) the browser talks to Django directly, so the address
the connection comes from (REMOTE_ADDR) is the visitor.

On a real server there is usually a proxy in front of Django (nginx, the hosting
platform's load balancer). Then REMOTE_ADDR is the *proxy*, the same for everyone,
and the visitor's address is in the X-Forwarded-For header instead:

    X-Forwarded-For: <what the visitor claims>, ..., <added by proxy 1>

Each proxy *appends* the address it received the request from. The visitor can
write anything at the start of the header, so it can't be trusted blindly. Only
the entries added by our own proxies are real, so with N proxies the visitor's
address is the N-th entry from the right. N comes from DJANGO_TRUSTED_PROXY_COUNT
in .env (0 = no proxy).
"""

from django.conf import settings


def client_ip(request):
    proxies = settings.TRUSTED_PROXY_COUNT
    if proxies > 0:
        forwarded = [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")]
        forwarded = [part for part in forwarded if part]
        if len(forwarded) >= proxies:
            return forwarded[-proxies]
    return request.META.get("REMOTE_ADDR")
