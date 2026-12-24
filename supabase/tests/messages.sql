-- Run ONLY on a disposable database after all migrations. Synthetic data, rolled back.
begin;
insert into auth.users(id,email) values('aaaaaaaa-0000-4000-8000-000000000001','a@example.invalid'),('bbbbbbbb-0000-4000-8000-000000000002','b@example.invalid');
insert into mc_private.members(owner) values('aaaaaaaa-0000-4000-8000-000000000001'),('bbbbbbbb-0000-4000-8000-000000000002') on conflict do nothing;
insert into mc_private.gateway_keys(digest) values(extensions.digest(convert_to(repeat('g',43),'UTF8'),'sha256'));
insert into mc_private.oauth_clients(client_id,platform,resource_uri) values('fixture-claude','claude','https://fixture.example.invalid/mcp');
create temp table kv(k text primary key,v text); grant all on kv to anon,authenticated;
insert into kv select 'ta',mc_private.new_reader('aaaaaaaa-0000-4000-8000-000000000001')->>'reader_token' union all select 'tb',mc_private.new_reader('bbbbbbbb-0000-4000-8000-000000000002')->>'reader_token';
insert into kv values('conv',encode(extensions.digest('["'||repeat('5',64)||'","claude","p","claude-s"]','sha256'),'hex'));
create function pg_temp.be(u text) returns void language sql as $$ select set_config('request.jwt.claims',jsonb_build_object('sub',u,'role','authenticated','client_id','fixture-claude','mc_resource','https://fixture.example.invalid/mcp')::text,true) $$;
create function pg_temp.ev(i text,s text) returns jsonb language sql as $$ select jsonb_build_object('event_id',i,'platform','claude','office',jsonb_build_object('project','p','session',s,'agents','[{"id":"a","name":"A","status":"working","activity":"x"}]'::jsonb)) $$;
do $$ begin
 if has_table_privilege('anon','mc_private.messages','SELECT') or has_function_privilege('authenticated','public.mc_send_message(text,text,text,text,text,text)','EXECUTE')
  or has_function_privilege('anon','public.mc_inbox(text,text,text,text)','EXECUTE') or has_function_privilege('anon','mc_private.deliver(uuid,text,text,text,text)','EXECUTE') then raise exception 'Unexpected grant'; end if; end $$;
set local role authenticated; select pg_temp.be('aaaaaaaa-0000-4000-8000-000000000001');
do $$ declare r jsonb; begin r := public.mc_append(repeat('g',43),pg_temp.ev('e1','claude-s')); if r ? 'messages' then raise exception 'empty inbox shown'; end if; end $$;
set local role anon;
do $$ declare g text := repeat('g',43); ta text := (select v from kv where k='ta'); tb text := (select v from kv where k='tb'); cv text := (select v from kv where k='conv'); src text := repeat('5',64); r jsonb; begin
 r := public.mc_send_message(g,ta,repeat('1',32),src,cv,'Primeira'); r := public.mc_send_message(g,ta,repeat('1',32),src,cv,'Primeira');
 begin perform public.mc_send_message(g,ta,repeat('1',32),src,cv,'Outra'); raise exception 'id reuse'; exception when unique_violation then null; end;
 begin perform public.mc_send_message(g,tb,repeat('2',32),src,cv,'Invasao'); raise exception 'cross tenant send'; exception when sqlstate '22023' then null; end;
 begin perform public.mc_send_message(g,ta,repeat('3',32),src,cv,repeat('x',2001)); raise exception 'too long'; exception when sqlstate '22023' then null; end;
 r := public.mc_message_status(g,tb,jsonb_build_array(repeat('1',32))); if jsonb_array_length(r->'messages')<>0 then raise exception 'cross tenant status'; end if;
 r := public.mc_message_status(g,ta,jsonb_build_array(repeat('1',32))); if (r#>>'{messages,0,delivered}')::boolean then raise exception 'early delivery'; end if;
end $$;
set local role authenticated;
do $$ declare g text := repeat('g',43); r jsonb; begin
 r := public.mc_append(g,pg_temp.ev('e2','claude-other')); if r ? 'messages' then raise exception 'wrong conversation'; end if;
 begin perform public.mc_reply(g,'claude',repeat('1',32),'cedo'); raise exception 'reply before delivery'; exception when sqlstate '22023' then null; end;
 r := public.mc_append(g,pg_temp.ev('e3','claude-s')); if r#>>'{messages,0,text}'<>'Primeira' or jsonb_array_length(r->'messages')<>1 then raise exception 'delivery %',r; end if;
 r := public.mc_append(g,pg_temp.ev('e3','claude-s')); if r#>>'{messages,0,text}'<>'Primeira' or r->>'duplicate'<>'true' then raise exception 'retry %',r; end if;
 r := public.mc_append(g,pg_temp.ev('e4','claude-s')); if r ? 'messages' then raise exception 'delivered twice'; end if;
 r := public.mc_inbox(g,'claude','p','claude-s'); if jsonb_array_length(r->'messages')<>1 then raise exception 'inbox'; end if;
 perform pg_temp.be('bbbbbbbb-0000-4000-8000-000000000002');
 begin perform public.mc_reply(g,'claude',repeat('1',32),'x'); raise exception 'cross tenant reply'; exception when sqlstate '22023' then null; end;
 perform pg_temp.be('aaaaaaaa-0000-4000-8000-000000000001');
 perform public.mc_reply(g,'claude',repeat('1',32),'Feito'); perform public.mc_reply(g,'claude',repeat('1',32),'Feito');
 begin perform public.mc_reply(g,'claude',repeat('1',32),'Mudei'); raise exception 'reply changed'; exception when unique_violation then null; end;
end $$;
set local role anon;
do $$ declare r jsonb; begin r := public.mc_message_status(repeat('g',43),(select v from kv where k='ta'),jsonb_build_array(repeat('1',32)));
 if r#>>'{messages,0,reply}'<>'Feito' then raise exception 'status %',r; end if; end $$;
reset role; select mc_private.erase('aaaaaaaa-0000-4000-8000-000000000001');
do $$ begin if exists (select 1 from mc_private.messages) then raise exception 'erase'; end if; end $$;
rollback;
