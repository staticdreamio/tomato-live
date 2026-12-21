-- Run once as project owner on the dedicated Supabase Free project.
-- Deliberately separate from the application role and schema.
create extension if not exists pg_cron;
create extension if not exists pg_net with schema extensions;
create schema if not exists tomato_ops;
revoke all on schema tomato_ops from public, anon, authenticated;
create table if not exists tomato_ops.studio_health_checks(
  request_id bigint primary key, requested_at timestamptz default now(),
  status int, healthy boolean, error text
);
create or replace function tomato_ops.collect_studio_health() returns void
language plpgsql set search_path = pg_catalog as $$
begin
  update tomato_ops.studio_health_checks h
  set status=r.status_code, healthy=coalesce(r.status_code=200
    and r.content like '%"worker":true%' and r.content like '%"failed_jobs":0%',false),
    error=left(r.error_msg,250)
  from net._http_response r
  where r.id=h.request_id and h.healthy is null;
  update tomato_ops.studio_health_checks set healthy=false,error='No response'
    where healthy is null and requested_at<now()-interval '5 minutes';
  if now() >= timestamptz '2027-02-01 00:00:00+05:30' then
    perform cron.unschedule('tomato-studio-collect');
  end if;
end $$;
revoke all on function tomato_ops.collect_studio_health() from public;

create or replace function tomato_ops.sample_studio_health() returns void
language plpgsql set search_path = pg_catalog as $$
declare req bigint;
begin
  if now() >= timestamptz '2027-02-01 00:00:00+05:30' then
    perform cron.unschedule('tomato-studio-health');
    return;
  end if;
  select net.http_get(url:='https://tomato-live-studio.onrender.com/health',
                      timeout_milliseconds:=90000) into req;
  insert into tomato_ops.studio_health_checks(request_id) values(req);
end $$;
revoke all on function tomato_ops.sample_studio_health() from public;
select cron.schedule('tomato-studio-health','15 */4 * * *','select tomato_ops.sample_studio_health()');
-- Resolve pg_net responses after the transaction that queued the probe commits.
select cron.schedule('tomato-studio-collect','22 */4 * * *','select tomato_ops.collect_studio_health()');
create or replace view tomato_ops.studio_status as
  select requested_at,status,healthy,now()-requested_at as age,
    case when requested_at is null or requested_at<now()-interval '4 hours 20 minutes' then 'stale'
         when healthy then 'healthy' else 'failed' end as state
  from (select 1) seed left join lateral (
    select requested_at,status,healthy from tomato_ops.studio_health_checks
    where healthy is not null order by requested_at desc limit 1
  ) last_result on true;
revoke all on tomato_ops.studio_status from public;

-- Preserve the original deployment. Change only its known ten-minute probe.
do $$
declare legacy bigint;
begin
  select jobid into legacy from cron.job
   where jobname='tomato-api-health' and schedule='*/10 * * * *'
     and command='select tomato_ops.sample_health()';
  if legacy is not null then
    perform cron.alter_job(legacy,schedule:='35 */8 * * *');
  end if;
end $$;
select tomato_ops.collect_studio_health();
select tomato_ops.sample_studio_health();
