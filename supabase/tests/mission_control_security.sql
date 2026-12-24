-- Run ONLY on a dedicated disposable/test Supabase database after migration.
-- All fixture identities, tokens, grants and data are synthetic and rolled back.
begin;
insert into auth.users(id,email) values
 ('11111111-0000-4000-8000-000000000001','mc-fixture-user-a@example.invalid'),
 ('22222222-0000-4000-8000-000000000002','mc-fixture-user-b@example.invalid');
-- Fixtures are members when the accounts migration is installed.
do $$ begin if to_regclass('mc_private.members') is not null then
  execute 'insert into mc_private.members(owner) select id from auth.users where email like ''mc-fixture-user-%'' on conflict do nothing'; end if; end $$;
insert into mc_private.gateway_keys(digest) values(extensions.digest(convert_to(repeat('g',43),'UTF8'),'sha256'));
insert into mc_private.oauth_clients(client_id,platform,resource_uri) values
 ('fixture-chat','chatgpt','https://fixture.example.invalid/mcp'),
 ('fixture-claude','claude','https://fixture.example.invalid/mcp');

-- API roles have no direct data or hook privilege.
do $$ begin
  if has_schema_privilege('anon','mc_private','USAGE') or has_schema_privilege('authenticated','mc_private','USAGE')
    or has_table_privilege('authenticated','mc_private.events','SELECT')
    or has_table_privilege('anon','mc_private.reader_tokens','SELECT')
    or has_function_privilege('anon','public.mc_append(text,jsonb)','EXECUTE')
    or has_function_privilege('authenticated','public.mc_read(text,text,bigint,integer)','EXECUTE')
    or has_function_privilege('authenticated','public.mc_access_token_hook(jsonb)','EXECUTE') then
    raise exception 'Unexpected direct grant'; end if;
  if (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace
      where n.nspname='mc_private' and c.relkind='r' and c.relrowsecurity) < 6 then
    raise exception 'RLS missing'; end if;
end $$;

set local role supabase_auth_admin;
do $$ declare r jsonb; begin
  r := public.mc_access_token_hook('{"authentication_method":"oauth_provider/authorization_code","client_id":"fixture-chat","claims":{"aud":"authenticated","mc_first_party":true}}');
  if r#>>'{claims,mc_resource}' is distinct from 'https://fixture.example.invalid/mcp'
    or r#>>'{claims,client_id}' is distinct from 'fixture-chat'
    or r#>>'{claims,aud}' is distinct from 'authenticated'
    or r#>'{claims,mc_first_party}' is not null then raise exception 'Invalid OAuth claims'; end if;
  r := public.mc_access_token_hook('{"authentication_method":"oauth_provider/authorization_code","client_id":"unapproved","claims":{"mc_resource":"injected","mc_first_party":true}}');
  if r#>'{claims,mc_resource}' is not null or r#>'{claims,mc_first_party}' is not null then raise exception 'Unknown OAuth elevation'; end if;
  r := public.mc_access_token_hook('{"authentication_method":"token_refresh","claims":{"mc_first_party":true}}');
  if r#>'{claims,mc_first_party}' is not null then raise exception 'Refresh without client elevated'; end if;
  r := public.mc_access_token_hook('{"authentication_method":"password","claims":{}}');
  if r#>'{claims,mc_first_party}' is distinct from 'true'::jsonb then raise exception 'First party binding failed'; end if;
end $$;
reset role;

-- Exercise append as authenticated OAuth owner A; own tenant is derived from JWT, never input.
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","client_id":"fixture-chat","mc_resource":"https://fixture.example.invalid/mcp"}',true);
do $$ declare e jsonb := '{"event_id":"e1","platform":"chatgpt","office":{"project":"demo","session":"chatgpt-test","agents":[{"id":"co","name":"Coordinator","status":"working","activity":"Synthetic fixture"}]}}'; r jsonb; begin
  r := public.mc_append(repeat('g',43),e);
  if r->>'seq' is distinct from '1' or r->>'duplicate' is distinct from 'false' then raise exception 'First append invalid'; end if;
  r := public.mc_append(repeat('g',43),e);
  if r->>'seq' is distinct from '1' or r->>'duplicate' is distinct from 'true' then raise exception 'Duplicate changed cursor'; end if;
  begin perform public.mc_append(repeat('g',43),jsonb_set(e,'{office,project}','"changed"')); raise exception 'Expected conflict'; exception when unique_violation then null; end;
  begin perform public.mc_append(repeat('x',43),e); raise exception 'Gateway bypass'; exception when insufficient_privilege then null; end;
  begin perform public.mc_append(repeat('g',43),e||'{"platform":"claude"}'::jsonb); raise exception 'Platform spoof'; exception when insufficient_privilege then null; end;
  begin perform public.mc_append(repeat('g',43),e||'{"tenant_id":"victim"}'::jsonb); raise exception 'Tenant selector accepted'; exception when sqlstate '22023' then null; end;
  begin perform public.mc_append(repeat('g',43),jsonb_set(e,'{office,agents,0,parent}','"co"',true)); raise exception 'Hierarchy cycle accepted'; exception when sqlstate '22023' then null; end;
  begin perform public.mc_issue_reader(repeat('g',43)); raise exception 'OAuth writer acquired read token'; exception when insufficient_privilege then null; end;
  r := public.mc_append(repeat('g',43),jsonb_set(e,'{event_id}','"e2"'));
  if r->>'seq' is distinct from '2' then raise exception 'Sequence gap'; end if;
end $$;
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","client_id":"fixture-chat","mc_resource":"https://wrong.example.invalid/mcp"}',true);
do $$ begin
  begin perform public.mc_append(repeat('g',43),'{"platform":"chatgpt"}'); raise exception 'Wrong resource accepted'; exception when insufficient_privilege then null; end;
end $$;
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","client_id":"not-approved","mc_resource":"https://fixture.example.invalid/mcp"}',true);
do $$ begin
  begin perform public.mc_append(repeat('g',43),'{"platform":"chatgpt"}'); raise exception 'Unapproved client accepted'; exception when insufficient_privilege then null; end;
end $$;

-- A starts an explicitly first-party session. B creates its own reader and cannot revoke A's token.
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","mc_first_party":true}',true);
do $$ declare a jsonb; begin
  a := public.mc_issue_reader(repeat('g',43));
  if a->>'reader_token' !~ '^mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}$' or a->>'tenant_id' <> '11111111000040008000000000000001' then raise exception 'Token format'; end if;
  perform set_config('mc.fixture.a',a->>'reader_token',true);
  perform set_config('mc.fixture.aid',a->>'token_id',true);
  begin perform public.mc_append(repeat('g',43),'{"platform":"chatgpt"}'); raise exception 'First-party session spoofed writer'; exception when insufficient_privilege then null; end;
end $$;
select set_config('request.jwt.claims','{"sub":"22222222-0000-4000-8000-000000000002","role":"authenticated","mc_first_party":true}',true);
do $$ declare b jsonb; begin
  b := public.mc_issue_reader(repeat('g',43));
  perform set_config('mc.fixture.b',b->>'reader_token',true);
  if public.mc_revoke_reader(repeat('g',43),current_setting('mc.fixture.aid')) then raise exception 'Cross-tenant revocation'; end if;
end $$;

-- Reader A can read page/cursor, B cannot read A's stream. Wrong secret and gateway fail closed.
reset role;
set local role anon;
select set_config('request.jwt.claims','{"role":"anon"}',true);
do $$ declare r jsonb; begin
  r := public.mc_read(repeat('g',43),current_setting('mc.fixture.a'),0,1);
  if r->>'next_after' is distinct from '1' or r#>>'{events,0,event_id}' is distinct from 'e1' then raise exception 'Page one failed'; end if;
  r := public.mc_read(repeat('g',43),current_setting('mc.fixture.a'),1,100);
  if r->>'next_after' is distinct from '2' or r#>>'{events,0,seq}' is distinct from '2' then raise exception 'Page two failed'; end if;
  r := public.mc_read(repeat('g',43),current_setting('mc.fixture.b'),0,100);
  if r->>'next_after' is distinct from '0' or r->'events' is distinct from '[]'::jsonb then raise exception 'Cross-tenant leak'; end if;
  begin perform public.mc_read(repeat('g',43),current_setting('mc.fixture.b'),2,100); raise exception 'Foreign cursor accepted'; exception when sqlstate '22023' then null; end;
  begin perform public.mc_read(repeat('x',43),current_setting('mc.fixture.a'),0,1); raise exception 'Gateway bypass'; exception when insufficient_privilege then null; end;
  begin perform public.mc_read(repeat('g',43),'mc1.'||repeat('0',24)||'.'||repeat('x',43),0,1); raise exception 'Fake reader accepted'; exception when insufficient_privilege then null; end;
end $$;

-- Verify ownership RLS itself also denies other users if future accidental grants are added.
reset role;
grant usage on schema mc_private to authenticated;
grant select on mc_private.events to authenticated;
set local role authenticated;
select set_config('request.jwt.claims','{"sub":"22222222-0000-4000-8000-000000000002","role":"authenticated","mc_first_party":true}',true);
do $$ begin if (select count(*) from mc_private.events) <> 0 then raise exception 'RLS cross-tenant read'; end if; end $$;
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","client_id":"fixture-chat","mc_resource":"https://fixture.example.invalid/mcp"}',true);
do $$ begin if (select count(*) from mc_private.events) <> 0 then raise exception 'RLS OAuth read despite write-only permission'; end if; end $$;
select set_config('request.jwt.claims','{"sub":"11111111-0000-4000-8000-000000000001","role":"authenticated","mc_first_party":true}',true);
do $$ begin
  if (select count(*) from mc_private.events) <> 2 then raise exception 'RLS own read'; end if;
  if not public.mc_revoke_reader(repeat('g',43),current_setting('mc.fixture.aid')) then raise exception 'Own revoke failed'; end if;
  for i in 1..4 loop perform public.mc_issue_reader(repeat('g',43)); end loop;
  begin perform public.mc_issue_reader(repeat('g',43)); raise exception 'Rate limit bypass'; exception when sqlstate '57014' then null; end;
end $$;
reset role;
set local role anon;
do $$ begin
  begin perform public.mc_read(repeat('g',43),current_setting('mc.fixture.a'),0,1); raise exception 'Revoked token still works'; exception when insufficient_privilege then null; end;
end $$;
reset role;
rollback;
