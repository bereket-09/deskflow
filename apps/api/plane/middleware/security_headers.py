# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Extra response headers for the API.

Django's SecurityMiddleware already sets X-Content-Type-Options, Referrer-Policy (SECURE_REFERRER_POLICY) and
HSTS (SECURE_HSTS_SECONDS, only sent over https). XFrameOptionsMiddleware sets X-Frame-Options. This adds the CSP and
Permissions-Policy headers. API responses are JSON/redirects, so the CSP can be fully locked down.
"""

# Swagger UI loads scripts from a CDN, so the schema pages keep Django defaults
_SKIP_PREFIXES = ("/api/schema/",)

CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith(_SKIP_PREFIXES):
            response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
        return response
