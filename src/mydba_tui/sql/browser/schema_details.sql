-- Details of every schema on the server, one row per schema.
-- Called from: services/schema_details.py → load_schema_details()
-- Columns, in order: schema_name, default_character_set, default_collation,
--   default_encryption, options, tables_count, views_count, partitioned_count,
--   rows_total, data_size, index_size, data_free, collation_differs, fragmented,
--   oldest_create, newest_create, latest_update, procedures_count,
--   functions_count, events_count, triggers_count, no_primary_key.
-- Needs MySQL 8.0 (default_encryption, schemata_extensions); the legacy file
-- schema_details_legacy.sql is the same without those two.
-- Sizes and rows are the statistics MySQL keeps (estimates, can be cached for
-- information_schema_stats_expiry seconds). No table is opened.
-- fragmented: free space above 100 MB and above 30 % of data plus index.
-- no_primary_key: base tables with no PRIMARY KEY constraint (checked in
-- table_constraints, not columns.column_key, which also says PRI for a unique
-- NOT NULL key); the system schemas are not counted.
SELECT
    s.schema_name,
    s.default_character_set_name,
    s.default_collation_name,
    s.default_encryption,
    x.options,
    COALESCE(t.tables_count, 0),
    COALESCE(t.views_count, 0),
    COALESCE(t.partitioned_count, 0),
    COALESCE(t.rows_total, 0),
    COALESCE(t.data_size, 0),
    COALESCE(t.index_size, 0),
    COALESCE(t.data_free, 0),
    COALESCE(t.collation_differs, 0),
    COALESCE(t.fragmented, 0),
    t.oldest_create,
    t.newest_create,
    t.latest_update,
    COALESCE(r.procedures_count, 0),
    COALESCE(r.functions_count, 0),
    COALESCE(e.events_count, 0),
    COALESCE(g.triggers_count, 0),
    COALESCE(t.no_primary_key, 0)
FROM
    information_schema.schemata s
    LEFT JOIN information_schema.schemata_extensions x
        ON x.schema_name = s.schema_name
    LEFT JOIN (
        SELECT
            tb.table_schema,
            SUM(tb.table_type = 'BASE TABLE') AS tables_count,
            SUM(tb.table_type IN ('VIEW', 'SYSTEM VIEW')) AS views_count,
            SUM(tb.table_type = 'BASE TABLE'
                AND tb.create_options LIKE '%partitioned%') AS partitioned_count,
            SUM(IF(tb.table_type = 'BASE TABLE', tb.table_rows, 0)) AS rows_total,
            SUM(IF(tb.table_type = 'BASE TABLE', tb.data_length, 0)) AS data_size,
            SUM(IF(tb.table_type = 'BASE TABLE', tb.index_length, 0)) AS index_size,
            SUM(IF(tb.table_type = 'BASE TABLE', tb.data_free, 0)) AS data_free,
            SUM(tb.table_type = 'BASE TABLE'
                AND tb.table_collation <> sc.default_collation_name) AS collation_differs,
            SUM(tb.table_type = 'BASE TABLE'
                AND tb.data_free > 104857600
                AND tb.data_free > 0.3 * (tb.data_length + tb.index_length)) AS fragmented,
            SUM(tb.table_type = 'BASE TABLE' AND pk.table_name IS NULL
                AND tb.table_schema NOT IN
                    ('mysql', 'sys', 'information_schema', 'performance_schema')
            ) AS no_primary_key,
            MIN(IF(tb.table_type = 'BASE TABLE', tb.create_time, NULL)) AS oldest_create,
            MAX(IF(tb.table_type = 'BASE TABLE', tb.create_time, NULL)) AS newest_create,
            MAX(IF(tb.table_type = 'BASE TABLE', tb.update_time, NULL)) AS latest_update
        FROM
            information_schema.tables tb
            JOIN information_schema.schemata sc ON sc.schema_name = tb.table_schema
            LEFT JOIN information_schema.table_constraints pk
                ON pk.table_schema = tb.table_schema AND pk.table_name = tb.table_name
                AND pk.constraint_type = 'PRIMARY KEY'
        GROUP BY
            tb.table_schema
    ) t ON t.table_schema = s.schema_name
    LEFT JOIN (
        SELECT
            routine_schema,
            SUM(routine_type = 'PROCEDURE') AS procedures_count,
            SUM(routine_type = 'FUNCTION') AS functions_count
        FROM
            information_schema.routines
        GROUP BY
            routine_schema
    ) r ON r.routine_schema = s.schema_name
    LEFT JOIN (
        SELECT
            event_schema,
            COUNT(*) AS events_count
        FROM
            information_schema.events
        GROUP BY
            event_schema
    ) e ON e.event_schema = s.schema_name
    LEFT JOIN (
        SELECT
            trigger_schema,
            COUNT(*) AS triggers_count
        FROM
            information_schema.triggers
        GROUP BY
            trigger_schema
    ) g ON g.trigger_schema = s.schema_name
ORDER BY
    s.schema_name
