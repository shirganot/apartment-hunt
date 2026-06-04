create table facebook_raw_posts (
  id uuid primary key default gen_random_uuid(),

  scraped_at timestamptz default now(),

  -- post_url doubles as the dedup key (hash:<sha256> for posts without a real URL)
  post_url text unique not null,
  group_url text not null,

  -- Post content
  content text,
  author_name text,
  posted_at timestamptz,

  -- Engagement info
  likes_count int,
  comments_count int,
  shares_count int,

  -- Full raw object for debugging / re-processing
  raw_data jsonb not null,

  created_at timestamptz default now()
);

create index on facebook_raw_posts (group_url);
create index on facebook_raw_posts (posted_at desc);
