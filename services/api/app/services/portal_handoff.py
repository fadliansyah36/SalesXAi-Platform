from __future__ import annotations

from uuid import UUID

import asyncpg

from app.repositories.portal_handoff import PortalHandoffRepository


class PortalHandoffService:
    def __init__(self, repository: PortalHandoffRepository | None = None):
        self.repository = repository or PortalHandoffRepository()

    async def has_target_portal_permission(
        self, connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, permission_key: str
    ) -> bool:
        return await self.repository.has_target_portal_permission(
            connection,organization_id,user_id,permission_key
        )

    async def create(
        self, connection: asyncpg.Connection, token_hash: str, actor_user_id: UUID,
        organization_id: UUID, target_portal: str, target_origin: str,
        encrypted_session: str, expires_at,
    ) -> None:
        await self.repository.purge_expired(connection)
        await self.repository.create(
            connection,token_hash,actor_user_id,organization_id,target_portal,
            target_origin,encrypted_session,expires_at,
        )

    async def consume(self, connection: asyncpg.Connection, token_hash: str, target_origin: str):
        return await self.repository.consume(connection,token_hash,target_origin)


portal_handoff_service = PortalHandoffService()
