-- Mission Control 2.0.5: messages from the person's dashboard to their own conversations.
-- Run once after 20261224000200. Existing data, tokens and invites are preserved.
begin;

create table mc_private.messages (
  message_id text primary key check (message_id ~ '^[0-9a-f]{32}$'),
  owner uuid not null references auth.users(id) on delete cascade,
  platform text not null check (platform in ('chatgpt','claude')),
  project text not null,
  session text not null,
  body text not null check (char_length(body) between 1 and 2000),
  created_at timestamptz not null default now(),
  delivered_at timestamptz,
  delivered_event text,
  reply text check (char_length(reply) between 1 and 2000),
  replied_at timestamptz
);
create index messages_scope on mc_private.messages(owner,platform,project,session,created_at);
alter table mc_private.messages enable row level security;
revoke all on mc_private.messages from public,anon,authenticated;
alter table mc_private.rate_windows drop constraint rate_windows_action_check,
  add constraint rate_windows_action_check check (action in ('append','read','issue','revoke','join','pair','manage','message'));

create function mc_private.reader_owner(p_token text) returns uuid
language plpgsql stable security definer set search_path = '' as $$
declare u uuid;
begin
  if p_token is null or p_token !~ '^mc1\.[0-9a-f]{24}\.[A-Za-z0-9_-]{43}$' then
    raise exception 'Unauthorized' using errcode = '42501'; end if;
  select owner into u from mc_private.reader_tokens where token_id=split_part(p_token,'.',2)
    and digest=extensions.digest(convert_to(p_token,'UTF8'),'sha256') and revoked_at is null and expires_at>now();
  if not found then raise exception 'Unauthorized' using errcode = '42501'; end if;
  perform mc_private.require_member(u);
  return u;
end;
$$;

-- Tool shape shown to the assistant. Delivery is recorded in the same transaction.
create function mc_private.deliver(p_owner uuid,p_platform text,p_project text,p_session text,p_event text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare found_messages jsonb;
begin
  update mc_private.messages set delivered_at=now(),delivered_event=p_event
    where owner=p_owner and platform=p_platform and project=p_project and session=p_session and delivered_at is null;
  -- A retry of the same event returns the same messages, in case the first response was lost.
  select jsonb_agg(jsonb_build_object('message_id',message_id,'text',body,'sent_at',created_at) order by created_at,message_id) into found_messages
    from mc_private.messages where owner=p_owner and platform=p_platform and project=p_project and session=p_session
      and reply is null and (delivered_event=p_event or p_event is null);
  return coalesce(found_messages,'[]'::jsonb);
end;
$$;

create or replace function public.mc_append(p_gateway text,p_event jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; s mc_private.tenant_state%rowtype; e mc_private.events%rowtype; n bigint; reply jsonb; inbox jsonb;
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
    reply := jsonb_build_object('ok',true,'event_id',e.event_id,'seq',e.seq,'duplicate',true);
  else
    n := s.highest_seq + 1;
    insert into mc_private.events(owner,seq,event_id,payload) values(u,n,p_event->>'event_id',p_event);
    update mc_private.tenant_state set highest_seq=n,bytes_used=bytes_used+octet_length(p_event::text) where owner=u;
    perform mc_private.prune(u);
    delete from mc_private.messages where owner=u and created_at < now()-interval '30 days';
    reply := jsonb_build_object('ok',true,'event_id',p_event->>'event_id','seq',n,'duplicate',false);
  end if;
  inbox := mc_private.deliver(u,p_event->>'platform',p_event#>>'{office,project}',p_event#>>'{office,session}',p_event->>'event_id');
  if jsonb_array_length(inbox) > 0 then reply := reply || jsonb_build_object('messages',inbox); end if;
  return reply;
end;
$$;

-- The dashboard names a conversation by the digest it already uses locally:
-- sha256 of the compact JSON array [source, platform, project, session]. All four are plain ASCII identifiers.
create function public.mc_send_message(p_gateway text,p_token text,p_id text,p_source text,p_conversation text,p_body text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; c record; m mc_private.messages%rowtype;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.reader_owner(p_token);
  perform mc_private.consume(u,'message',20);
  if p_id is null or p_id !~ '^[0-9a-f]{32}$' or p_source is null or p_source !~ '^[0-9a-f]{64}$'
    or p_conversation is null or p_conversation !~ '^[0-9a-f]{64}$' or p_body is null or btrim(p_body)='' or char_length(p_body)>2000 then
    raise exception 'Invalid message' using errcode = '22023'; end if;
  select * into m from mc_private.messages where message_id=p_id;
  if found then
    if m.owner<>u or m.body<>p_body then raise exception 'Message identifier conflict' using errcode = '23505'; end if;
    return jsonb_build_object('ok',true,'id',p_id);
  end if;
  select payload->>'platform' as platform,payload#>>'{office,project}' as project,payload#>>'{office,session}' as session into c
    from mc_private.events where owner=u and encode(extensions.digest(convert_to('["'||p_source||'","'||(payload->>'platform')||'","'
      ||(payload#>>'{office,project}')||'","'||(payload#>>'{office,session}')||'"]','UTF8'),'sha256'),'hex')=p_conversation order by seq desc limit 1;
  if not found then raise exception 'Unknown conversation' using errcode = '22023'; end if;
  if (select count(*) from mc_private.messages where owner=u and delivered_at is null) >= 50 then
    raise exception 'Too many undelivered messages' using errcode = '54000'; end if;
  insert into mc_private.messages(message_id,owner,platform,project,session,body) values(p_id,u,c.platform,c.project,c.session,p_body);
  return jsonb_build_object('ok',true,'id',p_id);
end;
$$;

create function public.mc_message_status(p_gateway text,p_token text,p_ids jsonb) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.reader_owner(p_token);
  perform mc_private.consume(u,'read',120);
  if jsonb_typeof(p_ids) is distinct from 'array' or jsonb_array_length(p_ids) not between 1 and 50 then
    raise exception 'Invalid message list' using errcode = '22023'; end if;
  return jsonb_build_object('messages',(select coalesce(jsonb_agg(jsonb_build_object('id',message_id,
      'delivered',delivered_at is not null,'reply',reply)),'[]'::jsonb)
    from mc_private.messages where owner=u and message_id in (select jsonb_array_elements_text(p_ids))));
end;
$$;

create function public.mc_inbox(p_gateway text,p_platform text,p_project text,p_session text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(false,p_platform);
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'read',120);
  return jsonb_build_object('messages',mc_private.deliver(u,p_platform,p_project,p_session,null));
end;
$$;

create function public.mc_reply(p_gateway text,p_platform text,p_id text,p_reply text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare u uuid; m mc_private.messages%rowtype;
begin
  perform mc_private.require_gateway(p_gateway);
  u := mc_private.require_user(false,p_platform);
  perform mc_private.require_member(u);
  perform mc_private.consume(u,'message',20);
  if p_reply is null or btrim(p_reply)='' or char_length(p_reply)>2000 then
    raise exception 'Invalid reply' using errcode = '22023'; end if;
  select * into m from mc_private.messages where message_id=p_id and owner=u and platform=p_platform and delivered_at is not null for update;
  if not found then raise exception 'Unknown message' using errcode = '22023'; end if;
  if m.reply is not null and m.reply<>p_reply then raise exception 'Already answered' using errcode = '23505'; end if;
  update mc_private.messages set reply=p_reply,replied_at=coalesce(replied_at,now()) where message_id=p_id;
  return jsonb_build_object('ok',true,'message_id',p_id);
end;
$$;

create or replace function mc_private.erase(p_owner uuid) returns void
language sql security definer set search_path = '' as $$
  delete from mc_private.messages where owner=p_owner;
  delete from mc_private.pair_codes where owner=p_owner;
  delete from mc_private.reader_tokens where owner=p_owner;
  delete from mc_private.tenant_state where owner=p_owner;
  delete from mc_private.members where owner=p_owner;
$$;

revoke execute on all functions in schema mc_private from public,anon,authenticated;
revoke all on function public.mc_append(text,jsonb),public.mc_send_message(text,text,text,text,text,text),public.mc_message_status(text,text,jsonb),
  public.mc_inbox(text,text,text,text),public.mc_reply(text,text,text,text) from public,anon,authenticated;
grant execute on function public.mc_append(text,jsonb),public.mc_inbox(text,text,text,text),public.mc_reply(text,text,text,text) to authenticated;
grant execute on function public.mc_send_message(text,text,text,text,text,text),public.mc_message_status(text,text,jsonb) to anon;
commit;
select 'mensagens prontas' as resultado, (select count(*) from mc_private.events) as registros_preservados;
