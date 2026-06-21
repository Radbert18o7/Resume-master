-- Resume Master Supabase Schema
-- Run this in the Supabase SQL Editor

-- 1. Enable UUID extension if not already enabled
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 2. Create the Profiles table (extends auth.users)
CREATE TABLE public.profiles (
  id UUID REFERENCES auth.users(id) ON DELETE CASCADE PRIMARY KEY,
  email TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
  daily_tailor_limit INTEGER NOT NULL DEFAULT 5,
  monthly_tailor_limit INTEGER NOT NULL DEFAULT 50,
  subscription_expires_at TIMESTAMPTZ,
  manually_disabled BOOLEAN NOT NULL DEFAULT false,
  created_by_admin UUID REFERENCES auth.users(id) ON DELETE SET NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- RLS for profiles
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
-- Users can read their own profile
CREATE POLICY "Users can view own profile" 
  ON public.profiles FOR SELECT 
  USING (auth.uid() = id);

-- 3. Create the Jobs table
CREATE TABLE public.jobs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  job_id TEXT NOT NULL,
  url TEXT NOT NULL,
  source_site TEXT,
  captured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  title TEXT NOT NULL,
  company TEXT NOT NULL,
  location TEXT,
  employment_type TEXT,
  seniority_level TEXT,
  salary_range TEXT,
  posted_date TEXT,
  description_raw TEXT,
  description_clean TEXT,
  required_skills JSONB,
  status TEXT DEFAULT 'new',
  company_context TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, url)
);

ALTER TABLE public.jobs ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can manage own jobs" 
  ON public.jobs FOR ALL 
  USING (auth.uid() = user_id);

-- 4. Create the Master Profiles table
CREATE TABLE public.master_profiles (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  profile_name TEXT NOT NULL,
  profile_data JSONB NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, profile_name)
);

ALTER TABLE public.master_profiles ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can manage own master profiles" 
  ON public.master_profiles FOR ALL 
  USING (auth.uid() = user_id);

-- 5. Create Tailoring Runs table
CREATE TABLE public.tailoring_runs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  job_id TEXT NOT NULL,
  profile_name TEXT NOT NULL,
  version_number INTEGER NOT NULL DEFAULT 1,
  match_score_percent INTEGER,
  keyword_gap_flags JSONB,
  ats_report JSONB,
  tailored_content JSONB,
  cover_letter_text TEXT,
  easy_apply_text TEXT,
  diff_html TEXT,
  docx_storage_path TEXT,
  pdf_storage_path TEXT,
  cl_docx_storage_path TEXT,
  cl_pdf_storage_path TEXT,
  interview_prep_storage_path TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.tailoring_runs ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can manage own tailoring runs" 
  ON public.tailoring_runs FOR ALL 
  USING (auth.uid() = user_id);

-- 6. Create Tailoring Jobs (Async Queue Tracker) table
CREATE TABLE public.tailoring_jobs (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  job_ids JSONB NOT NULL,
  profile_name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed')),
  progress_current INTEGER NOT NULL DEFAULT 0,
  progress_total INTEGER NOT NULL DEFAULT 0,
  error_message TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

ALTER TABLE public.tailoring_jobs ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can manage own tailoring jobs queue" 
  ON public.tailoring_jobs FOR ALL 
  USING (auth.uid() = user_id);

-- 7. Create Admin Audit Log table
CREATE TABLE public.admin_audit_log (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  admin_user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  action TEXT NOT NULL,
  target_user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
  details JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.admin_audit_log ENABLE ROW LEVEL SECURITY;

-- 8. Create Storage Bucket for Resumes
INSERT INTO storage.buckets (id, name, public) 
VALUES ('resume-files', 'resume-files', false)
ON CONFLICT (id) DO NOTHING;

-- Storage Policies
CREATE POLICY "Users can read own resume files"
ON storage.objects FOR SELECT
USING (bucket_id = 'resume-files' AND auth.uid()::text = (storage.foldername(name))[1]);

CREATE POLICY "Users can insert own resume files"
ON storage.objects FOR INSERT
WITH CHECK (bucket_id = 'resume-files' AND auth.uid()::text = (storage.foldername(name))[1]);

CREATE POLICY "Users can update own resume files"
ON storage.objects FOR UPDATE
USING (bucket_id = 'resume-files' AND auth.uid()::text = (storage.foldername(name))[1]);

CREATE POLICY "Users can delete own resume files"
ON storage.objects FOR DELETE
USING (bucket_id = 'resume-files' AND auth.uid()::text = (storage.foldername(name))[1]);

-- =========================================================================
-- INITIAL ADMIN CREATION INSTRUCTIONS
-- =========================================================================
-- After running the above schema and creating your user account via the Supabase Auth
-- dashboard (or signing up in your app), you MUST run this SQL to promote your
-- account to admin status so you can access the /admin dashboard:
-- 
-- UPDATE public.profiles 
-- SET role = 'admin', 
--     daily_tailor_limit = 9999, 
--     monthly_tailor_limit = 99999, 
--     subscription_expires_at = '2099-12-31'
-- WHERE email = 'YOUR_EMAIL@EXAMPLE.COM';
-- =========================================================================
