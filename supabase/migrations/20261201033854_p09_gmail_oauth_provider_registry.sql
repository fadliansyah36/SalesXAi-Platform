begin;
insert into public.notification_provider_configs(provider_key,channel,enabled,configuration,secret_env_names)
values(
  'gmail_oauth','email',true,
  '{"transport":"gmail-api","auth":"oauth2-refresh-token"}'::jsonb,
  '["GOOGLE_OAUTH_CLIENT_ID","GOOGLE_OAUTH_CLIENT_SECRET","GOOGLE_OAUTH_REFRESH_TOKEN","GOOGLE_OAUTH_SENDER_EMAIL"]'::jsonb
)
on conflict(provider_key) do update set
  channel=excluded.channel,
  configuration=excluded.configuration,
  secret_env_names=excluded.secret_env_names,
  updated_at=now();
commit;

