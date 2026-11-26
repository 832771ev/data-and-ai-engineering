-- Data-quality rules per event_name and parameter.
-- Run while connected to the tealium_dq database (see 00_create_database.sql).

CREATE TABLE IF NOT EXISTS public.dq_requirement (
    requirement_id  SMALLINT     PRIMARY KEY,
    code            VARCHAR(20)  NOT NULL UNIQUE,
    description     VARCHAR(200) NOT NULL
);

INSERT INTO dq_requirement (requirement_id, code, description) VALUES
    (1, 'non_nullable',   'Must always be filled'),
    (2, 'required',       'Must be filled for this event'),
    (3, 'if_available',   'May be filled for this event'),
    (4, 'not_applicable', 'May be empty for this event')
ON CONFLICT (requirement_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.dq_event_parameter_rules (
    event_name      VARCHAR(100) NOT NULL,
    kpi_event       BOOLEAN      NOT NULL,
    parameter       VARCHAR(100) NOT NULL,
    requirement_id  SMALLINT     NOT NULL REFERENCES dq_requirement (requirement_id),
    PRIMARY KEY (event_name, parameter)
);

-- Severity per rule. check_dq_rules.py reads this view and stores the severity in
-- dq_check_result at check time, so changing this logic does not rewrite history.
CREATE OR REPLACE VIEW dq_event_parameter_severity AS
SELECT
    p.event_name,
    p.kpi_event,
    p.parameter,
    r.code AS requirement,
    CASE
        WHEN r.code = 'non_nullable'                   THEN 'critical'
        WHEN r.code = 'required'       AND p.kpi_event THEN 'critical'
        WHEN r.code = 'required'                       THEN 'warning'
        WHEN r.code = 'not_applicable' AND p.kpi_event THEN 'warning'
        WHEN r.code = 'not_applicable'                 THEN 'info'
    END AS severity
FROM dq_event_parameter_rules p
JOIN dq_requirement r ON r.requirement_id = p.requirement_id;
