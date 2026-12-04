-- Preserve raw v1/v2 venue receipts and all existing identity/payout checks.
begin;
create or replace function arbdesk_private.gamma_resolution_final(g jsonb)
returns boolean language sql immutable parallel safe security invoker set search_path=''
as $$
 select coalesce(g->'closed'='true'::jsonb
  and (nullif(g->>'umaResolutionStatus','') is not null or nullif(g->>'resolutionStatus','') is not null)
  and (nullif(g->>'umaResolutionStatus','') is null or g->>'umaResolutionStatus'='resolved')
  and (nullif(g->>'resolutionStatus','') is null or g->>'resolutionStatus'='resolved'),false)
$$;
revoke all on function arbdesk_private.gamma_resolution_final(jsonb) from public,anon,authenticated;
grant execute on function arbdesk_private.gamma_resolution_final(jsonb) to service_role;
CREATE OR REPLACE FUNCTION public.settle_paper_inventory(p_band uuid, p_proof text)
 RETURNS integer
 LANGUAGE plpgsql
 SET search_path TO ''
AS $function$
declare b public.bands; proof public.paper_resolution_evidence; a public.paper_accounts;
  pos public.paper_positions; o public.paper_orders; payout numeric; total integer:=0;
begin
  select * into b from public.bands where band_id=p_band;
  select * into proof from public.paper_resolution_evidence where proof_id=p_proof;
  if not found or b.band_id is null or proof.condition_id<>b.condition_id or proof.token_yes<>b.token_yes or proof.token_no<>b.token_no
    then raise exception 'Resolution identity mismatch'; end if;
  if proof.gamma->>'conditionId' is distinct from b.condition_id or proof.clob->>'condition_id' is distinct from b.condition_id
    or not arbdesk_private.gamma_resolution_final(proof.gamma)
    or proof.clob->>'closed' is distinct from 'true' or proof.clob->>'accepting_orders' is distinct from 'false'
    or (select count(*) from jsonb_array_elements(proof.clob->'tokens') t where t->>'winner'='true')<>1
    or not exists(select 1 from jsonb_array_elements(proof.clob->'tokens') t where t->>'token_id'=proof.winning_token and t->>'winner'='true')
    then raise exception 'Final venue resolution evidence required'; end if;
  for a in select * from public.paper_accounts x where exists(select 1 from public.paper_positions p where
    p.account_id=x.account_id and p.band_id=p_band and p.shares>0) order by x.account_id for update skip locked loop
    if exists(select 1 from public.paper_orders where account_id=a.account_id and band_id=p_band
      and status='working' and lease_until>=now()) then continue; end if;
    for o in select * from public.paper_orders where account_id=a.account_id and band_id=p_band and status in ('queued','working') for update loop
      update public.paper_accounts set reserved_cash=reserved_cash-o.cash_ceiling where account_id=a.account_id;
      update public.paper_orders set status='canceled',reason='market_resolved',lease_until=null where order_id=o.order_id;
      insert into public.paper_activity(account_id,order_id,event_type,payload) values(a.account_id,o.order_id,'order_canceled',jsonb_build_object('proof_id',p_proof,'reason','market_resolved'));
    end loop;
    for pos in select * from public.paper_positions where account_id=a.account_id and band_id=p_band and shares>0 for update loop
      payout:=case when proof.winning_token=(case when pos.side='YES' then b.token_yes else b.token_no end) then pos.shares else 0 end;
      insert into public.paper_position_settlements(account_id,band_id,side,proof_id,shares,payout,cost_basis)
        values(a.account_id,p_band,pos.side,p_proof,pos.shares,payout,pos.cost_basis);
      update public.paper_accounts set cash=cash+payout where account_id=a.account_id;
      update public.paper_positions set shares=0,cost_basis=0,realized_pnl=realized_pnl+payout-pos.cost_basis
        where account_id=a.account_id and band_id=p_band and side=pos.side;
      insert into public.paper_activity(account_id,event_type,cash_delta,payload) values(a.account_id,'position_settled',payout,
        jsonb_build_object('band_id',p_band,'side',pos.side,'shares',pos.shares,'payout',payout,'cost_basis',pos.cost_basis,
          'realized_pnl',payout-pos.cost_basis,'proof_id',p_proof,'source_urls',proof.source_urls));
      total:=total+1;
    end loop;
  end loop;
  return total;
end $function$;


CREATE OR REPLACE FUNCTION public.record_original_side_settlement(p_call uuid, p_evidence jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO ''
AS $function$
declare c arbdesk_private.original_side_calls; g jsonb; cl jsonb; labels jsonb; tokens jsonb; prices jsonb; t jsonb;
 yp numeric; np numeric; token_yes text; token_no text; winner text; state text; proof text; id uuid;
 ord record; a arbdesk_private.original_side_accounts; previous_paid numeric; payout numeric; delta numeric;
 rule_hash text; old_state text;fractional jsonb;normalized jsonb;
begin
 select * into c from arbdesk_private.original_side_calls where call_id=p_call;
 if not found then raise exception 'original_call_unavailable';end if;
 perform pg_advisory_xact_lock(hashtextextended('original-side-settle:'||p_call,0));
 if clock_timestamp()<((c.target_date+1)::timestamp at time zone (c.identity->>'timezone')) then raise exception 'local_target_day_incomplete';end if;
 g:=p_evidence->'gamma';cl:=p_evidence->'clob';
 if p_evidence->>'requested_at' is null or p_evidence->>'response_received_at' is null
  or p_evidence->>'gamma_source' is distinct from 'https://gamma-api.polymarket.com/markets?condition_ids='||(c.identity->>'condition_id')||'&closed=true'
  or p_evidence->>'clob_source' is distinct from 'https://clob.polymarket.com/markets/'||(c.identity->>'condition_id')
  or p_evidence->>'rules_source' is distinct from 'https://gamma-api.polymarket.com/events/slug/'||(c.identity->>'event_slug') then raise exception 'settlement_receipt_provenance_required';end if;
 if g->>'conditionId' is distinct from c.identity->>'condition_id' or cl->>'condition_id' is distinct from c.identity->>'condition_id' then raise exception 'settlement_condition_mismatch';end if;
 tokens:=case when jsonb_typeof(g->'clobTokenIds')='string' then (g->>'clobTokenIds')::jsonb else g->'clobTokenIds' end;
 labels:=case when jsonb_typeof(g->'outcomes')='string' then (g->>'outcomes')::jsonb else g->'outcomes' end;
 prices:=case when jsonb_typeof(g->'outcomePrices')='string' then (g->>'outcomePrices')::jsonb else g->'outcomePrices' end;
 if jsonb_array_length(tokens)<>2 or jsonb_array_length(labels)<>2 or jsonb_array_length(prices)<>2 then raise exception 'binary_token_identity_required';end if;
 select x.token,(prices->>(x.n::int-1))::numeric into token_yes,yp from jsonb_array_elements_text(tokens) with ordinality x(token,n)
  join jsonb_array_elements_text(labels) with ordinality y(label,n) using(n) where upper(y.label)='YES';
 select x.token,(prices->>(x.n::int-1))::numeric into token_no,np from jsonb_array_elements_text(tokens) with ordinality x(token,n)
  join jsonb_array_elements_text(labels) with ordinality y(label,n) using(n) where upper(y.label)='NO';
 if token_yes is distinct from c.identity->>'token_yes' or token_no is distinct from c.identity->>'token_no'
  or jsonb_array_length(cl->'tokens')<>2 or not exists(select 1 from jsonb_array_elements(cl->'tokens') x where x->>'token_id'=token_yes)
  or not exists(select 1 from jsonb_array_elements(cl->'tokens') x where x->>'token_id'=token_no) then raise exception 'settlement_token_mapping_mismatch';end if;
 rule_hash:=encode(sha256(convert_to(p_evidence->>'rules_text','UTF8')),'hex');
 if rule_hash is null or rule_hash is distinct from c.identity->>'rules_sha256' then state:='unverified';yp:=null;np:=null;
 elsif (g->>'umaResolutionStatus'='disputed' or g->>'resolutionStatus'='disputed') then state:='disputed';yp:=null;np:=null;
 elsif arbdesk_private.gamma_resolution_final(g)
   and (cl->>'closed')::boolean=true and (cl->>'accepting_orders')::boolean=false
   and yp in (0,1) and np in (0,1) and yp+np=1 then
  winner:=case when yp=1 then token_yes else token_no end;
  if (select count(*) from jsonb_array_elements(cl->'tokens') x where (x->>'winner')::boolean=true)<>1
   or not exists(select 1 from jsonb_array_elements(cl->'tokens') x where (x->>'winner')::boolean=true and x->>'token_id'=winner) then raise exception 'settlement_venues_disagree';end if;
  state:='verified_binary';
 elsif arbdesk_private.gamma_resolution_final(g)
  and (cl->>'closed')::boolean=true and (cl->>'accepting_orders')::boolean=false then
  fractional:=arbdesk_private.original_side_fractional_payout(c.identity||jsonb_build_object('target_date',c.target_date),p_evidence);
  if fractional is null then state:='pending';yp:=null;np:=null;
  else yp:=(fractional->>'payout_yes')::numeric;np:=(fractional->>'payout_no')::numeric;
   if yp not between 0 and 1 or np not between 0 and 1 or yp+np<>1 then raise exception 'invalid_verified_token_payout';end if;
   state:=case when coalesce((g->>'voided')::boolean,false) then 'verified_void' else 'verified_split' end;
  end if;
 else state:='pending';yp:=null;np:=null;end if;
 -- A split or refund is left unresolved until its actual payout adapter has
 -- verified a payout receipt. It is NEVER inferred as the inverse of a hit.
 normalized:=(p_evidence-'rules_text')||jsonb_build_object('rules_sha256',rule_hash);
 proof:=encode(sha256(convert_to((normalized-array['requested_at','response_received_at'])::text,'UTF8')),'hex');
 select settlement_id into id from arbdesk_private.original_side_settlements where call_id=p_call order by received_at desc,settlement_id desc limit 1;
 if found and (select ss.proof_hash from arbdesk_private.original_side_settlements ss where ss.settlement_id=id)=proof then return jsonb_build_object('settlement_id',id,'duplicate',true);end if;
 if exists(select 1 from arbdesk_private.original_side_settlements ss where ss.settlement_id=id
   and (ss.evidence->>'source_response_received_at')::timestamptz>(p_evidence->>'response_received_at')::timestamptz) then raise exception 'stale_settlement_revision';end if;
 if (p_evidence->>'requested_at')::timestamptz>(p_evidence->>'response_received_at')::timestamptz
  or (p_evidence->>'response_received_at')::timestamptz>clock_timestamp() then raise exception 'future_or_unordered_settlement_response';end if;
 insert into arbdesk_private.original_side_resolution_receipts(proof_hash,condition_id,evidence)
  values(proof,c.identity->>'condition_id',normalized) on conflict do nothing;
 insert into arbdesk_private.original_side_settlements(call_id,proof_hash,state,payout_yes,payout_no,evidence)
 values(p_call,proof,state,yp,np,jsonb_build_object('receipt_sha256',proof,'source_response_received_at',p_evidence->>'response_received_at',
  'reason',case when state='pending' then 'actual_token_payout_not_verified_including_split_or_void' when state='unverified' then 'original_rule_not_verified' else null end)) returning settlement_id into id;
 if state in ('verified_binary','verified_split','verified_void','disputed','unverified','pending') then
  for ord in select o.* from arbdesk_private.original_side_orders o where o.call_id=p_call and o.status in ('filled','partial') order by o.account_id,o.order_id loop
   select * into a from arbdesk_private.original_side_accounts where account_id=ord.account_id for update;
   select coalesce(sum(l.cash_delta),0) into previous_paid from arbdesk_private.original_side_ledger l where l.order_id=ord.order_id and l.event_type='settlement_payout';
   payout:=case when state like 'verified_%' then (ord.result->>'shares')::numeric*case when ord.side='YES' then yp else np end else 0 end;
   delta:=payout-previous_paid;
   insert into arbdesk_private.original_side_ledger(account_id,event_key,event_type,call_id,order_id,settlement_id,cash_delta,reserved_delta,detail)
    values(a.account_id,'settle:'||ord.order_id||':'||id,'settlement_payout',p_call,ord.order_id,id,delta,0,
     jsonb_build_object('payout',payout::text,'previous_projection',previous_paid::text,'state',state,'revision',previous_paid<>0));
   update arbdesk_private.original_side_accounts set cash=cash+delta where account_id=a.account_id;
  end loop;
 end if;
 return jsonb_build_object('settlement_id',id,'state',state,'paper_only',true);
end $function$;

commit;
