-- Supabase PostgreSQL schema for Real Estate Leads API
-- Run this in the Supabase SQL Editor or via Supabase CLI migrations.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Enum types for strict data integrity at the database level
DO $$ BEGIN
    CREATE TYPE lead_source AS ENUM (
        'website',
        'instagram',
        'facebook',
        'phone',
        'referral'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE lead_status AS ENUM (
        'new',
        'contacted',
        'qualified',
        'closed_won',
        'closed_lost'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS public.leads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (char_length(trim(name)) > 0),
    phone TEXT NOT NULL UNIQUE CHECK (phone ~ '^\+1[2-9][0-9]{2}[2-9][0-9]{6}$'),
    email TEXT CHECK (email IS NULL OR email ~* '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
    source lead_source NOT NULL,
    budget NUMERIC(12, 2) CHECK (budget IS NULL OR budget >= 0),
    looking_for TEXT,
    status lead_status NOT NULL DEFAULT 'new',
    notes JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indexes for filtered listing and pagination at scale (thousands of leads)
CREATE INDEX IF NOT EXISTS idx_leads_status_created_at
    ON public.leads (status, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_leads_source_created_at
    ON public.leads (source, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_leads_created_at
    ON public.leads (created_at DESC, id DESC);

-- Automatically keep updated_at current on every row update
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_leads_updated_at ON public.leads;
CREATE TRIGGER trg_leads_updated_at
    BEFORE UPDATE ON public.leads
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- Enable Row Level Security (RLS) so the anon key cannot read/write leads directly.
-- The API uses the Supabase service_role key on the server, which bypasses RLS.
ALTER TABLE public.leads ENABLE ROW LEVEL SECURITY;

GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.leads TO service_role;
