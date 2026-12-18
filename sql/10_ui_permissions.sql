BEGIN;
CREATE OR REPLACE PROCEDURE public.sp_approve_leave(p_leave int,p_teacher int,p_status varchar,p_comment varchar)
LANGUAGE plpgsql SET search_path=public AS $$
BEGIN
 IF p_status IS NULL OR p_status NOT IN ('APPROVED','REJECTED') THEN RAISE EXCEPTION 'Invalid approval status'; END IF;
 UPDATE leaverequest l SET teacher_id=p_teacher,approval_status=p_status,approval_comment=p_comment,approval_time=localtimestamp
 FROM student s JOIN classinfo c USING(class_id)
 WHERE l.leave_id=p_leave AND l.student_id=s.student_id AND (c.teacher_id=p_teacher OR EXISTS(SELECT 1 FROM teacher t WHERE t.teacher_id=p_teacher AND t.teacher_type='辅导员')) AND l.approval_status='PENDING';
 IF NOT FOUND THEN RAISE EXCEPTION 'Leave not pending, missing, or teacher unauthorized'; END IF;
END $$;

COMMIT;
