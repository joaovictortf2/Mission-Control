-- Mission Control 2.0 cloud preview. New private schema, no existing project data.
-- OAuth JWT validation is delegated to Supabase/PostgREST; no service-role key needed.
begin;
create schema if not exists extensions;
create extension if not exists pgcrypto with schema extensions;
create schema mc_private;
revoke all on schema mc_private from public, anon, authenticated;

create table mc_private.gateway_keys (
  digest bytea primary key check (octet_length(digest) = 32),
  active boolean not null default true
);
create table mc_private.oauth_clients (
  client_id text primary key check (char_length(client_id) between 1 and 250),
  platform text not null check (platform in ('chatgpt', 'claude')),
  resource_uri text not null check (resource_uri ~ '^https://[A-Za-z0-9.-]+(/[^?#[:space:]]+)?$' and length(resource_uri) <= 253),
  active boolean not null default true
);
create table mc_private.tenant_state (
  owner uuid primary key references auth.users(id) on delete cascade,
  highest_seq bigint not null default 0 check (highest_seq between 0 and 10000),
  bytes_used bigint not null default 0 check (bytes_used between 0 and 104857600)
);
create table mc_private.events (
  owner uuid not null references mc_private.tenant_state(owner) on delete cascade,
  seq bigint not null check (seq between 1 and 10000),
  event_id text not null check (event_id ~ '^[A-Za-z0-9_.:-]{1,100}$'),
  payload jsonb not null check (jsonb_typeof(payload) = 'object' and payload->>'event_id' = event_id),
  created_at timestamptz not null default now(),
  primary key (owner, seq),
  unique (owner, event_id)
);
create table mc_private.reader_tokens (
  token_id text primary key check (token_id ~ '^[0-9a-f]{24}$'),
  owner uuid not null references auth.users(id) on delete cascade,
  digest bytea not null unique check (octet_length(digest) = 32),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '90 days'),
  revoked_at timestamptz
);
create index mc_reader_owner on mc_private.reader_tokens(owner);
create table mc_private.rate_windows (
  owner uuid not null references auth.users(id) on delete cascade,
  action text not null check (action in ('append','read','issue','revoke')),
  window_start timestamptz not null,
  hits integer not null check (hits > 0),
  primary key(owner, action)
);

-- No direct data API grants. RLS is a second barrier if grants are ever changed.
-- The SECURITY DEFINER RPCs below use explicit tenant predicates since their owner
-- bypasses RLS; they never accept a caller-selected tenant.
alter table mc_private.gateway_keys enable row level security;
alter table mc_private.oauth_clients enable row level security;
alter table mc_private.tenant_state enable row level security;
alter table mc_private.events enable row level security;
alter table mc_private.reader_tokens enable row level security;
alter table mc_private.rate_windows enable row level security;
create policy mc_tenant_own on mc_private.tenant_state for select to authenticated
  using ((select auth.uid()) = owner and (select auth.jwt()->>'client_id') is null and (select auth.jwt()->'mc_first_party')='true'::jsonb);
create policy mc_events_own on mc_private.events for select to authenticated
  using ((select auth.uid()) = owner and (select auth.jwt()->>'client_id') is null and (select auth.jwt()->'mc_first_party')='true'::jsonb);
-- No direct credential/rate/gateway/client policies: default-deny.
revoke all on all tables in schema mc_private from public, anon, authenticated;

-- Only the Auth service may read the allowlist when minting access tokens. No elevated definer here.
create policy mc_clients_auth_hook on mc_private.oauth_clients for select to supabase_auth_admin using (active);
grant usage on schema mc_private to supabase_auth_admin;
grant select(client_id,platform,resource_uri,active) on mc_private.oauth_clients to supabase_auth_admin;
create function public.mc_access_token_hook(event jsonb) returns jsonb
language plpgsql stable set search_path = '' as $$
declare claims jsonb := event->'claims'; cid text; uri text;
begin
  if jsonb_typeof(claims) is distinct from 'object' then raise exception 'Invalid auth hook claims'; end if;
  if event->>'client_id' is not null and claims->>'client_id' is not null
     and event->>'client_id' <> claims->>'client_id' then raise exception 'Invalid auth hook client'; end if;
  cid := coalesce(event->>'client_id', claims->>'client_id');
  -- Never trust user-editable metadata for custom access control claims.
  claims := claims - array['mc_resource','mc_first_party'];
  if cid is not null then
    claims := claims || jsonb_build_object('client_id',cid);
    select resource_uri into uri from mc_private.oauth_clients where client_id=cid and active;
    if found then claims := claims || jsonb_build_object('mc_resource',uri); end if;
  -- Fresh direct sign-in only. Refresh lacking client_id is never elevated.
  elsif event->>'authentication_method' in ('oauth','password','otp','totp','magiclink','sso/saml') then
    claims := claims || jsonb_build_object('mc_first_party',true);
  end if;
  return jsonb_set(event,'{claims}',claims);
end;
$$;
revoke all on function public.mc_access_token_hook(jsonb) from public,anon,authenticated;
grant usage on schema public to supabase_auth_admin;
grant execute on function public.mc_access_token_hook(jsonb) to supabase_auth_admin;

create function mc_private.require_gateway(p_gateway text) returns void
language plpgsql stable security definer set search_path = '' as $$
begin
  if p_gateway is null or p_gateway !~ '^[A-Za-z0-9_-]{43}$' or not exists (
    select 1 from mc_private.gateway_keys where active and digest = extensions.digest(convert_to(p_gateway, 'UTF8'), 'sha256')
  ) then raise exception 'Unauthorized' using errcode = '42501'; end if;
end;
$$;

create function mc_private.require_user(p_first_party boolean, p_platform text default null) returns uuid
language plpgsql stable security definer set search_path = '' as $$
declare u uuid := auth.uid(); claims jsonb := auth.jwt(); cid text := claims->>'client_id';
begin
  if u is null or claims->>'role' is distinct from 'authenticated' or claims->>'is_anonymous' = 'true' then
    raise exception 'Unauthorized' using errcode = '42501';
  end if;
  if p_first_party then
    if cid is not null or claims->'mc_first_party' is distinct from 'true'::jsonb then
      raise exception 'Unauthorized' using errcode = '42501'; end if;
  elsif cid is null or p_platform is null or not exists (
    select 1 from mc_private.oauth_clients c where c.client_id = cid and c.platform = p_platform and c.active and c.resource_uri = claims->>'mc_resource'
  ) then raise exception 'Unauthorized' using errcode = '42501'; end if;
  return u;
end;
$$;

create function mc_private.consume(p_owner uuid, p_action text, p_cap integer) returns void
language plpgsql security definer set search_path = '' as $$
declare w timestamptz := date_trunc('minute', statement_timestamp()); n integer;
begin
  insert into mc_private.rate_windows as r(owner,action,window_start,hits) values(p_owner,p_action,w,1)
  on conflict(owner,action) do update set
    window_start = greatest(r.window_start, excluded.window_start),
    hits = case when r.window_start < excluded.window_start then 1 else r.hits + 1 end
  returning hits into n;
  if n > p_cap then raise exception 'Rate limit exceeded' using errcode = '57014'; end if;
end;
$$;

create function mc_private.valid_id(v jsonb) returns boolean
language sql immutable set search_path = '' as $$
  select coalesce(jsonb_typeof(v) = 'string' and (v #>> '{}') ~ '^[A-Za-z0-9_.:-]{1,100}$', false)
$$;
create function mc_private.valid_text(v jsonb, n integer, empty_ok boolean default false) returns boolean
language sql immutable set search_path = '' as $$
  select coalesce(jsonb_typeof(v) = 'string' and char_length(v #>> '{}') <= n
    and (v #>> '{}') !~ '[[:cntrl:]]' and (empty_ok or btrim(v #>> '{}') <> ''), false)
$$;
create function mc_private.valid_keys(v jsonb, required text[], allowed text[]) returns boolean
language sql immutable set search_path = '' as $$
  select case when jsonb_typeof(v) = 'object' then v ?& required and (v - allowed) = '{}'::jsonb else false end
$$;

create function mc_private.validate_event(v jsonb) returns void
language plpgsql immutable set search_path = '' as $$
declare o jsonb; a jsonb; t jsonb; platform text; node text; parent text; owner_id text;
  parents jsonb := '{}'::jsonb; visited text[]; task_ids text[] := array[]::text[];
begin
  if not mc_private.valid_keys(v,array['event_id','platform','office'],array['event_id','platform','office'])
     or not mc_private.valid_id(v->'event_id') or octet_length(v::text)>262144
     or not mc_private.valid_text(v->'platform',7) or v->>'platform' not in ('chatgpt','claude') then
    raise exception 'Invalid metadata' using errcode = '22023';
  end if;
  platform := v->>'platform'; o := v->'office';
  if not mc_private.valid_keys(o,array['project','session','agents'],array['project','session','agents','conversation_title','tasks'])
     or not mc_private.valid_id(o->'project') or not mc_private.valid_id(o->'session')
     or (left(o->>'session',length(platform)+1) <> (platform||'-') and left(o->>'session',6) <> 'cloud-')
     or (o ? 'conversation_title' and not mc_private.valid_text(o->'conversation_title',160,true))
     or jsonb_typeof(o->'agents') is distinct from 'array'
     or (o ? 'tasks' and jsonb_typeof(o->'tasks') is distinct from 'array') then
    raise exception 'Invalid metadata' using errcode = '22023';
  end if;
  if jsonb_array_length(o->'agents') not between 1 and 80 or coalesce(jsonb_array_length(o->'tasks'),0)>300 then
    raise exception 'Invalid snapshot size' using errcode = '22023';
  end if;
  for a in select value from jsonb_array_elements(o->'agents') loop
    if not mc_private.valid_keys(a,array['id','name','status','activity'],array['id','name','status','activity','parent'])
       or not mc_private.valid_id(a->'id') or not mc_private.valid_text(a->'name',100)
       or not mc_private.valid_text(a->'activity',240)
       or not mc_private.valid_text(a->'status',10) or a->>'status' not in ('working','idle','done','blocked','stopped','unknown')
       or (a ? 'parent' and not (a->'parent' = '""'::jsonb or mc_private.valid_id(a->'parent')))
       or parents ? (a->>'id') then raise exception 'Invalid agent' using errcode = '22023'; end if;
    parents := parents || jsonb_build_object(a->>'id',coalesce(a->>'parent',''));
  end loop;
  for node in select jsonb_object_keys(parents) loop
    visited := array[]::text[]; parent := node;
    while parent <> '' loop
      if parent = any(visited) or not parents ? parent then
        raise exception 'Invalid agent hierarchy' using errcode = '22023';
      end if;
      visited := array_append(visited,parent); parent := parents->>parent;
    end loop;
  end loop;
  for t in select value from jsonb_array_elements(coalesce(o->'tasks','[]'::jsonb)) loop
    owner_id := coalesce(t->>'agent','');
    if not mc_private.valid_keys(t,array['id','title','status'],array['id','title','status','agent'])
       or not mc_private.valid_id(t->'id') or not mc_private.valid_text(t->'title',240)
       or not mc_private.valid_text(t->'status',10) or t->>'status' not in ('todo','working','done','blocked')
       or (t ? 'agent' and not (t->'agent' = '""'::jsonb or (mc_private.valid_id(t->'agent') and parents ? owner_id)))
       or t->>'id' = any(task_ids) then raise exception 'Invalid task' using errcode = '22023'; end if;
    task_ids := array_append(task_ids,t->>'id');
  end loop;
end;
$$;

create function public.mc_append(p_gateway text,p_event jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; s mc_private.tenant_state%rowtype; e mc_private.events%rowtype; size_bytes integer; n bigint;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(false,p_event->>'platform');
  perform mc_private.consume(u,'append',120);
  perform mc_private.validate_event(p_event);
  size_bytes := octet_length(p_event::text);
  insert into mc_private.tenant_state(owner) values(u) on conflict do nothing;
  select * into strict s from mc_private.tenant_state where owner = u for update;
  select * into e from mc_private.events where owner = u and event_id = p_event->>'event_id';
  if found then
    if e.payload <> p_event then raise exception 'Event identifier conflict' using errcode = '23505'; end if;
    return jsonb_build_object('ok',true,'event_id',e.event_id,'seq',e.seq,'duplicate',true);
  end if;
  if s.highest_seq >= 10000 or s.bytes_used+size_bytes > 104857600 then
    raise exception 'Tenant storage limit reached' using errcode = '54000';
  end if;
  n := s.highest_seq + 1;
  insert into mc_private.events(owner,seq,event_id,payload) values(u,n,p_event->>'event_id',p_event);
  update mc_private.tenant_state set highest_seq=n,bytes_used=bytes_used+size_bytes where owner=u;
  return jsonb_build_object('ok',true,'event_id',p_event->>'event_id','seq',n,'duplicate',false);
end;
$$;

create function public.mc_issue_reader(p_gateway text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; tid text; token text;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.consume(u,'issue',5);
  -- consume() serializes issuance for this owner. Prune expired/revoked rows to bound storage.
  delete from mc_private.reader_tokens where owner=u and (revoked_at is not null or expires_at<=now());
  if (select count(*) from mc_private.reader_tokens where owner=u) >= 10 then
    raise exception 'Active reader token limit reached' using errcode = '54000';
  end if;
  tid := encode(extensions.gen_random_bytes(12),'hex');
  token := 'mc1.'||tid||'.'||rtrim(translate(encode(extensions.gen_random_bytes(32),'base64'),'+/','-_'),'=');
  insert into mc_private.reader_tokens(token_id,owner,digest) values(tid,u,extensions.digest(convert_to(token,'UTF8'),'sha256'));
  return jsonb_build_object('reader_token',token,'tenant_id',replace(u::text,'-',''),'token_id',tid);
end;
$$;

create function public.mc_revoke_reader(p_gateway text,p_token_id text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare u uuid;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.consume(u,'revoke',20);
  if p_token_id is null or p_token_id !~ '^[0-9a-f]{24}$' then
    raise exception 'Invalid token ID' using errcode = '22023';
  end if;
  update mc_private.reader_tokens set revoked_at=now() where owner=u and token_id=p_token_id and revoked_at is null;
  return found;
end;
$$;

create function public.mc_read(p_gateway text,p_token text,p_after bigint,p_limit integer) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; hi bigint; cursor_seq bigint; result jsonb := '[]'::jsonb; r record; item jsonb; used integer := 128;
begin
  perform mc_private.require_gateway(p_gateway);
  if p_token is null or p_token !~ '^mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}$' then
    raise exception 'Unauthorized' using errcode = '42501';
  end if;
  select owner into u from mc_private.reader_tokens where token_id=split_part(p_token,'.',2)
    and digest=extensions.digest(convert_to(p_token,'UTF8'),'sha256') and revoked_at is null and expires_at>now() for share;
  if not found then raise exception 'Unauthorized' using errcode = '42501'; end if;
  perform mc_private.consume(u,'read',120);
  if p_after is null or p_after<0 or p_limit is null or p_limit not between 1 and 100 then
    raise exception 'Invalid cursor or limit' using errcode = '22023';
  end if;
  select coalesce((select highest_seq from mc_private.tenant_state where owner=u),0) into hi;
  if p_after>hi then raise exception 'Cursor does not belong to this stream' using errcode = '22023'; end if;
  cursor_seq := p_after;
  for r in select seq,payload from mc_private.events where owner=u and seq>p_after and seq<=hi order by seq limit p_limit loop
    item := r.payload || jsonb_build_object('seq',r.seq);
    used := used + octet_length(item::text)+2;
    exit when used>1000000;
    result := result || jsonb_build_array(item); cursor_seq := r.seq;
  end loop;
  return jsonb_build_object('tenant_id',replace(u::text,'-',''),'events',result,'next_after',cursor_seq);
end;
$$;

-- Explicit RPC grants. No API role can invoke private helpers or bypass gateway checks.
revoke execute on all functions in schema mc_private from public,anon,authenticated;
revoke all on function public.mc_append(text,jsonb),public.mc_issue_reader(text),public.mc_revoke_reader(text,text),public.mc_read(text,text,bigint,integer) from public,anon,authenticated;
grant execute on function public.mc_append(text,jsonb),public.mc_issue_reader(text),public.mc_revoke_reader(text,text) to authenticated;
grant execute on function public.mc_read(text,text,bigint,integer) to anon;
commit;
