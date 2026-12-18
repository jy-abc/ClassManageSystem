-- PostgreSQL: IEEE class management, read-only business queries
-- Q1 班级学生名单：筛选、排序
SELECT student_no, student_name, gender, class_position
FROM student s JOIN classinfo c USING (class_id)
WHERE c.class_name = 'IEEE01' ORDER BY student_no;

-- Q2 班级人数及负责教师：多表连接、分组
SELECT c.class_name, t.teacher_name, COUNT(s.student_id) AS student_count
FROM classinfo c JOIN teacher t USING (teacher_id)
LEFT JOIN student s USING (class_id)
GROUP BY c.class_id, c.class_name, t.teacher_name ORDER BY c.class_name;

-- Q3 活动有效报名人数：外连接、条件聚合
SELECT a.activity_name, c.class_name, a.max_participants,
 COUNT(r.registration_id) FILTER (WHERE r.registration_status='REGISTERED') AS registered_count
FROM activity a JOIN classinfo c USING (class_id)
LEFT JOIN activityregistration r USING (activity_id)
GROUP BY a.activity_id, a.activity_name, c.class_name, a.max_participants ORDER BY a.activity_id;

-- Q4 已有签到记录的活动出勤率（迟到计入出勤）
SELECT a.activity_name, COUNT(*) AS recorded_count,
 COUNT(*) FILTER (WHERE r.attendance_status='PRESENT') AS present_count,
 COUNT(*) FILTER (WHERE r.attendance_status='LATE') AS late_count,
 COUNT(*) FILTER (WHERE r.attendance_status='ABSENT') AS absent_count,
 ROUND(100.0 * COUNT(*) FILTER (WHERE r.attendance_status IN ('PRESENT','LATE')) / COUNT(*),2) AS attendance_pct
FROM activity a JOIN attendancetask t USING (activity_id)
JOIN attendancerecord r USING (attendance_task_id)
GROUP BY a.activity_id, a.activity_name ORDER BY a.activity_id;

-- Q5 班费收支：先分别聚合，避免收入与支出连接导致重复计算
WITH i AS (SELECT account_id,SUM(amount) AS total FROM fundincome GROUP BY account_id),
 e AS (SELECT account_id,SUM(amount) AS total FROM fundexpense WHERE approval_status='APPROVED' GROUP BY account_id)
SELECT c.class_name, COALESCE(i.total,0) AS income, COALESCE(e.total,0) AS approved_expense,
 a.balance, a.balance=COALESCE(i.total,0)-COALESCE(e.total,0) AS balance_correct
FROM fundaccount a JOIN classinfo c USING (class_id)
LEFT JOIN i USING (account_id) LEFT JOIN e USING (account_id) ORDER BY c.class_name;

-- Q6 查询尚未阅读指定通知的本班学生：相关子查询
SELECT n.notice_title,s.student_no,s.student_name
FROM notice n JOIN student s USING (class_id)
WHERE n.notice_id=1 AND NOT EXISTS (
 SELECT 1 FROM noticeread r WHERE r.notice_id=n.notice_id AND r.user_id=s.user_id)
ORDER BY s.student_no;

-- Q7 待审批请假申请：多表连接、筛选
SELECT s.student_name,c.class_name,l.leave_type,l.start_time,l.end_time,l.approval_status
FROM leaverequest l JOIN student s USING (student_id) JOIN classinfo c USING (class_id)
WHERE l.approval_status='PENDING' ORDER BY l.start_time;

-- Q8 投票结果：外连接、分组统计、排名
WITH totals AS (
 SELECT v.vote_id,v.vote_title,o.option_id,o.option_name,COUNT(r.vote_record_id) AS votes
 FROM vote v JOIN voteoption o USING (vote_id) LEFT JOIN voterecord r USING (option_id)
 GROUP BY v.vote_id,v.vote_title,o.option_id,o.option_name)
SELECT vote_title,option_name,votes,DENSE_RANK() OVER(PARTITION BY vote_id ORDER BY votes DESC) AS vote_rank
FROM totals ORDER BY vote_id,vote_rank,option_id;

-- Q9 查询缺勤至少两次的学生：HAVING
SELECT s.student_no,s.student_name,COUNT(*) AS absent_count
FROM student s JOIN attendancerecord r USING (student_id)
WHERE r.attendance_status='ABSENT'
GROUP BY s.student_id,s.student_no,s.student_name HAVING COUNT(*)>=2
ORDER BY absent_count DESC,s.student_no;
