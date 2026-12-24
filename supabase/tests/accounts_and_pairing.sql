-- Run ONLY on a disposable database after both migrations. Synthetic data, rolled back.
begin;
insert into auth.users(id,email) values
 ('aaaaaaaa-0000-4000-8000-000000000001','admin@example.invalid'),('bbbbbbbb-0000-4000-8000-000000000002','b@example.invalid'),
 ('cccccccc-0000-4000-8000-000000000003','c@example.invalid');
insert into mc_private.members(owner,role) values('aaaaaaaa-0000-4000-8000-000000000001','admin') on conflict do nothing;
insert into mc_private.gateway_keys(digest) values(extensions.digest(convert_to(repeat('g',43),'UTF8'),'sha256'));
insert into mc_private.oauth_clients(client_id,platform,resource_uri) values('fixture-claude','claude','https://fixture.example.invalid/mcp');
create temp table kv(k text primary key,v text); grant all on kv to anon,authenticated;
create function pg_temp.be(u text,first_party boolean) returns void language sql as $$
 select set_config('request.jwt.claims',(jsonb_build_object('sub',u,'role','authenticated')||case when first_party then '{"mc_first_party":true}'::jsonb
  else '{"client_id":"fixture-claude","mc_resource":"https://fixture.example.invalid/mcp"}'::jsonb end)::text,true) $$;
create function pg_temp.ev(i text) returns jsonb language sql as $$
 select jsonb_build_object('event_id',i,'platform','claude','office','{"project":"p","session":"claude-s","agents":[{"id":"a","name":"A","status":"working","activity":"x"}]}'::jsonb) $$;
do $$ begin
 if exists (select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='mc_private' and c.relkind='r' and not c.relrowsecurity) then raise exception 'RLS missing'; end if;
 if has_function_privilege('anon','public.mc_admin(text,text,jsonb)','EXECUTE') or has_function_privilege('anon','public.mc_join(text,text)','EXECUTE')
  or has_function_privilege('authenticated','public.mc_pair_exchange(text,text,text)','EXECUTE') or has_table_privilege('authenticated','mc_private.invites','SELECT')
  or has_function_privilege('authenticated','mc_private.erase(uuid)','EXECUTE') then raise exception 'Unexpected grant'; end if;
end $$;
set local role authenticated;
-- Outsider: signed in, but nothing works without an invite.
select pg_temp.be('bbbbbbbb-0000-4000-8000-000000000002',true);
do $$ declare r jsonb; g text := repeat('g',43); begin
 r := public.mc_profile(g); if r<>'{"member":false,"admin":false}'::jsonb then raise exception 'profile %',r; end if;
 begin perform public.mc_issue_reader(g); raise exception 'outsider reader'; exception when insufficient_privilege then null; end;
 begin perform public.mc_pair(g,repeat('a',64)); raise exception 'outsider pair'; exception when insufficient_privilege then null; end;
 begin perform public.mc_admin(g,'list'); raise exception 'outsider admin'; exception when insufficient_privilege then null; end;
 r := public.mc_join(g,repeat('x',32)); if r->>'member'<>'false' then raise exception 'bad invite accepted'; end if;
end $$;
select pg_temp.be('bbbbbbbb-0000-4000-8000-000000000002',false);
do $$ begin begin perform public.mc_append(repeat('g',43),pg_temp.ev('x1')); raise exception 'outsider append'; exception when insufficient_privilege then null; end; end $$;
-- Admin invites one person.
select pg_temp.be('aaaaaaaa-0000-4000-8000-000000000001',true);
do $$ declare r jsonb; begin
 r := public.mc_admin(repeat('g',43),'invite','{"days":7,"uses":1}'); insert into kv values('invite',r->>'invite');
 if r->>'invite' !~ '^[A-Za-z0-9_-]{32}$' then raise exception 'invite format'; end if;
 begin perform public.mc_admin(repeat('g',43),'invite','{"days":"x","uses":1}'); raise exception 'bad args'; exception when sqlstate '22023' then null; end;
 begin perform public.mc_leave(repeat('g',43)); raise exception 'admin left'; exception when sqlstate '22023' then null; end;
end $$;
select pg_temp.be('bbbbbbbb-0000-4000-8000-000000000002',true);
do $$ declare r jsonb; g text := repeat('g',43); v text := repeat('v',43); begin
 r := public.mc_join(g,(select v2.v from kv v2 where k='invite')); if r->>'member'<>'true' then raise exception 'join'; end if;
 begin perform public.mc_admin(g,'list'); raise exception 'member is admin'; exception when insufficient_privilege then null; end;
 r := public.mc_pair(g,encode(extensions.digest(convert_to(v,'UTF8'),'sha256'),'hex')); insert into kv values('code',r->>'code');
end $$;
-- Single-use invite.
select pg_temp.be('cccccccc-0000-4000-8000-000000000003',true);
do $$ begin if public.mc_join(repeat('g',43),(select v from kv where k='invite'))->>'member'<>'false' then raise exception 'invite reused'; end if; end $$;
-- Pairing: needs the right verifier, works once.
set local role anon; select set_config('request.jwt.claims','{"role":"anon"}',true);
do $$ declare r jsonb; g text := repeat('g',43); c text := (select v from kv where k='code'); begin
 begin perform public.mc_pair_exchange(g,c,repeat('w',43)); raise exception 'wrong verifier'; exception when insufficient_privilege then null; end;
 r := public.mc_pair_exchange(g,c,repeat('v',43)); insert into kv values('token',r->>'reader_token');
 begin perform public.mc_pair_exchange(g,c,repeat('v',43)); raise exception 'code reused'; exception when insufficient_privilege then null; end;
 r := public.mc_read(g,(select v from kv where k='token'),0,100); if r->>'next_after'<>'0' or r ? 'starts_after' then raise exception 'empty read %',r; end if;
end $$;
-- Retention keeps sequence numbers and announces the gap.
set local role authenticated; select pg_temp.be('bbbbbbbb-0000-4000-8000-000000000002',false);
do $$ begin for i in 1..5 loop perform public.mc_append(repeat('g',43),pg_temp.ev('e'||i)); end loop; end $$;
reset role;
update mc_private.events set created_at=now()-interval '31 days' where owner='bbbbbbbb-0000-4000-8000-000000000002' and seq<=3;
update mc_private.reader_tokens set expires_at=now()+interval '5 days';
set local role authenticated;
do $$ begin perform public.mc_append(repeat('g',43),pg_temp.ev('e6')); end $$;
set local role anon;
do $$ declare r jsonb; g text := repeat('g',43); t text := (select v from kv where k='token'); begin
 r := public.mc_read(g,t,0,100);
 if r->>'starts_after'<>'3' or r#>>'{events,0,seq}'<>'4' or r->>'next_after'<>'6' then raise exception 'gap %',r; end if;
 r := public.mc_read(g,t,4,100); if r ? 'starts_after' or jsonb_array_length(r->'events')<>2 then raise exception 'contiguous %',r; end if;
end $$;
reset role;
do $$ declare b bigint; begin
 select bytes_used into b from mc_private.tenant_state where owner='bbbbbbbb-0000-4000-8000-000000000002';
 if b<>(select sum(octet_length(payload::text)) from mc_private.events where owner='bbbbbbbb-0000-4000-8000-000000000002') then raise exception 'bytes'; end if;
 if (select min(expires_at) from mc_private.reader_tokens) < now()+interval '89 days' then raise exception 'renewal'; end if;
end $$;
-- Reading also applies the 30-day limit; only the newest record may stay.
update mc_private.events set created_at=now()-interval '31 days' where owner='bbbbbbbb-0000-4000-8000-000000000002';
set local role anon;
do $$ declare r jsonb; begin r := public.mc_read(repeat('g',43),(select v from kv where k='token'),0,100);
 if r->>'starts_after'<>'5' or jsonb_array_length(r->'events')<>1 then raise exception 'read prune %',r; end if; end $$;
reset role;
-- Size and count limits.
insert into mc_private.events(owner,seq,event_id,payload) select 'bbbbbbbb-0000-4000-8000-000000000002',s,'b'||s,jsonb_build_object('event_id','b'||s,'pad',repeat('z',20000)) from generate_series(7,2106) s;
update mc_private.tenant_state set highest_seq=2106,bytes_used=(select sum(octet_length(payload::text)) from mc_private.events where owner='bbbbbbbb-0000-4000-8000-000000000002') where owner='bbbbbbbb-0000-4000-8000-000000000002';
do $$ begin perform mc_private.prune('bbbbbbbb-0000-4000-8000-000000000002');
 if (select sum(octet_length(payload::text)) from mc_private.events)>20971520 or (select max(seq) from mc_private.events)<>2106
  or (select bytes_used from mc_private.tenant_state)<>(select sum(octet_length(payload::text)) from mc_private.events) then raise exception 'size prune'; end if; end $$;
-- Logout, removal and erasure.
set local role anon;
do $$ declare g text := repeat('g',43); t text := (select v from kv where k='token'); begin
 if not public.mc_reader_logout(g,t) then raise exception 'logout'; end if;
 begin perform public.mc_read(g,t,0,1); raise exception 'read after logout'; exception when insufficient_privilege then null; end; end $$;
set local role authenticated; select pg_temp.be('aaaaaaaa-0000-4000-8000-000000000001',true);
do $$ declare r jsonb; begin
 r := public.mc_admin(repeat('g',43),'list'); if r::text not like '%b@example.invalid%' then raise exception 'list'; end if;
 perform public.mc_admin(repeat('g',43),'remove_member','{"id":"bbbbbbbb-0000-4000-8000-000000000002"}'); end $$;
reset role;
do $$ begin if exists (select 1 from mc_private.events) or exists (select 1 from mc_private.members where owner='bbbbbbbb-0000-4000-8000-000000000002') then raise exception 'erase'; end if; end $$;
rollback;
