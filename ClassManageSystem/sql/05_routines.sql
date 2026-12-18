-- PostgreSQL 18 / IEEE class management
BEGIN;
CREATE OR REPLACE PROCEDURE public.sp_register_activity(p_student int,p_activity int)
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE a activity%ROWTYPE; s_class int; n bigint; t timestamp := localtimestamp;
BEGIN
 SELECT * INTO a FROM activity WHERE activity_id=p_activity FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Activity not found'; END IF;
 SELECT class_id INTO s_class FROM student WHERE student_id=p_student;
 IF NOT FOUND OR s_class IS DISTINCT FROM a.class_id THEN RAISE EXCEPTION 'Student not in activity class'; END IF;
 IF a.activity_status IS DISTINCT FROM 'OPEN' OR t NOT BETWEEN a.registration_start AND a.registration_deadline THEN RAISE EXCEPTION 'Registration closed'; END IF;
 IF EXISTS(SELECT 1 FROM activityregistration WHERE student_id=p_student AND activity_id=p_activity AND registration_status='REGISTERED') THEN RAISE EXCEPTION 'Already registered'; END IF;
 SELECT count(*) INTO n FROM activityregistration WHERE activity_id=p_activity AND registration_status='REGISTERED';
 IF n>=a.max_participants THEN RAISE EXCEPTION 'Activity full'; END IF;
 INSERT INTO activityregistration(student_id,activity_id,registration_time,registration_status) VALUES(p_student,p_activity,t,'REGISTERED')
 ON CONFLICT(student_id,activity_id) DO UPDATE SET registration_time=EXCLUDED.registration_time,registration_status='REGISTERED';
END $$;
CREATE OR REPLACE PROCEDURE public.sp_approve_leave(p_leave int,p_teacher int,p_status varchar,p_comment varchar)
LANGUAGE plpgsql SET search_path=public AS $$
BEGIN
 IF p_status IS NULL OR p_status NOT IN ('APPROVED','REJECTED') THEN RAISE EXCEPTION 'Invalid approval status'; END IF;
 UPDATE leaverequest l SET teacher_id=p_teacher,approval_status=p_status,approval_comment=p_comment,approval_time=localtimestamp
 FROM student s JOIN classinfo c USING(class_id)
 WHERE l.leave_id=p_leave AND l.student_id=s.student_id AND c.teacher_id=p_teacher AND l.approval_status='PENDING';
 IF NOT FOUND THEN RAISE EXCEPTION 'Leave not pending, missing, or teacher unauthorized'; END IF;
END $$;
CREATE OR REPLACE PROCEDURE public.sp_cast_vote(p_student int,p_option int)
LANGUAGE plpgsql SET search_path=public AS $$
DECLARE v vote%ROWTYPE; s_class int; n bigint; t timestamp:=localtimestamp;
BEGIN
 SELECT vv.* INTO v FROM vote vv JOIN voteoption o USING(vote_id) WHERE o.option_id=p_option FOR UPDATE OF vv;
 IF NOT FOUND THEN RAISE EXCEPTION 'Option not found'; END IF;
 SELECT class_id INTO s_class FROM student WHERE student_id=p_student;
 IF NOT FOUND OR s_class IS DISTINCT FROM v.class_id THEN RAISE EXCEPTION 'Student not in vote class'; END IF;
 IF v.vote_status IS DISTINCT FROM 'OPEN' OR t NOT BETWEEN v.start_time AND v.end_time THEN RAISE EXCEPTION 'Voting closed'; END IF;
 IF EXISTS(SELECT 1 FROM voterecord WHERE student_id=p_student AND option_id=p_option) THEN RAISE EXCEPTION 'Already voted for option'; END IF;
 SELECT count(*) INTO n FROM voterecord r JOIN voteoption o USING(option_id) WHERE r.student_id=p_student AND o.vote_id=v.vote_id;
 IF n>=v.max_choices THEN RAISE EXCEPTION 'Vote limit reached'; END IF;
 INSERT INTO voterecord(option_id,student_id,vote_time) VALUES(p_option,p_student,t);
END $$;
CREATE OR REPLACE FUNCTION public.fn_fund_balance(p_account int) RETURNS numeric
LANGUAGE sql STABLE SET search_path=public AS $$
 SELECT COALESCE((SELECT sum(amount) FROM fundincome WHERE account_id=p_account),0)-COALESCE((SELECT sum(amount) FROM fundexpense WHERE account_id=p_account AND approval_status='APPROVED'),0) FROM fundaccount WHERE account_id=p_account;
$$;
CREATE OR REPLACE FUNCTION public.fn_attendance_rate(p_student int) RETURNS numeric
LANGUAGE sql STABLE SET search_path=public AS $$
 SELECT round(100.0*count(*) FILTER(WHERE r.attendance_status IN ('PRESENT','LATE'))/NULLIF(count(*),0),2) FROM attendancerecord r JOIN attendancetask t USING(attendance_task_id) WHERE r.student_id=p_student AND t.task_status='CLOSED';
$$;
COMMIT;
-- TEST 1: execute separately
SELECT account_id,balance,fn_fund_balance(account_id) AS calculated_balance,balance=fn_fund_balance(account_id) AS is_correct FROM fundaccount ORDER BY account_id;
SELECT student_id,student_name,fn_attendance_rate(student_id) AS attendance_rate FROM student WHERE student_id IN (1,4,5) ORDER BY student_id;
-- TEST 2: select the whole BEGIN ... ROLLBACK block, or run each statement in same session.
BEGIN;
UPDATE activity SET activity_status='OPEN',registration_start=localtimestamp-interval '2 days',registration_deadline=localtimestamp+interval '1 day',start_time=localtimestamp+interval '2 days',end_time=localtimestamp+interval '3 days' WHERE activity_id=5;
CALL sp_register_activity(9,5);
SELECT * FROM activityregistration WHERE student_id=9 AND activity_id=5;
ROLLBACK;
-- TEST 3
BEGIN;
CALL sp_approve_leave(3,1,'APPROVED','同意请假');
SELECT leave_id,teacher_id,approval_status,approval_comment FROM leaverequest WHERE leave_id=3;
ROLLBACK;
-- TEST 4
BEGIN;
UPDATE vote SET vote_status='OPEN',start_time=localtimestamp-interval '1 day',end_time=localtimestamp+interval '1 day' WHERE vote_id=1;
CALL sp_cast_vote(11,1);
SELECT * FROM voterecord WHERE student_id=11 AND option_id=1;
ROLLBACK;
