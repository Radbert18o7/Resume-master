-- Run this script in your Supabase SQL Editor to add the new Phase 5 columns to the profiles table

ALTER TABLE public.profiles 
ADD COLUMN interview_prep_enabled BOOLEAN NOT NULL DEFAULT true;

ALTER TABLE public.profiles 
ADD COLUMN daily_interview_limit INTEGER NOT NULL DEFAULT 3;
