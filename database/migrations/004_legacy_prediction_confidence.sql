-- PostgreSQL deployments using the backend ORM prediction tables.
BEGIN;
ALTER TABLE wear_predictions ALTER COLUMN confidence_score DROP NOT NULL;
ALTER TABLE prediction_results ALTER COLUMN overall_confidence DROP NOT NULL;
COMMIT;
