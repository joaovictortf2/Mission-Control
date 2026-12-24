-- Mission Control 2.0.2: self-service accounts by invite, desktop pairing and retention.
-- Run once after 20261224000100. Existing events, tokens and keys are preserved.
begin;

create table mc_private.members (
  owner uuid primary key references auth.users(id) on delete cascade,
  role text not null default 'member' check (role in ('admin','member')),
  created_at timestamptz not null default now()
);
create table mc_private.invites (
  invite_id text primary key check (invite_id ~ '^[0-9a-f]{12}$'),
  digest bytea not null unique check (octet_length(digest) = 32),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  max_uses integer not null check (max_uses between 1 and 20),
  uses integer not null default 0 check (uses between 0 and max_uses),
  revoked_at timestamptz
);
-- One pending desktop per account; the code only works with the verifier kept by that desktop.
create table mc_private.pair_codes (
  owner uuid primary key references auth.users(id) on delete cascade,
  digest bytea not null unique check (octet_length(digest) = 32),
  challenge text not null check (challenge ~ '^[0-9a-f]{64}$'),
  expires_at timestamptz not null
);
alter table mc_private.members enable row level security;
alter table mc_private.invites enable row level security;
alter table mc_private.pair_codes enable row level security;
revoke all on mc_private.members,mc_private.invites,mc_private.pair_codes from public,anon,authenticated;

-- The operator who installed the first migration keeps access and manages invites.
insert into mc_private.members(owner,role) select id,'admin' from auth.users order by created_at,id limit 1;

-- Sequences are no longer a lifetime quota: old events are pruned, sequence numbers are never reused.
alter table mc_private.tenant_state drop constraint tenant_state_highest_seq_check,
  add constraint tenant_state_highest_seq_check check (highest_seq >= 0);
alter table mc_private.events drop constraint events_seq_check,
  add constraint events_seq_check check (seq >= 1);
alter table mc_private.rate_windows drop constraint rate_windows_action_check,
  add constraint rate_windows_action_check check (action in ('append','read','issue','revoke','join','pair','manage'));

create function mc_private.require_member(p_owner uuid,p_admin boolean default false) returns void
language plpgsql stable security definer set search_path = '' as $$
begin
  if not exists (select 1 from mc_private.members where owner=p_owner and (not p_admin or role='admin')) then
    raise exception 'Unauthorized' using errcode = '42501'; end if;
end;
$$;

-- Keeps the newest event, at most 2000 events, 30 days and 20 MB per account. Caller holds the tenant lock.
create function mc_private.prune(p_owner uuid) returns void
language plpgsql security definer set search_path = '' as $$
declare s mc_private.tenant_state%rowtype; cut bigint; freed bigint;
begin
  select * into strict s from mc_private.tenant_state where owner=p_owner for update;
  select greatest(s.highest_seq-2000,coalesce(max(seq),0)) into cut from mc_private.events
    where owner=p_owner and created_at < now()-interval '30 days';
  if s.bytes_used > 20971520 then
    select greatest(cut,coalesce(max(seq),0)) into cut from (
      select seq,sum(octet_length(payload::text)) over (order by seq desc) as total
      from mc_private.events where owner=p_owner) sized where total > 20971520;
  end if;
  cut := least(cut,s.highest_seq-1);
  if cut < 1 then return; end if;
  with gone as (delete from mc_private.events where owner=p_owner and seq<=cut returning octet_length(payload::text) as n)
    select coalesce(sum(n),0) into freed from gone;
  if freed > 0 then
    update mc_private.tenant_state set bytes_used=greatest(0,bytes_used-freed) where owner=p_owner; end if;
end;
$$;

create or replace function public.mc_append(p_gateway text,p_event jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; s mc_private.tenant_state%rowtype; e mc_private.events%rowtype; n bigint;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(false,p_event->>'platform');
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'append',120);
  perform mc_private.validate_event(p_event);
  insert into mc_private.tenant_state(owner) values(u) on conflict do nothing;
  select * into strict s from mc_private.tenant_state where owner = u for update;
  select * into e from mc_private.events where owner = u and event_id = p_event->>'event_id';
  if found then
    if e.payload <> p_event then raise exception 'Event identifier conflict' using errcode = '23505'; end if;
    return jsonb_build_object('ok',true,'event_id',e.event_id,'seq',e.seq,'duplicate',true);
  end if;
  n := s.highest_seq + 1;
  insert into mc_private.events(owner,seq,event_id,payload) values(u,n,p_event->>'event_id',p_event);
  update mc_private.tenant_state set highest_seq=n,bytes_used=bytes_used+octet_length(p_event::text) where owner=u;
  perform mc_private.prune(u);
  return jsonb_build_object('ok',true,'event_id',p_event->>'event_id','seq',n,'duplicate',false);
end;
$$;

create function mc_private.new_reader(p_owner uuid) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare tid text; token text;
begin
  tid := encode(extensions.gen_random_bytes(12),'hex');
  token := 'mc1.'||tid||'.'||rtrim(translate(encode(extensions.gen_random_bytes(32),'base64'),'+/','-_'),'=');
  insert into mc_private.reader_tokens(token_id,owner,digest) values(tid,p_owner,extensions.digest(convert_to(token,'UTF8'),'sha256'));
  return jsonb_build_object('reader_token',token,'tenant_id',replace(p_owner::text,'-',''),'token_id',tid);
end;
$$;

create or replace function public.mc_issue_reader(p_gateway text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'issue',5);
  delete from mc_private.reader_tokens where owner=u and (revoked_at is not null or expires_at<=now());
  if (select count(*) from mc_private.reader_tokens where owner=u) >= 10 then
    raise exception 'Active reader token limit reached' using errcode = '54000';
  end if;
  return mc_private.new_reader(u);
end;
$$;

create or replace function public.mc_read(p_gateway text,p_token text,p_after bigint,p_limit integer) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; tid text; until timestamptz; hi bigint; lo bigint; start_seq bigint; cursor_seq bigint;
  result jsonb := '[]'::jsonb; r record; item jsonb; used integer := 160; page jsonb;
begin
  perform mc_private.require_gateway(p_gateway);
  if p_token is null or p_token !~ '^mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}$' then
    raise exception 'Unauthorized' using errcode = '42501';
  end if;
  select owner,token_id,expires_at into u,tid,until from mc_private.reader_tokens where token_id=split_part(p_token,'.',2)
    and digest=extensions.digest(convert_to(p_token,'UTF8'),'sha256') and revoked_at is null and expires_at>now();
  if not found then raise exception 'Unauthorized' using errcode = '42501'; end if;
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'read',120);
  if p_after is null or p_after<0 or p_limit is null or p_limit not between 1 and 100 then
    raise exception 'Invalid cursor or limit' using errcode = '22023';
  end if;
  -- A computer in use stays connected; an abandoned credential still expires in 90 days.
  if until < now()+interval '60 days' then
    update mc_private.reader_tokens set expires_at=now()+interval '90 days' where token_id=tid and revoked_at is null; end if;
  select coalesce((select highest_seq from mc_private.tenant_state where owner=u),0) into hi;
  if p_after>hi then raise exception 'Cursor does not belong to this stream' using errcode = '22023'; end if;
  select min(seq) into lo from mc_private.events where owner=u;
  if lo<hi and exists (select 1 from mc_private.events where owner=u and seq=lo and created_at<now()-interval '30 days') then
    perform mc_private.prune(u); select min(seq) into lo from mc_private.events where owner=u; end if;
  start_seq := greatest(p_after,coalesce(lo-1,p_after)); cursor_seq := start_seq;
  for r in select seq,payload from mc_private.events where owner=u and seq>start_seq and seq<=hi order by seq limit p_limit loop
    item := r.payload || jsonb_build_object('seq',r.seq);
    used := used + octet_length(item::text)+2;
    exit when used>1000000;
    result := result || jsonb_build_array(item); cursor_seq := r.seq;
  end loop;
  page := jsonb_build_object('tenant_id',replace(u::text,'-',''),'events',result,'next_after',cursor_seq);
  -- Explicit, authenticated gap marker. Absent in the ordinary contiguous case.
  if start_seq > p_after then page := page || jsonb_build_object('starts_after',start_seq); end if;
  return page;
end;
$$;

create function public.mc_profile(p_gateway text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; found_role text;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  select role into found_role from mc_private.members where owner=u;
  return jsonb_build_object('member',found_role is not null,'admin',coalesce(found_role='admin',false));
end;
$$;

create function public.mc_join(p_gateway text,p_invite text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; i mc_private.invites%rowtype;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  if exists (select 1 from mc_private.members where owner=u) then return jsonb_build_object('member',true); end if;
  -- Refused attempts return instead of raising, so the attempt counter is kept.
  perform mc_private.consume(u,'join',5);
  if p_invite is null or p_invite !~ '^[A-Za-z0-9_-]{32}$' then
    return jsonb_build_object('member',false,'reason','invite'); end if;
  select * into i from mc_private.invites where digest=extensions.digest(convert_to(p_invite,'UTF8'),'sha256') for update;
  if not found or i.revoked_at is not null or i.expires_at<=now() or i.uses>=i.max_uses then
    return jsonb_build_object('member',false,'reason','invite'); end if;
  lock table mc_private.members in share row exclusive mode;
  if (select count(*) from mc_private.members) >= 20 then
    return jsonb_build_object('member',false,'reason','full'); end if;
  insert into mc_private.members(owner) values(u);
  update mc_private.invites set uses=uses+1 where invite_id=i.invite_id;
  return jsonb_build_object('member',true);
end;
$$;

create function public.mc_pair(p_gateway text,p_challenge text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; code text;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'pair',5);
  if p_challenge is null or p_challenge !~ '^[0-9a-f]{64}$' then
    raise exception 'Invalid challenge' using errcode = '22023'; end if;
  code := rtrim(translate(encode(extensions.gen_random_bytes(32),'base64'),'+/','-_'),'=');
  insert into mc_private.pair_codes(owner,digest,challenge,expires_at)
    values(u,extensions.digest(convert_to(code,'UTF8'),'sha256'),p_challenge,now()+interval '2 minutes')
  on conflict(owner) do update set digest=excluded.digest,challenge=excluded.challenge,expires_at=excluded.expires_at;
  return jsonb_build_object('code',code);
end;
$$;

create function public.mc_pair_exchange(p_gateway text,p_code text,p_verifier text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare p mc_private.pair_codes%rowtype;
begin
  perform mc_private.require_gateway(p_gateway);
  if p_code is null or p_code !~ '^[A-Za-z0-9_-]{43}$' or p_verifier is null or p_verifier !~ '^[A-Za-z0-9_-]{43}$' then
    raise exception 'Unauthorized' using errcode = '42501'; end if;
  delete from mc_private.pair_codes where digest=extensions.digest(convert_to(p_code,'UTF8'),'sha256')
    and challenge=encode(extensions.digest(convert_to(p_verifier,'UTF8'),'sha256'),'hex') and expires_at>now() returning * into p;
  if not found then raise exception 'Unauthorized' using errcode = '42501'; end if;
  perform mc_private.require_member(p.owner);
  perform mc_private.consume(p.owner,'issue',5);
  delete from mc_private.reader_tokens where owner=p.owner and (revoked_at is not null or expires_at<=now());
  -- Reconnecting must not lock the account: the oldest of ten computers gives way.
  delete from mc_private.reader_tokens where token_id in (
    select token_id from mc_private.reader_tokens where owner=p.owner order by created_at desc,token_id offset 9);
  return mc_private.new_reader(p.owner);
end;
$$;

create function public.mc_reader_logout(p_gateway text,p_token text) returns boolean
language plpgsql security definer set search_path = '' as $$
begin
  perform mc_private.require_gateway(p_gateway);
  if p_token is null or p_token !~ '^mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}$' then
    raise exception 'Unauthorized' using errcode = '42501'; end if;
  delete from mc_private.reader_tokens where token_id=split_part(p_token,'.',2)
    and digest=extensions.digest(convert_to(p_token,'UTF8'),'sha256');
  return found;
end;
$$;

-- Removes cloud access and cloud data. The sign-in identity itself is managed by Supabase Auth.
create function mc_private.erase(p_owner uuid) returns void
language sql security definer set search_path = '' as $$
  delete from mc_private.pair_codes where owner=p_owner;
  delete from mc_private.reader_tokens where owner=p_owner;
  delete from mc_private.tenant_state where owner=p_owner;
  delete from mc_private.members where owner=p_owner;
$$;

create function public.mc_leave(p_gateway text) returns boolean
language plpgsql security definer set search_path = '' as $$
declare u uuid;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.require_member(u);
  if exists (select 1 from mc_private.members where owner=u and role='admin') then
    raise exception 'Administrator cannot leave' using errcode = '22023'; end if;
  perform mc_private.erase(u);
  return true;
end;
$$;

create function public.mc_admin(p_gateway text,p_action text,p_args jsonb default '{}'::jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; code text; iid text; target uuid; days integer; uses_cap integer;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(true);
  perform mc_private.require_member(u,true);
  perform mc_private.consume(u,'manage',30);
  if p_action='list' then
    return jsonb_build_object(
      'members',(select coalesce(jsonb_agg(jsonb_build_object('id',m.owner,'email',a.email,'admin',m.role='admin','created_at',m.created_at) order by m.created_at),'[]'::jsonb)
        from mc_private.members m join auth.users a on a.id=m.owner),
      'invites',(select coalesce(jsonb_agg(jsonb_build_object('id',invite_id,'uses',uses,'max_uses',max_uses,'expires_at',expires_at) order by created_at desc),'[]'::jsonb)
        from mc_private.invites where revoked_at is null and expires_at>now() and uses<max_uses));
  elsif p_action='invite' then
    days := (p_args->>'days')::integer; uses_cap := (p_args->>'uses')::integer;
    if days is null or days not between 1 and 30 or uses_cap is null or uses_cap not between 1 and 20 then
      raise exception 'Invalid invite' using errcode = '22023'; end if;
    delete from mc_private.invites where revoked_at is not null or expires_at<=now() or uses>=max_uses;
    if (select count(*) from mc_private.invites) >= 10 then
      raise exception 'Too many invites' using errcode = '54000'; end if;
    iid := encode(extensions.gen_random_bytes(6),'hex');
    code := translate(encode(extensions.gen_random_bytes(24),'base64'),'+/','-_');
    insert into mc_private.invites(invite_id,digest,expires_at,max_uses)
      values(iid,extensions.digest(convert_to(code,'UTF8'),'sha256'),now()+make_interval(days=>days),uses_cap);
    return jsonb_build_object('id',iid,'invite',code);
  elsif p_action='revoke_invite' then
    update mc_private.invites set revoked_at=now() where invite_id=p_args->>'id' and revoked_at is null;
    return jsonb_build_object('ok',found);
  elsif p_action='remove_member' then
    target := (p_args->>'id')::uuid;
    if exists (select 1 from mc_private.members where owner=target and role='admin') then
      raise exception 'Administrator cannot be removed' using errcode = '22023'; end if;
    perform mc_private.erase(target);
    return jsonb_build_object('ok',true);
  end if;
  raise exception 'Invalid action' using errcode = '22023';
exception when invalid_text_representation or numeric_value_out_of_range then
  raise exception 'Invalid arguments' using errcode = '22023';
end;
$$;

revoke execute on all functions in schema mc_private from public,anon,authenticated;
revoke all on function public.mc_append(text,jsonb),public.mc_issue_reader(text),public.mc_read(text,text,bigint,integer),
  public.mc_profile(text),public.mc_join(text,text),public.mc_pair(text,text),public.mc_pair_exchange(text,text,text),
  public.mc_reader_logout(text,text),public.mc_leave(text),public.mc_admin(text,text,jsonb) from public,anon,authenticated;
grant execute on function public.mc_append(text,jsonb),public.mc_issue_reader(text),public.mc_profile(text),public.mc_join(text,text),
  public.mc_pair(text,text),public.mc_leave(text),public.mc_admin(text,text,jsonb) to authenticated;
grant execute on function public.mc_read(text,text,bigint,integer),public.mc_pair_exchange(text,text,text),public.mc_reader_logout(text,text) to anon;
commit;
select (select count(*) from mc_private.members where role='admin') as administradores,
       (select count(*) from mc_private.events) as registros_preservados;
