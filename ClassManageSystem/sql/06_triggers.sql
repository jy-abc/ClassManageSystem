-- PostgreSQL 18: fund balance triggers. Run creation section first.
BEGIN;
SET LOCAL search_path = public;
CREATE OR REPLACE FUNCTION public.tf_check_fund_balance() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE expected numeric;
BEGIN
 SELECT COALESCE((SELECT sum(amount) FROM fundincome WHERE account_id=NEW.account_id),0)
      - COALESCE((SELECT sum(amount) FROM fundexpense WHERE account_id=NEW.account_id AND approval_status='APPROVED'),0)
 INTO expected;
 IF NEW.balance IS DISTINCT FROM expected THEN
   RAISE EXCEPTION 'Balance mismatch: expected %, got %', expected, NEW.balance USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION public.tf_refresh_fund_balance() RETURNS trigger
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE old_id int; new_id int; aid int; expected numeric;
BEGIN
 IF TG_OP <> 'INSERT' THEN old_id := OLD.account_id; END IF;
 IF TG_OP <> 'DELETE' THEN new_id := NEW.account_id; END IF;
 -- Lock affected accounts in consistent order before recomputing.
 PERFORM account_id FROM fundaccount WHERE account_id IN (old_id,new_id) ORDER BY account_id FOR NO KEY UPDATE;
 FOR aid IN SELECT DISTINCT x FROM unnest(ARRAY[old_id,new_id]) AS u(x) WHERE x IS NOT NULL ORDER BY x LOOP
   SELECT COALESCE((SELECT sum(amount) FROM fundincome WHERE account_id=aid),0)
        - COALESCE((SELECT sum(amount) FROM fundexpense WHERE account_id=aid AND approval_status='APPROVED'),0)
   INTO expected;
   UPDATE fundaccount SET balance=expected WHERE account_id=aid;
 END LOOP;
 RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS trg_check_fund_balance ON fundaccount;
CREATE TRIGGER trg_check_fund_balance BEFORE INSERT OR UPDATE OF balance ON fundaccount
FOR EACH ROW EXECUTE FUNCTION public.tf_check_fund_balance();
DROP TRIGGER IF EXISTS trg_fund_income_balance ON fundincome;
CREATE TRIGGER trg_fund_income_balance AFTER INSERT OR UPDATE OR DELETE ON fundincome
FOR EACH ROW EXECUTE FUNCTION public.tf_refresh_fund_balance();
DROP TRIGGER IF EXISTS trg_fund_expense_balance ON fundexpense;
CREATE TRIGGER trg_fund_expense_balance AFTER INSERT OR UPDATE OR DELETE ON fundexpense
FOR EACH ROW EXECUTE FUNCTION public.tf_refresh_fund_balance();
COMMIT;
-- TEST 1: execute through SELECT, capture result, then ROLLBACK.
BEGIN;
CREATE TEMP TABLE test_balance_before ON COMMIT DROP AS SELECT account_id,balance FROM fundaccount WHERE account_id=1;
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time)
SELECT account_id, (SELECT min(user_id) FROM useraccount),100,'触发器测试',localtimestamp FROM test_balance_before;
SELECT a.account_id,b.balance AS before_balance,a.balance AS after_balance,a.balance-b.balance AS change_amount FROM fundaccount a JOIN test_balance_before b USING(account_id);
ROLLBACK;
-- TEST 2: approve a pending expense, compare balance.
BEGIN;
CREATE TEMP TABLE test_expense_before ON COMMIT DROP AS
SELECT e.expense_id,e.account_id,e.amount,a.balance FROM fundexpense e JOIN fundaccount a USING(account_id) WHERE e.approval_status='PENDING' ORDER BY e.expense_id LIMIT 1;
UPDATE fundexpense e SET approval_status='APPROVED' FROM test_expense_before b WHERE e.expense_id=b.expense_id;
SELECT e.expense_id,e.approval_status,b.amount,b.balance AS before_balance,a.balance AS after_balance,b.balance-a.balance AS deducted FROM test_expense_before b JOIN fundaccount a USING(account_id) JOIN fundexpense e ON e.expense_id=b.expense_id;
ROLLBACK;
-- TEST 3: direct invalid balance update must fail without changing data.
DO $$
BEGIN
 UPDATE fundaccount SET balance=balance+1 WHERE account_id=1;
 IF NOT FOUND THEN RAISE EXCEPTION 'FAIL: account missing'; END IF;
 RAISE EXCEPTION 'FAIL: invalid balance accepted';
EXCEPTION WHEN check_violation THEN
 RAISE NOTICE 'PASS: inconsistent balance rejected';
END $$;
SELECT account_id,balance,fn_fund_balance(account_id) AS calculated_balance,balance=fn_fund_balance(account_id) AS is_correct FROM fundaccount ORDER BY account_id;
