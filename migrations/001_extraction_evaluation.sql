-- Migration: extraction + evaluation phase tables and RPCs
-- Safe to run multiple times (idempotent)

-- ---------------------------------------------------------------
-- Extraction phase
-- ---------------------------------------------------------------

create table if not exists extracted_listings (
  id                  uuid primary key default gen_random_uuid(),
  post_id             uuid not null references facebook_raw_posts(id) on delete cascade,
  extracted_at        timestamptz default now(),

  post_type           text,
  title               text,
  summary             text,
  price               numeric,

  location_text       text,
  rooms               numeric,
  floor               int,
  elevator            boolean,
  shelter             boolean,
  parking             boolean,
  balcony             boolean,
  furnished           boolean,
  furniture_for_sale  boolean,
  furniture_included  boolean,

  contact_name        text,
  contact_phone       text,

  important_details   jsonb,
  raw_response        jsonb not null,

  constraint extracted_listings_post_id_key unique (post_id)
);

create index if not exists extracted_listings_post_type_idx on extracted_listings (post_type);
create index if not exists extracted_listings_extracted_at_idx on extracted_listings (extracted_at desc);

-- ---------------------------------------------------------------
-- Run logs
-- ---------------------------------------------------------------

create table if not exists run_logs (
  id                uuid primary key default gen_random_uuid(),
  started_at        timestamptz not null,
  finished_at       timestamptz,
  status            text not null default 'running',
  groups_count      int default 0,
  posts_scraped     int default 0,
  posts_inserted    int default 0,
  posts_skipped     int default 0,
  normalize_errors  int default 0,
  posts_extracted      int default 0,
  extraction_errors    int default 0,
  listings_evaluated   int default 0,
  listings_matched     int default 0,
  evaluation_errors    int default 0,
  error_message        text,
  created_at           timestamptz default now()
);

create index if not exists run_logs_started_at_idx on run_logs (started_at desc);

-- ---------------------------------------------------------------
-- Evaluation phase
-- ---------------------------------------------------------------

create table if not exists search_profiles (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  description text not null,
  is_active   boolean not null default true,
  created_at  timestamptz default now()
);

create table if not exists listing_evaluations (
  id           uuid primary key default gen_random_uuid(),
  listing_id   uuid not null references extracted_listings(id) on delete cascade,
  profile_id   uuid not null references search_profiles(id) on delete cascade,
  is_match     boolean not null,
  match_reason text,
  evaluated_at timestamptz default now(),
  constraint listing_evaluations_listing_profile_key unique (listing_id, profile_id)
);

create index if not exists listing_evaluations_profile_match_idx on listing_evaluations (profile_id, is_match);
create index if not exists listing_evaluations_evaluated_at_idx on listing_evaluations (evaluated_at desc);

-- ---------------------------------------------------------------
-- RPCs
-- ---------------------------------------------------------------

create or replace function get_unevaluated_listings(p_profile_id uuid)
returns table(listing_id uuid, listing_data jsonb)
language sql stable as $$
  select
    e.id as listing_id,
    jsonb_build_object(
      'post_type',         e.post_type,
      'title',             e.title,
      'summary',           e.summary,
      'price',             e.price,
      'location_text',     e.location_text,
      'rooms',             e.rooms,
      'floor',             e.floor,
      'elevator',          e.elevator,
      'parking',           e.parking,
      'balcony',           e.balcony,
      'furnished',         e.furnished,
      'important_details', e.important_details,
      'post_url',          r.post_url
    ) as listing_data
  from extracted_listings e
  join facebook_raw_posts r on r.id = e.post_id
  left join listing_evaluations ev
    on ev.listing_id = e.id and ev.profile_id = p_profile_id
  where ev.id is null
  order by e.extracted_at desc;
$$;

create or replace function get_unextracted_posts()
returns table(id uuid, content text)
language sql stable as $$
  select r.id, r.content
  from facebook_raw_posts r
  left join extracted_listings e on e.post_id = r.id
  where e.post_id is null
    and r.content is not null
    and r.content <> ''
  order by r.scraped_at desc;
$$;
