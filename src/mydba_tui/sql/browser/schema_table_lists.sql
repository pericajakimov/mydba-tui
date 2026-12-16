-- Table lists of every schema: the largest tables and the tables behind two findings.
-- Called from: services/schema_details.py → load_schema_details()
-- Columns, in order: kind, schema_name, table_name, engine, table_rows,
--   data_length, index_length, data_free, table_collation, rank_in_schema.
-- kind is 'large' (the 10 biggest base tables by data plus index), 'collation'
-- (tables whose collation differs from the schema default, 20 per schema, biggest
-- first), 'fragmented' (over 100 MB free and over 30 % of data plus index,
-- 20 per schema, most free space first) or 'nopk' (no PRIMARY KEY constraint,
-- 20 per schema, biggest first; the system schemas are left out).
-- Needs window functions (MySQL 8.0, MariaDB 10.2); fails with errno 1064 on
-- MySQL 5.7, and the page then shows the counts of the header statement only.
SELECT
    kind,
    table_schema,
    table_name,
    COALESCE(engine, ''),
    COALESCE(table_rows, 0),
    COALESCE(data_length, 0),
    COALESCE(index_length, 0),
    COALESCE(data_free, 0),
    COALESCE(table_collation, ''),
    ranked
FROM (
    SELECT
        'large' AS kind,
        t.table_schema,
        t.table_name,
        t.engine,
        t.table_rows,
        t.data_length,
        t.index_length,
        t.data_free,
        t.table_collation,
        ROW_NUMBER() OVER (
            PARTITION BY t.table_schema
            ORDER BY COALESCE(t.data_length, 0) + COALESCE(t.index_length, 0) DESC, t.table_name
        ) AS ranked
    FROM
        information_schema.tables t
    WHERE
        t.table_type = 'BASE TABLE'
    UNION ALL
    SELECT
        'collation',
        t.table_schema,
        t.table_name,
        t.engine,
        t.table_rows,
        t.data_length,
        t.index_length,
        t.data_free,
        t.table_collation,
        ROW_NUMBER() OVER (
            PARTITION BY t.table_schema
            ORDER BY COALESCE(t.data_length, 0) + COALESCE(t.index_length, 0) DESC, t.table_name
        )
    FROM
        information_schema.tables t
        JOIN information_schema.schemata sc ON sc.schema_name = t.table_schema
    WHERE
        t.table_type = 'BASE TABLE'
        AND t.table_collation <> sc.default_collation_name
    UNION ALL
    SELECT
        'fragmented',
        t.table_schema,
        t.table_name,
        t.engine,
        t.table_rows,
        t.data_length,
        t.index_length,
        t.data_free,
        t.table_collation,
        ROW_NUMBER() OVER (
            PARTITION BY t.table_schema
            ORDER BY t.data_free DESC, t.table_name
        )
    FROM
        information_schema.tables t
    WHERE
        t.table_type = 'BASE TABLE'
        AND t.data_free > 104857600
        AND t.data_free > 0.3 * (t.data_length + t.index_length)
    UNION ALL
    SELECT
        'nopk',
        t.table_schema,
        t.table_name,
        t.engine,
        t.table_rows,
        t.data_length,
        t.index_length,
        t.data_free,
        t.table_collation,
        ROW_NUMBER() OVER (
            PARTITION BY t.table_schema
            ORDER BY COALESCE(t.data_length, 0) + COALESCE(t.index_length, 0) DESC, t.table_name
        )
    FROM
        information_schema.tables t
        LEFT JOIN information_schema.table_constraints pk
            ON pk.table_schema = t.table_schema AND pk.table_name = t.table_name
            AND pk.constraint_type = 'PRIMARY KEY'
    WHERE
        t.table_type = 'BASE TABLE'
        AND pk.table_name IS NULL
        AND t.table_schema NOT IN ('mysql', 'sys', 'information_schema', 'performance_schema')
) x
WHERE
    (kind = 'large' AND ranked <= 10)
    OR (kind <> 'large' AND ranked <= 20)
ORDER BY
    table_schema,
    FIELD(kind, 'large', 'nopk', 'collation', 'fragmented'),
    ranked
