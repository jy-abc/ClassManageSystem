BEGIN;
SET LOCAL search_path TO public;
DO $$
DECLARE t record; n bigint;
BEGIN
 FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='public' LOOP
  EXECUTE format('SELECT count(*) FROM public.%I',t.tablename) INTO n;
  IF n>0 THEN RAISE EXCEPTION 'Table % is not empty',t.tablename; END IF;
 END LOOP;
END $$;
INSERT INTO role(role_id,role_name,role_description) VALUES (1,'STUDENT','普通学生'),(2,'MONITOR','班干部'),(3,'TEACHER','教师'),(4,'ADMIN','管理员');
INSERT INTO useraccount(user_id,role_id,username,password_hash,created_at)
SELECT i, CASE WHEN i>60 THEN 3 WHEN i IN (1,31) THEN 2 ELSE 1 END,
 'demo_'||i,'DISABLED_DEMO_ACCOUNT',timestamp '2026-09-01' FROM generate_series(1,70) i;
INSERT INTO teacher(teacher_id,user_id,teacher_no,teacher_name,teacher_type,department)
SELECT i,60+i,'T'||i,'测试教师'||i,CASE WHEN i<=2 THEN '辅导员' ELSE '专业教师' END,'人工智能学院' FROM generate_series(1,10) i;
INSERT INTO classinfo(class_id,teacher_id,class_name,major,grade,college)
SELECT i,i,'IEEE'||lpad(i::text,2,'0'),'计算机科学与技术',2024,'人工智能学院' FROM generate_series(1,2) i;
INSERT INTO student(student_id,user_id,class_id,student_no,student_name,gender,class_position,enrollment_year)
SELECT i,i,1+(i-1)/30,'2024DEMO'||lpad(i::text,3,'0'),'测试学生'||i,CASE WHEN i%2=0 THEN '女' ELSE '男' END,CASE WHEN i IN (1,31) THEN '班长' ELSE '普通学生' END,2024 FROM generate_series(1,60) i;
INSERT INTO activitycategory(category_id,category_name) VALUES (1,'学术交流'),(2,'志愿服务'),(3,'文体活动'),(4,'班级会议'),(5,'社会实践');
INSERT INTO activity(activity_id,class_id,category_id,user_id,activity_name,location,start_time,end_time,registration_start,registration_deadline,max_participants,activity_status)
SELECT i,1+(i-1)%2,1+(i-1)%5,61+(i-1)%2,'班级活动'||i,'教学楼',timestamp '2026-10-01 10:00'+i*interval '1 day',timestamp '2026-10-01 12:00'+i*interval '1 day',timestamp '2026-09-20',timestamp '2026-10-01'+i*interval '1 day',30,CASE WHEN i<=4 THEN 'COMPLETED' ELSE 'OPEN' END FROM generate_series(1,8) i;
INSERT INTO activityregistration(student_id,activity_id,registration_time,registration_status)
SELECT ((a-1)%2)*30+s,a,timestamp '2026-09-25',CASE WHEN s=8 THEN 'CANCELLED' ELSE 'REGISTERED' END FROM generate_series(1,8) a CROSS JOIN LATERAL generate_series(1,CASE WHEN a<=4 THEN 8 ELSE 7 END) s;
INSERT INTO attendancetask(attendance_task_id,activity_id,attendance_name,checkin_start,checkin_end,task_status)
SELECT activity_id,activity_id,'活动签到'||activity_id,start_time-interval '15 minutes',start_time+interval '15 minutes',CASE WHEN activity_id<=4 THEN 'CLOSED' ELSE 'OPEN' END FROM activity;
-- Historical attendance for completed activities, including unregistered walk-ins.
INSERT INTO attendancerecord(attendance_task_id,student_id,checkin_time,attendance_status)
SELECT a,((a-1)%2)*30+s,CASE WHEN s%5=0 OR s=8 THEN NULL WHEN s%4=0 THEN t.checkin_end+interval '5 minutes' ELSE t.checkin_start+interval '5 minutes' END,CASE WHEN s%5=0 OR s=8 THEN 'ABSENT' WHEN s%4=0 THEN 'LATE' ELSE 'PRESENT' END FROM generate_series(1,4) a CROSS JOIN generate_series(1,30) s JOIN attendancetask t ON t.attendance_task_id=a;
INSERT INTO activitysummary(activity_id,summary_title,summary_content,actual_participants,created_at)
SELECT a.activity_id,'活动总结'||a.activity_id,'测试活动总结', (SELECT count(*) FROM attendancerecord r WHERE r.attendance_task_id=a.activity_id AND r.attendance_status IN ('PRESENT','LATE')),a.end_time+interval '1 hour' FROM activity a WHERE a.activity_id<=4;
INSERT INTO fundaccount(account_id,class_id,account_name,account_status,created_at) SELECT i,i,'班费账户'||i,'ACTIVE',timestamp '2026-09-01' FROM generate_series(1,2) i;
INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time) SELECT 1+(i-1)%2,CASE WHEN i%2=1 THEN 1 ELSE 31 END,100,'班费缴纳',timestamp '2026-09-02'+i*interval '1 day' FROM generate_series(1,20) i;
INSERT INTO fundexpense(account_id,user_id,amount,expense_purpose,expense_time,approval_status) SELECT 1+(i-1)%2,CASE WHEN i%2=1 THEN 1 ELSE 31 END,20+i,'活动物资',timestamp '2026-10-02'+i*interval '1 day',CASE WHEN i%3=0 THEN 'PENDING' WHEN i%5=0 THEN 'REJECTED' ELSE 'APPROVED' END FROM generate_series(1,15) i;
UPDATE fundaccount a SET balance=(SELECT coalesce(sum(amount),0) FROM fundincome WHERE account_id=a.account_id)-(SELECT coalesce(sum(amount),0) FROM fundexpense WHERE account_id=a.account_id AND approval_status='APPROVED');
INSERT INTO fundbudget(account_id,user_id,budget_name,budget_amount,used_amount,start_date,end_date,budget_status) SELECT a.account_id,CASE WHEN a.account_id=1 THEN 1 ELSE 31 END,'预算'||i,500,CASE WHEN i=1 THEN (SELECT coalesce(sum(amount),0) FROM fundexpense WHERE account_id=a.account_id AND approval_status='APPROVED') ELSE 0 END,date '2026-10-01',date '2026-12-31','ACTIVE' FROM fundaccount a CROSS JOIN generate_series(1,3) i;
INSERT INTO notice(notice_id,class_id,user_id,notice_title,notice_content,notice_type,publish_time,notice_status) SELECT i,1+(i-1)%2,61+(i-1)%2,'班级通知'||i,'测试通知内容','GENERAL',timestamp '2026-10-01'+i*interval '1 day','PUBLISHED' FROM generate_series(1,10) i;
INSERT INTO noticeread(notice_id,user_id,read_time) SELECT n.notice_id,(n.class_id-1)*30+s,n.publish_time+interval '1 hour' FROM notice n CROSS JOIN generate_series(1,6) s;
INSERT INTO leaverequest(student_id,teacher_id,leave_type,leave_reason,start_time,end_time,apply_time,approval_status,approval_comment,approval_time) SELECT i+CASE WHEN i%2=0 THEN 30 ELSE 0 END,CASE WHEN i%3=0 THEN NULL WHEN i%2=0 THEN 2 ELSE 1 END,'事假','测试请假原因',timestamp '2026-11-10'+i*interval '1 day',timestamp '2026-11-11'+i*interval '1 day',timestamp '2026-11-01',CASE WHEN i%3=0 THEN 'PENDING' WHEN i%3=1 THEN 'APPROVED' ELSE 'REJECTED' END,CASE WHEN i%3=0 THEN NULL ELSE '测试审批意见' END,CASE WHEN i%3=0 THEN NULL ELSE timestamp '2026-11-02' END FROM generate_series(1,10) i;
INSERT INTO vote(vote_id,class_id,user_id,vote_title,start_time,end_time,max_choices,vote_status) SELECT i,1+(i-1)%2,61+(i-1)%2,'评优投票'||i,timestamp '2026-11-01',timestamp '2026-11-10',1,'CLOSED' FROM generate_series(1,4) i;
INSERT INTO voteoption(option_id,vote_id,option_name) SELECT (v-1)*3+s,v,'候选人'||s FROM generate_series(1,4) v CROSS JOIN generate_series(1,3) s;
INSERT INTO voterecord(option_id,student_id,vote_time) SELECT (v-1)*3+1+(s-1)%3,((v-1)%2)*30+s,timestamp '2026-11-05' FROM generate_series(1,4) v CROSS JOIN generate_series(1,10) s;
-- Synchronize identity sequences after explicit identifiers.
DO $$
DECLARE r record; mx bigint;
BEGIN
 FOR r IN SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND is_identity='YES' LOOP
 EXECUTE format('SELECT max(%I) FROM public.%I',r.column_name,r.table_name) INTO mx;
 IF mx IS NOT NULL THEN PERFORM setval(pg_get_serial_sequence(format('public.%I',r.table_name),r.column_name),mx,true); END IF;
 END LOOP;
END $$;
COMMIT;
