from __future__ import annotations

from uuid import UUID

import asyncpg


class PortalHandoffRepository:
    async def has_target_portal_permission(
        self, connection: asyncpg.Connection, organization_id: UUID, user_id: UUID, permission_key: str
    ) -> bool:
        return bool(await connection.fetchval(
            """with recursive role_tree(role_id,parent_role_id) as (
                 select r.id,r.parent_role_id from public.organization_memberships m
                 join public.user_role_assignments ura on ura.membership_id=m.id and ura.user_id=m.user_id
                 join public.roles r on r.id=ura.role_id
                 where m.organization_id=$1 and m.user_id=$2 and m.status='active'
                   and ura.revoked_at is null and ura.starts_at<=now()
                   and (ura.expires_at is null or ura.expires_at>now())
                 union
                 select parent.id,parent.parent_role_id from role_tree child
                 join public.roles parent on parent.id=child.parent_role_id
               )
               select exists(select 1 from role_tree rt
                 join public.role_permissions rp on rp.role_id=rt.role_id
                 where rp.permission_key=$3)""",
            organization_id,user_id,permission_key,
        ))

    async def purge_expired(self, connection: asyncpg.Connection) -> None:
        await connection.execute(
            """delete from public.auth_portal_handoffs
               where expires_at<now()-interval '1 day'
                  or consumed_at<now()-interval '1 day'"""
        )

    async def create(
        self, connection: asyncpg.Connection, token_hash: str, actor_user_id: UUID,
        organization_id: UUID, target_portal: str, target_origin: str,
        encrypted_session: str, expires_at,
    ) -> None:
        await connection.execute(
            """insert into public.auth_portal_handoffs
               (token_hash,actor_user_id,organization_id,target_portal,target_origin,encrypted_session,expires_at)
               values($1,$2,$3,$4,$5,$6,$7)""",
            token_hash,actor_user_id,organization_id,target_portal,target_origin,encrypted_session,expires_at,
        )

    async def consume(
        self, connection: asyncpg.Connection, token_hash: str, target_origin: str
    ):
        return await connection.fetchrow(
            """update public.auth_portal_handoffs h set consumed_at=now()
               where h.token_hash=$1 and h.target_origin=$2 and h.expires_at>now() and h.consumed_at is null
                 and exists (
                   with recursive role_tree(role_id,parent_role_id) as (
                     select r.id,r.parent_role_id from public.organization_memberships m
                     join public.user_role_assignments ura on ura.membership_id=m.id and ura.user_id=m.user_id
                     join public.roles r on r.id=ura.role_id
                     where m.organization_id=h.organization_id and m.user_id=h.actor_user_id and m.status='active'
                       and ura.revoked_at is null and ura.starts_at<=now()
                       and (ura.expires_at is null or ura.expires_at>now())
                     union select parent.id,parent.parent_role_id from role_tree child
                       join public.roles parent on parent.id=child.parent_role_id
                   )
                   select 1 from role_tree rt join public.role_permissions rp on rp.role_id=rt.role_id
                   where rp.permission_key='portal:'||h.target_portal||':access'
                 )
               returning h.encrypted_session""",
            token_hash,target_origin,
        )
