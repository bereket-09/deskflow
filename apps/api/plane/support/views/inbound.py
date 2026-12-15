# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
HTTP inbound email, for mail services that POST the raw message (Mailgun "mime" routes,
Postmark raw, SES → SNS/Lambda, Cloudflare Email Workers, etc.).

POST /api/support/inbound/<desk_id>/
  Header  X-Support-Secret: <desk.inbound_webhook_secret>
  Body    the raw RFC 822 message, or a form field named "body-mime" / "email" / "raw".
"""

import hmac

from rest_framework import status
from rest_framework.parsers import BaseParser, FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.support.models import SupportDesk
from plane.support.serializers import InboundEmailSerializer
from plane.support.services.inbound_email import process_raw_email

MAX_RAW_EMAIL_BYTES = 30 * 1024 * 1024


class RawEmailParser(BaseParser):
    media_type = "message/rfc822"

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read(MAX_RAW_EMAIL_BYTES + 1)


class PlainBytesParser(RawEmailParser):
    media_type = "*/*"


class InboundEmailWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [MultiPartParser, FormParser, RawEmailParser, PlainBytesParser]
    throttle_scope = "support_inbound"

    def post(self, request, desk_id):
        desk = SupportDesk.objects.filter(pk=desk_id, is_enabled=True).first()
        secret = request.headers.get("X-Support-Secret", "")
        if desk is None or not secret or not hmac.compare_digest(secret, desk.inbound_webhook_secret):
            return Response(status=status.HTTP_404_NOT_FOUND)

        raw = request.data
        if not isinstance(raw, (bytes, bytearray)):
            value = next((raw.get(k) for k in ("body-mime", "email", "raw") if raw.get(k)), None)
            if value is None:
                upload = next(iter(request.FILES.values()), None)
                value = upload.read() if upload else None
            raw = value.encode() if isinstance(value, str) else value
        if not raw:
            return Response({"error": "No message"}, status=status.HTTP_400_BAD_REQUEST)
        if len(raw) > MAX_RAW_EMAIL_BYTES:
            return Response({"error": "Message too large"}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)

        log = process_raw_email(desk, bytes(raw))
        if log is None:
            return Response({"status": "duplicate"}, status=status.HTTP_200_OK)
        return Response(InboundEmailSerializer(log).data, status=status.HTTP_200_OK)
