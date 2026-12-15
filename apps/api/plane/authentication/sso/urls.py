# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from .views import (
    LDAPSignInEndpoint,
    OIDCCallbackEndpoint,
    OIDCInitiateEndpoint,
    SAMLACSEndpoint,
    SAMLInitiateEndpoint,
    SAMLMetadataEndpoint,
)

urlpatterns = [
    path("oidc/", OIDCInitiateEndpoint.as_view(), name="oidc-initiate"),
    path("oidc/callback/", OIDCCallbackEndpoint.as_view(), name="oidc-callback"),
    path("saml/", SAMLInitiateEndpoint.as_view(), name="saml-initiate"),
    path("saml/acs/", SAMLACSEndpoint.as_view(), name="saml-acs"),
    path("saml/metadata/", SAMLMetadataEndpoint.as_view(), name="saml-metadata"),
    path("ldap/sign-in/", LDAPSignInEndpoint.as_view(), name="ldap-sign-in"),
]
