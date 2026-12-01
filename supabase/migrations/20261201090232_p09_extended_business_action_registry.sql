begin;

insert into public.workflow_action_registry
  (action_key,version,description,required_permission,input_schema,output_schema,enabled)
values
('smartorder.stock.move',1,
 'Move stock through the SmartOrder inventory application service with an idempotency key.',
 'commerce:inventory:manage',
 '{"type":"object","required":["warehouse_id","product_id","variant_id","movement_type","quantity","reason","idempotency_key"],"properties":{"warehouse_id":{"type":"string","format":"uuid"},"product_id":{"type":"string","format":"uuid"},"variant_id":{"type":"string","format":"uuid"},"movement_type":{"type":"string","enum":["stock_in","stock_out","adjustment"]},"quantity":{"type":"number","exclusiveMinimum":0},"adjustment_delta":{"type":["number","null"]},"reason":{"type":"string","minLength":3,"maxLength":500},"idempotency_key":{"type":"string","minLength":8,"maxLength":128}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartorder.promotion.create',1,
 'Create a validated promotion through the SmartOrder application service.',
 'commerce:promotion:manage',
 '{"type":"object","required":["code","name","starts_at","ends_at","rules"],"properties":{"code":{"type":"string","minLength":2,"maxLength":60},"name":{"type":"string","minLength":2,"maxLength":180},"description":{"type":["string","null"]},"starts_at":{"type":"string"},"ends_at":{"type":"string"},"priority":{"type":"integer"},"stackable":{"type":"boolean"},"stacking_group":{"type":["string","null"]},"max_redemptions":{"type":["integer","null"],"exclusiveMinimum":0,"maximum":10000000},"max_per_customer":{"type":["integer","null"],"exclusiveMinimum":0,"maximum":1000000},"rules":{"type":"array","minItems":1,"maxItems":20,"items":{"type":"object"}}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartorder.promotion.update',1,
 'Update a promotion through the SmartOrder application service.',
 'commerce:promotion:manage',
 '{"type":"object","required":["promotion_id","update"],"properties":{"promotion_id":{"type":"string","format":"uuid"},"update":{"type":"object","required":["code","name","starts_at","ends_at","rules"],"properties":{"code":{"type":"string","minLength":2,"maxLength":60},"name":{"type":"string","minLength":2,"maxLength":180},"description":{"type":["string","null"]},"starts_at":{"type":"string"},"ends_at":{"type":"string"},"priority":{"type":"integer"},"stackable":{"type":"boolean"},"stacking_group":{"type":["string","null"]},"max_redemptions":{"type":["integer","null"],"exclusiveMinimum":0,"maximum":10000000},"max_per_customer":{"type":["integer","null"],"exclusiveMinimum":0,"maximum":1000000},"rules":{"type":"array","minItems":1,"maxItems":20,"items":{"type":"object"}},"status":{"type":"string","enum":["active","inactive","archived"]}},"additionalProperties":false}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartteam.visit.check_in',1,
 'Check in to an assigned visit through the SmartTeam application service.',
 'smartteam:visit:execute',
 '{"type":"object","required":["visit_id","location","idempotency_key"],"properties":{"visit_id":{"type":"string","format":"uuid"},"idempotency_key":{"type":"string","minLength":8,"maxLength":128},"location":{"type":"object","required":["latitude","longitude","accuracy_m"],"properties":{"latitude":{"type":"number","minimum":-90,"maximum":90},"longitude":{"type":"number","minimum":-180,"maximum":180},"accuracy_m":{"type":"number","minimum":0,"maximum":10000},"source":{"type":"string","enum":["gps","network","fused","manual"]},"captured_at":{"type":["string","null"],"format":"date-time"}},"additionalProperties":false}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartteam.visit.check_out',1,
 'Check out of an assigned visit through the SmartTeam application service.',
 'smartteam:visit:execute',
 '{"type":"object","required":["visit_id","location","idempotency_key"],"properties":{"visit_id":{"type":"string","format":"uuid"},"idempotency_key":{"type":"string","minLength":8,"maxLength":128},"location":{"type":"object","required":["latitude","longitude","accuracy_m"],"properties":{"latitude":{"type":"number","minimum":-90,"maximum":90},"longitude":{"type":"number","minimum":-180,"maximum":180},"accuracy_m":{"type":"number","minimum":0,"maximum":10000},"source":{"type":"string","enum":["gps","network","fused","manual"]},"captured_at":{"type":["string","null"],"format":"date-time"}},"additionalProperties":false},"outcome":{"type":["string","null"],"enum":["productive","not_productive","order_taken","follow_up","closed","no_contact",null]},"notes":{"type":["string","null"],"maxLength":4000}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartreward.points.issue',1,
 'Issue eligible points through the SmartReward ledger application service.',
 'smartreward:earn:issue',
 '{"type":"object","required":["program_id","rule_id","participant_user_id","source_type","source_id","idempotency_key","reason"],"properties":{"program_id":{"type":"string","format":"uuid"},"rule_id":{"type":"string","format":"uuid"},"participant_user_id":{"type":"string","format":"uuid"},"source_type":{"type":"string","enum":["order","visit","target","manual"]},"source_id":{"type":"string","format":"uuid"},"idempotency_key":{"type":"string","minLength":8,"maxLength":180},"reason":{"type":"string","minLength":3,"maxLength":1000},"metric_value":{"type":"number","minimum":0}},"additionalProperties":false}',
 '{"type":"object"}',true),
('smartreward.redemption.fulfill',1,
 'Fulfil an approved reward redemption through the SmartReward application service.',
 'smartreward:redemption:fulfill',
 '{"type":"object","required":["redemption_id","fulfillment"],"properties":{"redemption_id":{"type":"string","format":"uuid"},"fulfillment":{"type":"object","required":["fulfillment_reference"],"properties":{"fulfillment_reference":{"type":"string","minLength":2,"maxLength":180},"reason":{"type":["string","null"],"maxLength":1000}},"additionalProperties":false}},"additionalProperties":false}',
 '{"type":"object"}',true)
on conflict(action_key) do update set
  version=excluded.version,
  description=excluded.description,
  required_permission=excluded.required_permission,
  input_schema=excluded.input_schema,
  output_schema=excluded.output_schema,
  enabled=excluded.enabled,
  updated_at=now();

commit;
