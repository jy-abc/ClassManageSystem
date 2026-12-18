-- PostgreSQL: run each numbered block separately in pgAdmin.
-- Requires 01–06. Use a dedicated query session, no concurrent test writes.
-- 1A: COMMIT. Remove only this script's dedicated test marker on reruns.
BEGIN;
DELETE FROM fundincome WHERE account_id=1 AND income_source='__IEEE_TX_TEST_07__';
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time)
VALUES (1,1,100,'__IEEE_TX_TEST_07__',LOCALTIMESTAMP);
COMMIT;
-- 1B: verify after commit (can also run in a new query window).
SELECT v.account_id,v.balance,fn_fund_balance(v.account_id) AS calculated_balance,
       v.balance_correct, (SELECT count(*) FROM fundincome WHERE account_id=1 AND income_source='__IEEE_TX_TEST_07__') AS committed_rows
FROM v_fund_summary v WHERE v.account_id=1;
-- 1C: cleanup committed test data.
BEGIN;
DELETE FROM fundincome WHERE account_id=1 AND income_source='__IEEE_TX_TEST_07__';
COMMIT;
-- 2A: ROLLBACK, capture temporary change.
BEGIN;
CREATE TEMP TABLE tx_before ON COMMIT DROP AS SELECT account_id,balance FROM fundaccount WHERE account_id=1;
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time)
VALUES (1,1,50,'__IEEE_TX_ROLLBACK_07__',LOCALTIMESTAMP);
SELECT b.balance AS before_balance,a.balance AS temporary_balance,a.balance-b.balance AS change_amount FROM fundaccount a JOIN tx_before b USING(account_id);
-- 2B: run separately after inspecting 2A.
ROLLBACK;
SELECT account_id,balance,fn_fund_balance(account_id) AS calculated_balance,
 (SELECT count(*) FROM fundincome WHERE income_source='__IEEE_TX_ROLLBACK_07__') AS remaining_rows
FROM fundaccount WHERE account_id=1;
-- 3A: savepoint and valid operation.
BEGIN;
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time)
VALUES (1,1,60,'__IEEE_TX_SAVEPOINT_07__',LOCALTIMESTAMP);
SAVEPOINT before_invalid;
-- 3B: run this statement alone; expected SQLSTATE 23514.
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time)
VALUES (1,1,-10,'__IEEE_TX_INVALID_07__',LOCALTIMESTAMP);
-- 3C: run separately in SAME query window after error.
ROLLBACK TO SAVEPOINT before_invalid;
SELECT a.balance,fn_fund_balance(a.account_id) AS calculated_balance,
 (SELECT count(*) FROM fundincome WHERE income_source='__IEEE_TX_SAVEPOINT_07__') AS valid_rows,
 (SELECT count(*) FROM fundincome WHERE income_source='__IEEE_TX_INVALID_07__') AS invalid_rows
FROM fundaccount a WHERE a.account_id=1;
-- 3D: rollback outer transaction to preserve initial data.
ROLLBACK;
-- 4: final consistency check.
SELECT * FROM v_fund_summary ORDER BY account_id;
SELECT count(*) AS remaining_test_rows FROM fundincome WHERE income_source IN ('__IEEE_TX_TEST_07__','__IEEE_TX_ROLLBACK_07__','__IEEE_TX_SAVEPOINT_07__','__IEEE_TX_INVALID_07__');
