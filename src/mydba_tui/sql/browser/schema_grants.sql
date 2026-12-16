-- Global, schema, table, column and routine level privileges for all schemas at once.
-- Called from: services/schema_details.py → load_schema_details()
-- Columns, in order: user, host, grant_level, schema_pattern, object_name,
--   privileges.
-- GLOBAL rows (mysql.user) have no schema_pattern and apply to every schema;
-- SCHEMA rows (mysql.db) carry the db value, which can be a pattern
-- (app\_%); TABLE rows (mysql.tables_priv, views too) and COLUMN rows
-- (mysql.columns_priv, the columns of one table and privilege folded into one
-- row) carry the table name in object_name; PROCEDURE and FUNCTION rows
-- (mysql.procs_priv) carry the routine name. The table, column and routine
-- privilege lists are those of the grant tables; the global and schema lists
-- cover every privilege that applies to the objects of a schema; the global
-- list adds PROCESS, RELOAD, FILE, SUPER and SHUTDOWN, so an account that has all
-- of them can be shown as ALL PRIVILEGES (dynamic privileges are not listed).
-- Requires SELECT on mysql.user, mysql.db, mysql.tables_priv,
-- mysql.columns_priv and mysql.procs_priv.
SELECT
    user,
    host,
    'GLOBAL' AS grant_level,
    NULL AS schema_pattern,
    NULL AS object_name,
    CONCAT_WS(',',
        IF(Select_priv = 'Y', 'SELECT', NULL),
        IF(Insert_priv = 'Y', 'INSERT', NULL),
        IF(Update_priv = 'Y', 'UPDATE', NULL),
        IF(Delete_priv = 'Y', 'DELETE', NULL),
        IF(Create_priv = 'Y', 'CREATE', NULL),
        IF(Drop_priv = 'Y', 'DROP', NULL),
        IF(Grant_priv = 'Y', 'GRANT', NULL),
        IF(References_priv = 'Y', 'REFERENCES', NULL),
        IF(Index_priv = 'Y', 'INDEX', NULL),
        IF(Alter_priv = 'Y', 'ALTER', NULL),
        IF(Create_tmp_table_priv = 'Y', 'CREATE TEMPORARY TABLES', NULL),
        IF(Lock_tables_priv = 'Y', 'LOCK TABLES', NULL),
        IF(Create_view_priv = 'Y', 'CREATE VIEW', NULL),
        IF(Show_view_priv = 'Y', 'SHOW VIEW', NULL),
        IF(Create_routine_priv = 'Y', 'CREATE ROUTINE', NULL),
        IF(Alter_routine_priv = 'Y', 'ALTER ROUTINE', NULL),
        IF(Execute_priv = 'Y', 'EXECUTE', NULL),
        IF(Event_priv = 'Y', 'EVENT', NULL),
        IF(Process_priv = 'Y', 'PROCESS', NULL),
        IF(Reload_priv = 'Y', 'RELOAD', NULL),
        IF(File_priv = 'Y', 'FILE', NULL),
        IF(Super_priv = 'Y', 'SUPER', NULL),
        IF(Shutdown_priv = 'Y', 'SHUTDOWN', NULL),
        IF(Trigger_priv = 'Y', 'TRIGGER', NULL)
    ) AS privileges
FROM
    mysql.user
WHERE
    (Select_priv = 'Y' OR Insert_priv = 'Y' OR Update_priv = 'Y' OR Delete_priv = 'Y' OR Create_priv = 'Y' OR Drop_priv = 'Y' OR Grant_priv = 'Y' OR References_priv = 'Y' OR Index_priv = 'Y' OR Alter_priv = 'Y' OR Create_tmp_table_priv = 'Y' OR Lock_tables_priv = 'Y' OR Create_view_priv = 'Y' OR Show_view_priv = 'Y' OR Create_routine_priv = 'Y' OR Alter_routine_priv = 'Y' OR Execute_priv = 'Y' OR Event_priv = 'Y' OR Process_priv = 'Y' OR Reload_priv = 'Y' OR File_priv = 'Y'
     OR Super_priv = 'Y' OR Shutdown_priv = 'Y' OR Trigger_priv = 'Y')
    AND user != ''
UNION ALL
SELECT
    user,
    host,
    'SCHEMA' AS grant_level,
    db AS schema_pattern,
    NULL AS object_name,
    CONCAT_WS(',',
        IF(Select_priv = 'Y', 'SELECT', NULL),
        IF(Insert_priv = 'Y', 'INSERT', NULL),
        IF(Update_priv = 'Y', 'UPDATE', NULL),
        IF(Delete_priv = 'Y', 'DELETE', NULL),
        IF(Create_priv = 'Y', 'CREATE', NULL),
        IF(Drop_priv = 'Y', 'DROP', NULL),
        IF(Grant_priv = 'Y', 'GRANT', NULL),
        IF(References_priv = 'Y', 'REFERENCES', NULL),
        IF(Index_priv = 'Y', 'INDEX', NULL),
        IF(Alter_priv = 'Y', 'ALTER', NULL),
        IF(Create_tmp_table_priv = 'Y', 'CREATE TEMPORARY TABLES', NULL),
        IF(Lock_tables_priv = 'Y', 'LOCK TABLES', NULL),
        IF(Create_view_priv = 'Y', 'CREATE VIEW', NULL),
        IF(Show_view_priv = 'Y', 'SHOW VIEW', NULL),
        IF(Create_routine_priv = 'Y', 'CREATE ROUTINE', NULL),
        IF(Alter_routine_priv = 'Y', 'ALTER ROUTINE', NULL),
        IF(Execute_priv = 'Y', 'EXECUTE', NULL),
        IF(Event_priv = 'Y', 'EVENT', NULL),
        IF(Trigger_priv = 'Y', 'TRIGGER', NULL)
    ) AS privileges
FROM
    mysql.db
WHERE
    user != ''
UNION ALL
SELECT
    user,
    host,
    'TABLE' AS grant_level,
    db AS schema_pattern,
    table_name AS object_name,
    TRIM(BOTH ',' FROM
        REPLACE(REPLACE(REPLACE(REPLACE(table_priv,
            'Create View', ''),
            'Show view', ''),
            ',,', ','),
            ',,', ',')
    ) AS privileges
FROM
    mysql.tables_priv
WHERE
    user != ''
    AND table_priv != ''
UNION ALL
SELECT
    user,
    host,
    'COLUMN' AS grant_level,
    db AS schema_pattern,
    table_name AS object_name,
    CONCAT(column_priv, ' (', GROUP_CONCAT(column_name ORDER BY column_name SEPARATOR ', '), ')')
        AS privileges
FROM
    mysql.columns_priv
WHERE
    user != ''
GROUP BY
    user,
    host,
    db,
    table_name,
    column_priv
UNION ALL
SELECT
    user,
    host,
    UPPER(routine_type) AS grant_level,
    db AS schema_pattern,
    routine_name AS object_name,
    proc_priv AS privileges
FROM
    mysql.procs_priv
WHERE
    user != ''
    AND proc_priv != ''
ORDER BY
    user,
    host,
    FIELD(grant_level, 'GLOBAL', 'SCHEMA', 'TABLE', 'COLUMN', 'PROCEDURE', 'FUNCTION'),
    schema_pattern,
    object_name
