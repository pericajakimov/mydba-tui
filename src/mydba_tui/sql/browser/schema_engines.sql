-- Storage engines per schema (base tables only).
-- Called from: services/schema_details.py → load_schema_details()
-- Columns, in order: schema_name, engine, tables_count, total_size.
-- One row per schema and engine, largest first within a schema.
SELECT
    table_schema,
    COALESCE(engine, ''),
    COUNT(*),
    SUM(data_length + index_length)
FROM
    information_schema.tables
WHERE
    table_type = 'BASE TABLE'
GROUP BY
    table_schema,
    engine
ORDER BY
    table_schema,
    SUM(data_length + index_length) DESC
