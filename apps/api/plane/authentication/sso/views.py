# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import secrets
import uuid
from urllib.parse import urlencode, urljoin

from django.http import HttpResponse, HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.authentication.rate_limit import throttle_auth_redirect
from plane.authentication.utils.host import base_host
from plane.authentication.utils.login import user_login
from plane.authentication.utils.oauth_state import validate_oauth_state
from plane.authentication.utils.redirection_path import get_redirection_path
from plane.authentication.utils.user_auth_workflow import post_user_auth_workflow
from plane.license.models import Instance
from plane.utils.path_validator import validate_next_path

from .ldap import LDAPProvider
from .oidc import OIDCProvider, pkce_pair
from .saml import SAMLProvider, get_saml_config, is_saml_configured, pop_relay, sp_metadata_xml, start_login


def _fail(request, exc, host=None, next_path=None):
    params = exc.get_error_dict()
    if next_path:
        params["next_path"] = str(validate_next_path(next_path))
    return HttpResponseRedirect(urljoin(host or base_host(request=request, is_app=True), "?" + urlencode(params)))


class OIDCInitiateEndpoint(View):
    def get(self, request):
        request.session["host"] = base_host(request=request, is_app=True)
        next_path = request.GET.get("next_path")
        if next_path:
            request.session["next_path"] = str(validate_next_path(next_path))
        instance = Instance.objects.first()
        if instance is None or not instance.is_setup_done:
            return _fail(request, AuthenticationException(
                error_code=AUTHENTICATION_ERROR_CODES["INSTANCE_NOT_CONFIGURED"],
                error_message="INSTANCE_NOT_CONFIGURED"), next_path=next_path)
        try:
            state, nonce = uuid.uuid4().hex, secrets.token_urlsafe(24)
            verifier, _ = pkce_pair()
            provider = OIDCProvider(request=request, state=state, nonce=nonce, verifier=verifier)
            request.session["state"] = state
            request.session["oidc_nonce"] = nonce
            request.session["oidc_verifier"] = verifier
            return HttpResponseRedirect(provider.get_auth_url())
        except AuthenticationException as e:
            return _fail(request, e, next_path=next_path)


class OIDCCallbackEndpoint(View):
    def get(self, request):
        code, state = request.GET.get("code"), request.GET.get("state")
        host = request.session.get("host") or base_host(request=request, is_app=True)
        next_path = request.session.get("next_path")
        nonce = request.session.pop("oidc_nonce", None)
        verifier = request.session.pop("oidc_verifier", None)
        bad = AuthenticationException(error_code=AUTHENTICATION_ERROR_CODES["OIDC_PROVIDER_ERROR"],
                                      error_message="OIDC_PROVIDER_ERROR")
        if not validate_oauth_state(request=request, state=state) or not code or not nonce:
            return _fail(request, bad, host, next_path)
        try:
            provider = OIDCProvider(request=request, code=code, nonce=nonce, verifier=verifier,
                                    callback=post_user_auth_workflow)
            user = provider.authenticate()
            user_login(request=request, user=user, is_app=True)
            path = str(validate_next_path(next_path)) if next_path else get_redirection_path(user=user)
            return HttpResponseRedirect(urljoin(host, path))
        except AuthenticationException as e:
            return _fail(request, e, host, next_path)


class LDAPSignInEndpoint(View):
    @throttle_auth_redirect(is_app=True)
    def post(self, request):
        host = base_host(request=request, is_app=True)
        next_path = request.POST.get("next_path")
        try:
            provider = LDAPProvider(request=request, login=(request.POST.get("username") or "").strip(),
                                    password=request.POST.get("password") or "", callback=post_user_auth_workflow)
            user = provider.authenticate()
            user_login(request=request, user=user, is_app=True)
            path = str(validate_next_path(next_path)) if next_path else get_redirection_path(user=user)
            return HttpResponseRedirect(urljoin(host, path))
        except AuthenticationException as e:
            return _fail(request, e, host, next_path)


class SAMLInitiateEndpoint(View):
    @throttle_auth_redirect(is_app=True)
    def get(self, request):
        host = base_host(request=request, is_app=True)
        next_path = request.GET.get("next_path")
        next_path = str(validate_next_path(next_path)) if next_path else ""
        instance = Instance.objects.first()
        if instance is None or not instance.is_setup_done:
            return _fail(request, AuthenticationException(
                error_code=AUTHENTICATION_ERROR_CODES["INSTANCE_NOT_CONFIGURED"],
                error_message="INSTANCE_NOT_CONFIGURED"), host, next_path)
        try:
            cfg = get_saml_config()
            if not is_saml_configured(cfg):
                raise AuthenticationException(error_code=AUTHENTICATION_ERROR_CODES["SAML_NOT_CONFIGURED"],
                                              error_message="SAML_NOT_CONFIGURED")
            return HttpResponseRedirect(start_login(cfg, request, next_path))
        except AuthenticationException as e:
            return _fail(request, e, host, next_path)


@method_decorator(csrf_exempt, name="dispatch")
class SAMLACSEndpoint(View):
    """Assertion consumer service. The IdP posts cross-site, so CSRF does not apply; the single-use RelayState
    (bound to the request we sent) and the signed, audience-restricted assertion are the protection."""

    def post(self, request):
        relay = pop_relay(request.POST.get("RelayState"))
        host = base_host(request=request, is_app=True)
        next_path = (relay or {}).get("next_path") or None
        if relay is None:
            return _fail(request, AuthenticationException(
                error_code=AUTHENTICATION_ERROR_CODES["SAML_PROVIDER_ERROR"], error_message="SAML_PROVIDER_ERROR"),
                host)
        try:
            provider = SAMLProvider(request=request, callback=post_user_auth_workflow)
            user = provider.authenticate(request.POST.get("SAMLResponse"), relay)
            user_login(request=request, user=user, is_app=True)
            path = str(validate_next_path(next_path)) if next_path else get_redirection_path(user=user)
            return HttpResponseRedirect(urljoin(host, path))
        except AuthenticationException as e:
            return _fail(request, e, host, next_path)


class SAMLMetadataEndpoint(View):
    """SP metadata for the IdP admin (entity ID, ACS URL)."""

    def get(self, request):
        cfg = get_saml_config()
        if not is_saml_configured(cfg):
            return HttpResponse(status=404)
        try:
            return HttpResponse(sp_metadata_xml(cfg, request), content_type="application/samlmetadata+xml")
        except AuthenticationException:
            return HttpResponse(status=404)
