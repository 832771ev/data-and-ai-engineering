-- The requirements the checks test, and how serious a miss is. A miss weighs more for a KPI event.
CREATE TABLE IF NOT EXISTS public.dq_requirement (
    requirement_id        SMALLINT     PRIMARY KEY,
    code                  VARCHAR(20)  NOT NULL UNIQUE,
    description           VARCHAR(200) NOT NULL,
    severity_kpi_event    VARCHAR(10)  NOT NULL,  -- critical | warning
    severity_other_event  VARCHAR(10)  NOT NULL   -- critical | warning
);

-- Add the requirements, or update them if they're already there.
INSERT INTO public.dq_requirement
    (requirement_id, code, description, severity_kpi_event, severity_other_event) VALUES
    (1, 'non_nullable', 'Must always be filled',         'critical', 'critical'),
    (2, 'required',     'Must be filled for this event', 'critical', 'warning')
ON CONFLICT (requirement_id) DO UPDATE SET
    code                 = EXCLUDED.code,
    description          = EXCLUDED.description,
    severity_kpi_event   = EXCLUDED.severity_kpi_event,
    severity_other_event = EXCLUDED.severity_other_event;

-- The DQ rules, one per event and parameter. Only requirements from dq_requirement are stored.
-- build_dq_rules.py fills this table from the newest data/tealium_event_matrix/tealium_kpi_matrix_YYYYMMDD.csv.
CREATE TABLE IF NOT EXISTS public.dq_event_parameter_rules (
    event_name      VARCHAR(100) NOT NULL,
    kpi_event       BOOLEAN      NOT NULL,
    parameter       VARCHAR(100) NOT NULL,
    requirement_id  SMALLINT     NOT NULL REFERENCES dq_requirement (requirement_id),
    PRIMARY KEY (event_name, parameter)
);
