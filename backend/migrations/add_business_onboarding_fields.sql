-- Migration: Add Business Onboarding & AI Analysis Columns
-- Safe and idempotent for existing PostgreSQL databases.

BEGIN;

ALTER TABLE businesses ADD COLUMN IF NOT EXISTS company_size VARCHAR(50);
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS operating_regions JSONB;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS products_services JSONB;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS pricing_model VARCHAR(100);
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS ideal_customer JSONB;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS sales_preferences JSONB;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS additional_context TEXT;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS analysis_status VARCHAR(32) DEFAULT 'pending' NOT NULL;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS analysis_result JSONB;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS analysis_error TEXT;
ALTER TABLE businesses ADD COLUMN IF NOT EXISTS analyzed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_businesses_analysis_status ON businesses(analysis_status);

COMMIT;
