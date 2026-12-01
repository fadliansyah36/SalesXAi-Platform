from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import os
import smtplib
import socket
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


def validate_public_https_endpoint(endpoint: str) -> None:
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("web_push_endpoint_invalid")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("web_push_endpoint_host_invalid")
    try:
        port = parsed.port or 443
    except ValueError as exc:
        raise ValueError("web_push_endpoint_port_invalid") from exc
    try:
        addresses = {ipaddress.ip_address(host)}
    except ValueError as exc:
        if "." not in host:
            raise ValueError("web_push_endpoint_host_invalid") from exc
        resolved = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = {ipaddress.ip_address(item[4][0]) for item in resolved}
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("web_push_endpoint_address_not_public")


class ProviderNotConfigured(RuntimeError):
    pass


@dataclass(frozen=True)
class DeliveryReceipt:
    provider_key: str
    message_id: str | None = None


class NotificationProvider:
    provider_key: str

    async def send(self, destination: str, payload: dict[str, Any]) -> DeliveryReceipt:
        raise NotImplementedError


class SMTPEmailProvider(NotificationProvider):
    provider_key = "smtp"

    async def send(self, destination: str, payload: dict[str, Any]) -> DeliveryReceipt:
        host = os.getenv("SMTP_HOST")
        username = os.getenv("SMTP_USERNAME")
        password = os.getenv("SMTP_PASSWORD")
        sender = os.getenv("SMTP_FROM_EMAIL")
        sender_name = os.getenv("SMTP_FROM_NAME", "SalesX-Ai")
        if not all((host, sender)):
            raise ProviderNotConfigured("smtp_not_configured")
        port = int(os.getenv("SMTP_PORT", "587"))
        use_tls = os.getenv("SMTP_STARTTLS", "true").lower() == "true"
        timeout = float(os.getenv("SMTP_TIMEOUT_SECONDS", "10"))
        message = EmailMessage()
        message["From"] = f"{sender_name} <{sender}>"
        message["To"] = destination
        message["Subject"] = str(payload.get("subject") or payload.get("title") or "SalesX-Ai notification")[:180]
        message.set_content(str(payload.get("body") or ""))
        def deliver() -> str | None:
            with smtplib.SMTP(host, port, timeout=timeout) as client:
                if use_tls:
                    client.starttls()
                if username and password:
                    client.login(username, password)
                client.send_message(message)
            return message.get("Message-ID")
        message_id = await asyncio.to_thread(deliver)
        return DeliveryReceipt(self.provider_key, message_id)


class GoogleOAuthEmailProvider(NotificationProvider):
    provider_key = "gmail_oauth"

    async def send(self, destination: str, payload: dict[str, Any]) -> DeliveryReceipt:
        client_id = os.getenv("GOOGLE_OAUTH_CLIENT_ID")
        client_secret = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET")
        refresh_token = os.getenv("GOOGLE_OAUTH_REFRESH_TOKEN")
        sender = os.getenv("GOOGLE_OAUTH_SENDER_EMAIL")
        if not all((client_id, client_secret, refresh_token, sender)):
            raise ProviderNotConfigured("gmail_oauth_not_configured")

        def deliver() -> str | None:
            token_body = urlencode({
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }).encode()
            token_request = Request(
                "https://oauth2.googleapis.com/token",
                data=token_body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urlopen(token_request, timeout=15) as response:
                token_data = json.loads(response.read().decode())
            access_token = token_data.get("access_token")
            if not access_token:
                raise ProviderNotConfigured("gmail_oauth_access_token_missing")

            message = EmailMessage()
            message["From"] = sender
            message["To"] = destination
            message["Subject"] = str(payload.get("subject") or payload.get("title") or "SalesX-Ai notification")[:180]
            message.set_content(str(payload.get("body") or ""))
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii").rstrip("=")
            send_request = Request(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                data=json.dumps({"raw": raw}).encode(),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urlopen(send_request, timeout=15) as response:
                result = json.loads(response.read().decode())
            return result.get("id")

        message_id = await asyncio.to_thread(deliver)
        return DeliveryReceipt(self.provider_key, message_id)


class WebPushProvider(NotificationProvider):
    provider_key = "web_push"

    async def send(self, destination: str, payload: dict[str, Any]) -> DeliveryReceipt:
        await asyncio.to_thread(validate_public_https_endpoint, destination)
        private_key = os.getenv("VAPID_PRIVATE_KEY")
        subject = os.getenv("VAPID_SUBJECT")
        if not private_key or not subject:
            raise ProviderNotConfigured("web_push_not_configured")
        try:
            from pywebpush import webpush
        except ImportError as exc:
            raise ProviderNotConfigured("web_push_dependency_missing") from exc
        subscription = payload.get("subscription")
        if not isinstance(subscription, dict):
            raise ValueError("web_push_subscription_invalid")
        data = {
            "title": str(payload.get("title") or "SalesX-Ai"),
            "body": str(payload.get("body") or ""),
            "url": str(payload.get("action_url") or "/"),
            "notification_id": str(payload.get("notification_id") or ""),
        }
        def deliver() -> str | None:
            response = webpush(
                subscription_info=subscription,
                data=__import__("json").dumps(data),
                vapid_private_key=private_key,
                vapid_claims={"sub": subject},
                ttl=3600,
            )
            return getattr(response, "headers", {}).get("Location") if response else None
        message_id = await asyncio.to_thread(deliver)
        return DeliveryReceipt(self.provider_key, message_id)


PROVIDERS: dict[str, NotificationProvider] = {
    "smtp": SMTPEmailProvider(),
    "gmail_oauth": GoogleOAuthEmailProvider(),
    "web_push": WebPushProvider(),
}


def get_notification_provider(provider_key: str) -> NotificationProvider:
    provider = PROVIDERS.get(provider_key)
    if provider is None:
        raise ProviderNotConfigured("notification_provider_not_registered")
    return provider
