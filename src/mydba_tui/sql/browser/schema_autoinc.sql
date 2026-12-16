-- Auto increment columns that used 80 % or more of their range.
-- Called from: services/schema_details.py → load_schema_details()
-- Columns, in order: schema_name, table_name, column_name, column_type,
--   next_value, max_value.
-- max_value is the largest value the column type holds (signed or unsigned
-- from column_type); types without a limit (float, double, decimal) are left
-- out. The next value is the value the next insert gets. Highest usage first.
SELECT
    table_schema,
    table_name,
    column_name,
    column_type,
    next_value,
    max_value
FROM (
    SELECT
        c.table_schema,
        c.table_name,
        c.column_name,
        c.column_type,
        t.auto_increment AS next_value,
        CASE LOWER(c.data_type)
            WHEN 'tinyint' THEN IF(c.column_type LIKE '%unsigned%', 255, 127)
            WHEN 'smallint' THEN IF(c.column_type LIKE '%unsigned%', 65535, 32767)
            WHEN 'mediumint' THEN IF(c.column_type LIKE '%unsigned%', 16777215, 8388607)
            WHEN 'int' THEN IF(c.column_type LIKE '%unsigned%', 4294967295, 2147483647)
            WHEN 'bigint' THEN IF(c.column_type LIKE '%unsigned%',
                CAST('18446744073709551615' AS DECIMAL(20, 0)), 9223372036854775807)
        END AS max_value
    FROM
        information_schema.columns c
        JOIN information_schema.tables t
            ON t.table_schema = c.table_schema AND t.table_name = c.table_name
    WHERE
        c.extra LIKE '%auto_increment%'
        AND t.table_type = 'BASE TABLE'
        AND t.auto_increment IS NOT NULL
) x
WHERE
    max_value IS NOT NULL
    AND next_value >= 0.8 * max_value
ORDER BY
    next_value / max_value DESC
