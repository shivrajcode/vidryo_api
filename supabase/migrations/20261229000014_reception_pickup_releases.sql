-- =====================================================================
-- 00014 RECEPTION PICKUP RELEASES AND IDEMPOTENCY
--
-- Adds the missing Reception schema changes.
-- Safe to run against databases where these objects already exist.
--
-- Security model:
--   * FastAPI uses the server-side secret key.
--   * RLS is enabled with no public policies.
--   * anon and authenticated receive no table permissions.
-- =====================================================================

-- 1. Add idempotency key to existing pickup events.
ALTER TABLE public.pickup_events
    ADD COLUMN IF NOT EXISTS idempotency_key uuid;

-- 2. Create pickup releases if it does not already exist.
CREATE TABLE IF NOT EXISTS public.pickup_releases (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES public.schools(id),
    pickup_event_id uuid NOT NULL REFERENCES public.pickup_events(id),
    student_id uuid NOT NULL REFERENCES public.students(id),
    authorized_pickup_id uuid NOT NULL REFERENCES public.authorized_pickups(id),
    released_by uuid NOT NULL REFERENCES public.profiles(id),
    released_at timestamptz NOT NULL DEFAULT now(),
    verification_method text NOT NULL,
    verification_notes text,
    idempotency_key uuid NOT NULL
);

-- 3. Ensure required constraints exist.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_events'::regclass
          AND conname = 'pickup_events_school_idempotency_key_unique'
    ) THEN
        ALTER TABLE public.pickup_events
            ADD CONSTRAINT pickup_events_school_idempotency_key_unique
            UNIQUE (school_id, idempotency_key);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_one_per_event'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_one_per_event
            UNIQUE (pickup_event_id);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_school_idempotency_unique'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_school_idempotency_unique
            UNIQUE (school_id, idempotency_key);
    END IF;
END $$;

-- 4. Ensure the required foreign keys exist.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_school_id_fkey'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_school_id_fkey
            FOREIGN KEY (school_id) REFERENCES public.schools(id);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_pickup_event_id_fkey'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_pickup_event_id_fkey
            FOREIGN KEY (pickup_event_id) REFERENCES public.pickup_events(id);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_student_id_fkey'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_student_id_fkey
            FOREIGN KEY (student_id) REFERENCES public.students(id);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_authorized_pickup_id_fkey'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_authorized_pickup_id_fkey
            FOREIGN KEY (authorized_pickup_id)
            REFERENCES public.authorized_pickups(id);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.pickup_releases'::regclass
          AND conname = 'pickup_releases_released_by_fkey'
    ) THEN
        ALTER TABLE public.pickup_releases
            ADD CONSTRAINT pickup_releases_released_by_fkey
            FOREIGN KEY (released_by) REFERENCES public.profiles(id);
    END IF;
END $$;

-- 5. Apply the Vidyro security model.
ALTER TABLE public.pickup_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pickup_releases ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.pickup_events, public.pickup_releases
FROM anon, authenticated;
