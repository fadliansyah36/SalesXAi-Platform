from __future__ import annotations

import asyncio
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any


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
        host = os.getenv("SALESX_SMTP_HOST")
        username = os.getenv("SALESX_SMTP_USERNAME")
        password = os.getenv("SALESX_SMTP_PASSWORD")
        sender = os.getenv("SALESX_SMTP_FROM")
        if not all((host, sender)):
            raise ProviderNotConfigured("smtp_not_configured")
        port = int(os.getenv("SALESX_SMTP_PORT", "587"))
        use_tls = os.getenv("SALESX_SMTP_USE_TLS", "true").lower() == "true"
        message = EmailMessage()
        message["From"] = sender
        message["To"] = destination
        message["Subject"] = str(payload.get("subject") or payload.get("title") or "SalesX-Ai notification")[:180]
        message.set_content(str(payload.get("body") or ""))
        def deliver() -> str | None:
            with smtplib.SMTP(host, port, timeout=15) as client:
                if use_tls:
                    client.starttls()
                if username and password:
                    client.login(username, password)
                client.send_message(message)
            return message.get("Message-ID")
        message_id = await asyncio.to_thread(deliver)
        return DeliveryReceipt(self.provider_key, message_id)


class WebPushProvider(NotificationProvider):
    provider_key = "web_push"

    async def send(self, destination: str, payload: dict[str, Any]) -> DeliveryReceipt:
        private_key = os.getenv("SALESX_VAPID_PRIVATE_KEY")
        subject = os.getenv("SALESX_VAPID_SUBJECT")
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
    "web_push": WebPushProvider(),
}


def get_notification_provider(provider_key: str) -> NotificationProvider:
    provider = PROVIDERS.get(provider_key)
    if provider is None:
        raise ProviderNotConfigured("notification_provider_not_registered")
    return provider
