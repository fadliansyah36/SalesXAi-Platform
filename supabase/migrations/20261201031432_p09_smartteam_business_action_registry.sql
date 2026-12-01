begin;
insert into public.workflow_action_registry(action_key,version,description,required_permission,input_schema,output_schema)
values
 ('smartteam.visit.assign',1,'Assign a SmartTeam field visit to a sales profile through the SmartTeam application service.','smartteam:visit:manage',
  '{"type":"object","required":["visit_id","sales_profile_id","idempotency_key"],"properties":{"visit_id":{"type":"string","format":"uuid"},"sales_profile_id":{"type":"string","format":"uuid"},"idempotency_key":{"type":"string","minLength":8,"maxLength":128}},"additionalProperties":false}',
  '{"type":"object"}'),
 ('smartteam.visit.cancel',1,'Cancel a SmartTeam field visit through the SmartTeam application service.','smartteam:visit:manage',
  '{"type":"object","required":["visit_id","reason"],"properties":{"visit_id":{"type":"string","format":"uuid"},"reason":{"type":"string","minLength":3,"maxLength":500}},"additionalProperties":false}',
  '{"type":"object"}')
on conflict(action_key) do update set version=excluded.version,description=excluded.description,
 required_permission=excluded.required_permission,input_schema=excluded.input_schema,
 output_schema=excluded.output_schema,enabled=true,updated_at=now();
commit;
