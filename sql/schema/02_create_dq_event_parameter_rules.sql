-- Checked requirements with their severity; KPI events can be more severe.
-- The severity is stored with each result at check time, so history stays correct.
CREATE TABLE IF NOT EXISTS public.dq_requirement (
    requirement_id        SMALLINT     PRIMARY KEY,
    code                  VARCHAR(20)  NOT NULL UNIQUE,
    description           VARCHAR(200) NOT NULL,
    severity_kpi_event    VARCHAR(10)  NOT NULL,  -- critical | warning
    severity_other_event  VARCHAR(10)  NOT NULL   -- critical | warning
);

-- Fill or update the requirements (this file is the source of truth).
INSERT INTO public.dq_requirement
    (requirement_id, code, description, severity_kpi_event, severity_other_event) VALUES
    (1, 'non_nullable', 'Must always be filled',         'critical', 'critical'),
    (2, 'required',     'Must be filled for this event', 'critical', 'warning')
ON CONFLICT (requirement_id) DO UPDATE SET
    severity_kpi_event   = EXCLUDED.severity_kpi_event,
    severity_other_event = EXCLUDED.severity_other_event;

-- DQ rules per event_name and parameter; only checked rules (non_nullable, required) are loaded.
CREATE TABLE IF NOT EXISTS public.dq_event_parameter_rules (
    event_name      VARCHAR(100) NOT NULL,
    kpi_event       BOOLEAN      NOT NULL,
    parameter       VARCHAR(100) NOT NULL,
    requirement_id  SMALLINT     NOT NULL REFERENCES dq_requirement (requirement_id),
    PRIMARY KEY (event_name, parameter)
);

-- Remove objects from earlier versions (replaced by the severity columns in dq_requirement).
DROP VIEW  IF EXISTS public.dq_event_parameter_severity;
DROP TABLE IF EXISTS public.dq_severity;
