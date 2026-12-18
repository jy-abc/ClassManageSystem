-- PostgreSQL: IEEE class management views
BEGIN;
SET LOCAL search_path TO public;

-- V1 学生综合信息
CREATE OR REPLACE VIEW v_student_info AS
SELECT s.student_id,s.student_no,s.student_name,s.gender,s.class_position,
       s.enrollment_year,c.class_id,c.class_name,c.college,c.major,t.teacher_name
FROM student s JOIN classinfo c USING (class_id)
JOIN teacher t USING (teacher_id);

-- V2 活动报名统计（取消报名不计入有效人数）
CREATE OR REPLACE VIEW v_activity_statistics AS
SELECT a.activity_id,a.activity_name,c.class_name,a.activity_status,a.max_participants,
       COUNT(r.registration_id) FILTER (WHERE r.registration_status='REGISTERED') AS registered_count,
       COUNT(r.registration_id) FILTER (WHERE r.registration_status='CANCELLED') AS cancelled_count
FROM activity a JOIN classinfo c USING (class_id)
LEFT JOIN activityregistration r USING (activity_id)
GROUP BY a.activity_id,a.activity_name,c.class_name,a.activity_status,a.max_participants;

-- V3 班费收支汇总（分别聚合以避免重复计数）
CREATE OR REPLACE VIEW v_fund_summary AS
WITH i AS (SELECT account_id,SUM(amount) AS total FROM fundincome GROUP BY account_id),
 e AS (SELECT account_id,SUM(amount) AS total FROM fundexpense WHERE approval_status='APPROVED' GROUP BY account_id)
SELECT a.account_id,c.class_name,a.account_name,COALESCE(i.total,0) AS total_income,
       COALESCE(e.total,0) AS approved_expense,a.balance,
       a.balance=COALESCE(i.total,0)-COALESCE(e.total,0) AS balance_correct
FROM fundaccount a JOIN classinfo c USING (class_id)
LEFT JOIN i USING (account_id) LEFT JOIN e USING (account_id);

-- V4 待审批请假（负责教师来自班级，而非尚为空的审批教师字段）
CREATE OR REPLACE VIEW v_pending_leave AS
SELECT l.leave_id,s.student_no,s.student_name,c.class_name,t.teacher_name AS responsible_teacher,
       l.leave_type,l.leave_reason,l.start_time,l.end_time,l.apply_time,l.approval_status
FROM leaverequest l JOIN student s USING (student_id)
JOIN classinfo c USING (class_id) JOIN teacher t ON t.teacher_id=c.teacher_id
WHERE l.approval_status='PENDING';

-- V5 投票结果（保留零票选项，并列名次）
CREATE OR REPLACE VIEW v_vote_results AS
WITH totals AS (
 SELECT v.vote_id,v.vote_title,o.option_id,o.option_name,COUNT(r.vote_record_id) AS votes
 FROM vote v JOIN voteoption o USING (vote_id) LEFT JOIN voterecord r USING (option_id)
 GROUP BY v.vote_id,v.vote_title,o.option_id,o.option_name)
SELECT vote_id,vote_title,option_id,option_name,votes,
       DENSE_RANK() OVER(PARTITION BY vote_id ORDER BY votes DESC) AS vote_rank
FROM totals;
COMMIT;

-- 验证语句：创建完成后可逐条选中执行
SELECT table_name FROM information_schema.views WHERE table_schema='public'
AND table_name IN ('v_student_info','v_activity_statistics','v_fund_summary','v_pending_leave','v_vote_results') ORDER BY table_name;
SELECT * FROM public.v_student_info WHERE class_name='IEEE01' ORDER BY student_no;
SELECT * FROM public.v_activity_statistics ORDER BY activity_id;
SELECT * FROM public.v_fund_summary ORDER BY account_id;
SELECT * FROM public.v_pending_leave ORDER BY leave_id;
SELECT * FROM public.v_vote_results ORDER BY vote_id,vote_rank,option_id;
