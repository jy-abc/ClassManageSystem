-- IEEE 班级事务与活动管理平台：业务索引
BEGIN;
CREATE INDEX IF NOT EXISTS idx_student_class ON public.student(class_id);
CREATE INDEX IF NOT EXISTS idx_activity_class_status ON public.activity(class_id, activity_status);
CREATE INDEX IF NOT EXISTS idx_registration_activity ON public.activityregistration(activity_id);
CREATE INDEX IF NOT EXISTS idx_attendance_student ON public.attendancerecord(student_id);
CREATE INDEX IF NOT EXISTS idx_income_account ON public.fundincome(account_id);
CREATE INDEX IF NOT EXISTS idx_expense_account_status ON public.fundexpense(account_id, approval_status);
CREATE INDEX IF NOT EXISTS idx_notice_class ON public.notice(class_id);
CREATE INDEX IF NOT EXISTS idx_leave_student_status ON public.leaverequest(student_id, approval_status);
COMMIT;

SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname = 'public' AND indexname IN (
'idx_student_class','idx_activity_class_status','idx_registration_activity',
'idx_attendance_student','idx_income_account','idx_expense_account_status',
'idx_notice_class','idx_leave_student_status') ORDER BY tablename, indexname;

ANALYZE public.student;
EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM public.student WHERE class_id = 1;
