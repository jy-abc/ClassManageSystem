BEGIN;
ALTER TABLE fundexpense ADD COLUMN IF NOT EXISTS budget_id integer;
CREATE UNIQUE INDEX IF NOT EXISTS uq_budget_account ON fundbudget(budget_id,account_id);
DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='fk_expense_budget_account' AND conrelid='fundexpense'::regclass) THEN ALTER TABLE fundexpense ADD CONSTRAINT fk_expense_budget_account FOREIGN KEY(budget_id,account_id) REFERENCES fundbudget(budget_id,account_id); END IF; END $$;
CREATE OR REPLACE FUNCTION refresh_budget_extension() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE oldid int; newid int; delta numeric; bid int;
BEGIN
 IF TG_OP <> 'INSERT' AND OLD.approval_status='APPROVED' THEN oldid:=OLD.budget_id; END IF;
 IF TG_OP <> 'DELETE' AND NEW.approval_status='APPROVED' THEN newid:=NEW.budget_id; END IF;
 IF TG_OP <> 'DELETE' AND NEW.budget_id IS NOT NULL THEN
 IF NOT EXISTS(SELECT 1 FROM fundbudget WHERE budget_id=NEW.budget_id AND account_id=NEW.account_id AND NEW.expense_time::date BETWEEN start_date AND end_date) THEN RAISE EXCEPTION 'Invalid budget or date'; END IF;
 END IF;
 FOR bid IN SELECT DISTINCT x FROM unnest(ARRAY[oldid,newid]) x WHERE x IS NOT NULL ORDER BY x LOOP
 delta:=0;
 IF bid=oldid THEN delta:=delta-OLD.amount; END IF;
 IF bid=newid THEN delta:=delta+NEW.amount; END IF;
 UPDATE fundbudget SET used_amount=used_amount+delta WHERE budget_id=bid;
 END LOOP;
 RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS trg_budget_extension ON fundexpense;
CREATE TRIGGER trg_budget_extension AFTER INSERT OR UPDATE OR DELETE ON fundexpense FOR EACH ROW EXECUTE FUNCTION refresh_budget_extension();
CREATE OR REPLACE FUNCTION finalize_attendance(ids int[]) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 WITH closed AS (UPDATE attendancetask t SET task_status='CLOSED' FROM activity a WHERE a.activity_id=t.activity_id AND a.class_id=ANY(ids) AND t.task_status='OPEN' AND t.checkin_end<localtimestamp RETURNING t.attendance_task_id,t.activity_id)
 INSERT INTO attendancerecord(attendance_task_id,student_id,attendance_status,remark) SELECT c.attendance_task_id,r.student_id,'ABSENT','自动缺勤判定' FROM closed c JOIN activityregistration r USING(activity_id) WHERE r.registration_status='REGISTERED' ON CONFLICT(attendance_task_id,student_id) DO NOTHING;
END $$;
COMMIT;
