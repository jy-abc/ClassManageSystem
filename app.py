import psycopg
import os
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, abort
from werkzeug.security import check_password_hash
from db import get_db
import secrets
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY') or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
app.json.ensure_ascii = False
ROLES = {'STUDENT':'普通学生','MONITOR':'班干部','TEACHER':'教师','ADMIN':'管理员'}

def roles_required(*roles):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            if roles and session.get('role') not in roles:
                abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorate

def csrf_token():
    if 'csrf' not in session:
        session['csrf'] = secrets.token_hex(32)
    return session['csrf']
app.jinja_env.globals['csrf_token'] = csrf_token

def verify_csrf():
    if not secrets.compare_digest(session.get('csrf',''), request.form.get('csrf','')) or not session.get('csrf'):
        abort(400)

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        verify_csrf()
        with get_db() as conn:
            user = conn.execute('SELECT u.user_id,u.username,u.password_hash,u.account_status,r.role_name FROM useraccount u JOIN role r ON r.role_id=u.role_id WHERE u.username=%s', (request.form.get('username','').strip(),)).fetchone()
        if user and user['account_status']=='ACTIVE' and user['role_name'] in ROLES and check_password_hash(user['password_hash'],request.form.get('password','')):
            session.clear()
            session.update(user_id=user['user_id'],username=user['username'],role=user['role_name'])
            return redirect(url_for('index'))
        flash('账号或密码错误，或账号不可用。')
    return render_template('login.html')

def identity(conn):
    uid = session['user_id']
    role = session['role']
    if role in ('STUDENT','MONITOR'):
        person = conn.execute('SELECT student_id, student_name AS name, class_id FROM student WHERE user_id=%s',(uid,)).fetchone()
        ids = [person['class_id']] if person else []
    elif role == 'TEACHER':
        person = conn.execute('SELECT teacher_id, teacher_name AS name, teacher_type FROM teacher WHERE user_id=%s',(uid,)).fetchone()
        ids = [r['class_id'] for r in conn.execute('SELECT class_id FROM classinfo WHERE teacher_id=%s',(person['teacher_id'],)).fetchall()] if person else []
    else:
        person = None
        ids = [r['class_id'] for r in conn.execute('SELECT class_id FROM classinfo').fetchall()]
    if role == 'TEACHER' and person and person['teacher_type']=='辅导员':
        ids = [r['class_id'] for r in conn.execute('SELECT class_id FROM classinfo').fetchall()]
    names = conn.execute('SELECT class_name FROM classinfo WHERE class_id=ANY(%s::int[]) ORDER BY class_id',(ids,)).fetchall()
    return person, ids, '、'.join(r['class_name'] for r in names) or '暂无关联班级'

@app.route('/')
@roles_required()
def index():
    role = session['role']
    with get_db() as conn:
        person, ids, classes = identity(conn)
        def count(sql, args):
            return conn.execute(sql,args).fetchone()['n']
        students = count('SELECT count(*) AS n FROM student WHERE class_id=ANY(%s::int[])',(ids,))
        activities = count('SELECT count(*) AS n FROM activity WHERE class_id=ANY(%s::int[])',(ids,))
        if role == 'STUDENT' or (role=='MONITOR' and request.args.get('space')=='personal'):
            registrations = count("SELECT count(*) AS n FROM activityregistration r JOIN activity a ON a.activity_id=r.activity_id WHERE r.student_id=%s AND a.class_id=ANY(%s::int[]) AND r.registration_status='REGISTERED'",(person['student_id'] if person else None,ids))
            unread = count("SELECT count(*) AS n FROM notice n WHERE n.class_id=ANY(%s::int[]) AND n.notice_status='PUBLISHED' AND NOT EXISTS (SELECT 1 FROM noticeread r WHERE r.notice_id=n.notice_id AND r.user_id=%s)",(ids,session['user_id']))
            metrics = [('本班人数',students),('我的报名',registrations),('未读通知',unread)]
        elif role == 'MONITOR':
            balance = conn.execute('SELECT coalesce(sum(balance),0) AS n FROM fundaccount WHERE class_id=ANY(%s::int[])',(ids,)).fetchone()['n']
            metrics = [('本班人数',students),('本班活动',activities),('班费余额（元）',balance)]
        else:
            pending = count("SELECT count(*) AS n FROM leaverequest l JOIN student s ON s.student_id=l.student_id WHERE s.class_id=ANY(%s::int[]) AND l.approval_status='PENDING'",(ids,))
            expenses = count("SELECT count(*) AS n FROM fundexpense e JOIN fundaccount f ON f.account_id=e.account_id WHERE f.class_id=ANY(%s::int[]) AND e.approval_status='PENDING'",(ids,))
            metrics = [('负责班级' if role=='TEACHER' else '全部班级',len(ids)),('学生人数',students),('待审批事项',pending+expenses)]
    return render_template('dashboard.html', metrics=metrics, active='home', display_name=person['name'] if person else session['username'], classes=classes, shortcuts=ROLE_SHORTCUTS['STUDENT' if role=='MONITOR' and request.args.get('space')=='personal' else role])

ROLE_SHORTCUTS = {
 'STUDENT': [('activities','活动报名'),('attendance','活动签到'),('leave','提交请假'),('votes','参与投票')],
 'MONITOR': [('activities','发布活动'),('attendance','签到管理'),('funds','班费登记'),('notices','发布通知')],
 'TEACHER': [('classes','班级管理'),('leave','请假审批'),('funds','支出审批'),('activities','活动管理')],
 'ADMIN': [('classes','班级管理'),('activities','活动管理'),('funds','班费管理'),('leave','请假管理')]
}

MODULES = {'classes':'班级管理','activities':'活动管理','attendance':'签到管理',
           'funds':'班费管理','notices':'通知公告','leave':'请假管理','votes':'班级投票'}

@app.context_processor
def shared_layout():
    role=session.get('role'); unread=0; pending_leave=0; pending_fund=0; label=ROLES.get(role,'')
    if role:
        with get_db() as conn:
            person,ids,_=identity(conn)
            if role=='TEACHER' and person: label='辅导员' if person['teacher_type']=='辅导员' else '班主任'
            unread=conn.execute("SELECT count(*) AS n FROM notice n WHERE n.class_id=ANY(%s::int[]) AND n.notice_status='PUBLISHED' AND NOT EXISTS(SELECT 1 FROM noticeread r WHERE r.notice_id=n.notice_id AND r.user_id=%s)",(ids,session['user_id'])).fetchone()['n']
            if role=='TEACHER':
                unread=0
                pending_leave=conn.execute("SELECT count(*) AS n FROM leaverequest l JOIN student s USING(student_id) WHERE s.class_id=ANY(%s::int[]) AND l.approval_status='PENDING'",(ids,)).fetchone()['n']
                pending_fund=conn.execute("SELECT count(*) AS n FROM fundexpense e JOIN fundaccount f USING(account_id) WHERE f.class_id=ANY(%s::int[]) AND e.approval_status='PENDING'",(ids,)).fetchone()['n']
    return dict(modules={k:v for k,v in MODULES.items() if not (role=='STUDENT' and k=='funds') and not (role=='MONITOR' and k=='leave')},pending_leave=pending_leave,pending_fund=pending_fund,role_name=label,unread=unread,personal=request.args.get('space')=='personal' or role=='STUDENT')

@app.route('/module/<name>')
@roles_required()
def module_page(name):
    if name not in MODULES:
        abort(404)
    if name in ('activities','attendance','funds','notices','leave','votes'):
        return redirect(url_for(name))
    if name == 'classes':
        return redirect(url_for('class_list'))
    return render_template('module.html', active=name, page_title=MODULES[name])

@app.get('/classes')
@roles_required()
def class_list():
    q = request.args.get('q', '').strip()[:100]
    with get_db() as conn:
        person, ids, _ = identity(conn)
        classes = conn.execute('SELECT c.*, t.teacher_name FROM classinfo c JOIN teacher t USING (teacher_id) WHERE c.class_id=ANY(%s::int[]) ORDER BY c.class_id', (ids,)).fetchall()
        students = conn.execute("SELECT * FROM v_student_info WHERE class_id=ANY(%s::int[]) AND (strpos(lower(student_name),lower(%s))>0 OR strpos(lower(student_no),lower(%s))>0) ORDER BY class_id,student_no", (ids,q,q)).fetchall()
    return render_template('classes.html', active='classes', classes=classes, students=students, q=q, person=person, can_edit=session['role'] in ('TEACHER','ADMIN'))

@app.route('/classes/student/<int:sid>/edit', methods=['GET','POST'])
@roles_required('TEACHER','ADMIN')
def edit_student(sid):
    with get_db() as conn:
        _, ids, _ = identity(conn)
        student = conn.execute('SELECT * FROM student WHERE student_id=%s AND class_id=ANY(%s::int[])', (sid,ids)).fetchone()
        if not student:
            abort(404)
        error = None
        if request.method == 'POST':
            verify_csrf()
            name = request.form.get('student_name','').strip()
            gender = request.form.get('gender','')
            position = request.form.get('class_position','').strip()
            if not name or len(name)>50 or gender not in ('','男','女') or len(position)>30:
                error = '请检查姓名、性别及职务。'
            else:
                result = conn.execute('UPDATE student SET student_name=%s,gender=%s,class_position=%s WHERE student_id=%s AND class_id=ANY(%s::int[])', (name,gender or None,position or None,sid,ids))
                if result.rowcount != 1:
                    abort(404)
                return redirect(url_for('class_list', saved=1))
    return render_template('student_edit.html', active='classes', student=student, error=error)

@app.post('/logout')
@roles_required()
def logout():
    verify_csrf()
    session.clear()
    return redirect(url_for('login'))

@app.route('/permission-test')
@roles_required('TEACHER','ADMIN')
def permission_test():
    return '教师或管理员权限验证通过'

@app.route('/api/health')
@roles_required('ADMIN')
def health():
    with get_db() as conn:
        result=conn.execute('SELECT (SELECT COUNT(*) FROM student) AS student_count,(SELECT COUNT(*) FROM teacher) AS teacher_count,(SELECT COUNT(*) FROM classinfo) AS class_count').fetchone()
    return jsonify(status='success',database='connected',data=result)

@app.route('/activities', methods=['GET','POST'])
@roles_required()
def activities():
    role=session['role']; manager=role in ('MONITOR','TEACHER','ADMIN') and not (role=='MONITOR' and request.args.get('space')=='personal')
    with get_db() as conn:
        person,ids,_=identity(conn)
        if request.method=='POST':
            verify_csrf()
            try:
                if request.form.get('op')=='create':
                    if not manager: abort(403)
                    cid=int(request.form['class_id']); cat=int(request.form['category_id']); cap=int(request.form['capacity'])
                    if cid not in ids: abort(403)
                    times=[datetime.fromisoformat(request.form[k]) for k in ('registration_start','registration_deadline','start_time','end_time')]
                    name=request.form['name'].strip(); loc=request.form['location'].strip()
                    if not name or len(name)>100: raise ValueError('活动名称不能为空且不得超过100字')
                    if not loc or len(loc)>200: raise ValueError('地点不能为空且不得超过200字')
                    if not 1<=cap<=2147483647: raise ValueError('人数上限必须为有效正整数')
                    if not times[0]<times[1]<=times[2]<times[3]: raise ValueError('时间顺序必须为报名开始 < 报名截止 ≤ 活动开始 < 活动结束')
                    new=conn.execute("INSERT INTO activity(class_id,category_id,user_id,activity_name,location,registration_start,registration_deadline,start_time,end_time,max_participants,activity_status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'OPEN') RETURNING activity_id",(cid,cat,session['user_id'],name,loc,*times,cap)).fetchone()
                    if request.form.get('needs_checkin'): save_checkin(conn,new['activity_id'],name,times[2],times[3])
                elif request.form.get('op') in ('edit','cancel_activity'):
                    if not manager: abort(403)
                    aid=int(request.form['activity_id'])
                    a=conn.execute("SELECT *,localtimestamp<start_time AS future FROM activity WHERE activity_id=%s AND class_id=ANY(%s::int[]) FOR UPDATE",(aid,ids)).fetchone()
                    if not a: abort(404)
                    if not a['future'] or a['activity_status']=='CANCELLED': raise ValueError()
                    if request.form['op']=='cancel_activity':
                        conn.execute("UPDATE activity SET activity_status='CANCELLED' WHERE activity_id=%s",(aid,))
                        conn.execute("UPDATE attendancetask SET task_status='CLOSED' WHERE activity_id=%s",(aid,))
                    else:
                        times=[datetime.fromisoformat(request.form[k]) for k in ('registration_start','registration_deadline','start_time','end_time')]
                        if not times[0]<times[1]<=times[2]<times[3] or times[2]<=datetime.now(): raise ValueError()
                        name=text77('name',100); loc=text77('location',200)
                        conn.execute('UPDATE activity SET activity_name=%s,location=%s,registration_start=%s,registration_deadline=%s,start_time=%s,end_time=%s WHERE activity_id=%s',(name,loc,*times,aid))
                        if request.form.get('needs_checkin'): save_checkin(conn,aid,name,times[2],times[3])
                        else:
                            if conn.execute('SELECT 1 FROM attendancerecord r JOIN attendancetask t USING(attendance_task_id) WHERE t.activity_id=%s',(aid,)).fetchone(): raise ValueError()
                            conn.execute('DELETE FROM attendancetask WHERE activity_id=%s',(aid,))
                else:
                    if manager or role not in ('STUDENT','MONITOR') or not person: abort(403)
                    aid=int(request.form['activity_id']); op=request.form['op']
                    a=conn.execute('SELECT * FROM activity WHERE activity_id=%s AND class_id=ANY(%s::int[]) FOR UPDATE',(aid,ids)).fetchone()
                    if not a: abort(404)
                    if op=='register': conn.execute('CALL sp_register_activity(%s,%s)',(person['student_id'],aid))
                    elif op=='cancel':
                        r=conn.execute("UPDATE activityregistration SET registration_status='CANCELLED' WHERE student_id=%s AND activity_id=%s AND registration_status='REGISTERED' AND EXISTS(SELECT 1 FROM activity WHERE activity_id=%s AND activity_status='OPEN' AND localtimestamp<=registration_deadline)",(person['student_id'],aid,aid))
                        if not r.rowcount: raise ValueError()
                    else: abort(400)
                conn.commit(); flash('保存成功' if request.form.get('op')=='edit' else '操作成功','popup')
            except (ValueError,KeyError,psycopg.Error) as exc:
                conn.rollback()
                if request.form.get('op')=='create':
                    reason = (exc.diag.message_primary if isinstance(exc,psycopg.Error) else str(exc)) or '输入不符合要求'
                    flash('发布失败：'+reason,'failure')
                    session['activity_draft']=request.form.to_dict()
                else: flash('操作失败：'+(str(exc) if isinstance(exc,ValueError) and str(exc) else '请检查时间、容量、报名状态及输入。'),'failure')
            return redirect(url_for('activities',space=request.args.get('space'),detail=None if request.form.get('op')=='cancel_activity' else request.form.get('activity_id')))
        sid=person['student_id'] if role in ('STUDENT','MONITOR') and person else None
        q=request.args.get('q','').strip()[:100]
        rows=conn.execute("SELECT a.*,CASE WHEN a.activity_status='CANCELLED' THEN '已取消' WHEN localtimestamp>=a.end_time THEN '已结束' WHEN localtimestamp>=a.start_time THEN '进行中' ELSE '未开始' END AS phase,(SELECT min(t.attendance_task_id) FROM attendancetask t WHERE t.activity_id=a.activity_id) AS task_id,v.registered_count,c.class_name,r.registration_status AS mine,(a.activity_status='OPEN' AND localtimestamp BETWEEN a.registration_start AND a.registration_deadline) AS available FROM activity a JOIN v_activity_statistics v USING(activity_id) JOIN classinfo c ON c.class_id=a.class_id LEFT JOIN activityregistration r ON r.activity_id=a.activity_id AND r.student_id=%s WHERE a.class_id=ANY(%s::int[]) AND a.activity_status<>'CANCELLED' AND strpos(lower(a.activity_name),lower(%s))>0 ORDER BY a.activity_id DESC",(sid,ids,q)).fetchall()
        classes=conn.execute('SELECT class_id,class_name FROM classinfo WHERE class_id=ANY(%s::int[])',(ids,)).fetchall(); cats=conn.execute('SELECT * FROM activitycategory ORDER BY category_id').fetchall()
        activity_tasks={t['activity_id']:t for t in conn.execute('SELECT t.* FROM attendancetask t JOIN activity a USING(activity_id) WHERE a.class_id=ANY(%s::int[]) ORDER BY t.attendance_task_id DESC',(ids,)).fetchall()}
    return render_template('activities.html',active='activities',rows=rows,classes=classes,cats=cats,manager=manager,sid=sid,q=q,detail=request.args.get('detail',type=int),tasks=activity_tasks,draft=session.pop('activity_draft',{}))

@app.get('/activities/<int:aid>/registrations')
@roles_required('MONITOR','TEACHER','ADMIN')
def registrations(aid):
    with get_db() as conn:
        _,ids,_=identity(conn)
        a=conn.execute('SELECT * FROM activity WHERE activity_id=%s AND class_id=ANY(%s::int[])',(aid,ids)).fetchone()
        if not a: abort(404)
        rows=conn.execute('SELECT s.student_name,s.student_no,r.registration_status,r.registration_time FROM activityregistration r JOIN student s USING(student_id) WHERE r.activity_id=%s AND s.class_id=%s ORDER BY s.student_no',(aid,a['class_id'])).fetchall()
    return render_template('records75.html',active='activities',heading=a['activity_name']+' · 报名名单',rows=rows,back=url_for('activities',detail=aid))

@app.route('/attendance',methods=['GET','POST'])
@roles_required()
def attendance():
    role=session['role']; manager=role in ('MONITOR','TEACHER','ADMIN') and not (role=='MONITOR' and request.args.get('space')=='personal')
    with get_db() as conn:
        person,ids,_=identity(conn); sid=person['student_id'] if role in ('STUDENT','MONITOR') and person else None
        conn.execute('SELECT finalize_attendance(%s::int[])',(ids,))
        if request.method=='POST':
            verify_csrf()
            try:
                if request.form.get('op')=='adjust':
                    if not manager: abort(403)
                    from datetime import datetime
                    tid=int(request.form['task_id'])
                    start,end=[datetime.fromisoformat(request.form[k]) for k in ('checkin_start','checkin_end')]
                    if start>=end: raise ValueError()
                    result=conn.execute("UPDATE attendancetask t SET checkin_start=%s,checkin_end=%s FROM activity a WHERE t.activity_id=a.activity_id AND t.attendance_task_id=%s AND t.task_status='OPEN' AND a.class_id=ANY(%s::int[]) AND a.activity_status<>'CANCELLED' AND %s>=a.start_time AND %s<=a.end_time",(start,end,tid,ids,start,end))
                    if not result.rowcount: abort(404)
                elif request.form.get('op')=='sign':
                    if manager or not sid: abort(403)
                    tid=int(request.form['task_id'])
                    r=conn.execute("INSERT INTO attendancerecord(attendance_task_id,student_id,checkin_time,attendance_status) SELECT t.attendance_task_id,%s,localtimestamp,'PRESENT' FROM attendancetask t JOIN activity a USING(activity_id) JOIN activityregistration r ON r.activity_id=a.activity_id AND r.student_id=%s AND r.registration_status='REGISTERED' WHERE t.attendance_task_id=%s AND a.class_id=ANY(%s::int[]) AND a.activity_status<>'CANCELLED' AND t.task_status='OPEN' AND localtimestamp BETWEEN t.checkin_start AND t.checkin_end ON CONFLICT(attendance_task_id,student_id) DO NOTHING",(sid,sid,tid,ids))
                    if not r.rowcount: raise ValueError()
                else: abort(400)
                conn.commit(); flash('签到成功' if request.form.get('op')=='sign' else '签到时间已更新', 'signed' if request.form.get('op')=='sign' else 'message')
            except (ValueError,KeyError,psycopg.Error):
                conn.rollback(); flash('操作失败：请检查签到时间、报名状态及是否重复签到。')
            return redirect(url_for('attendance',space=request.args.get('space')))
        rows=conn.execute("""SELECT t.*,a.activity_name,r.attendance_status AS mine,r.checkin_time AS my_time,
        CASE WHEN t.task_status<>'OPEN' OR localtimestamp>t.checkin_end THEN 'closed' WHEN localtimestamp<t.checkin_start THEN 'waiting' ELSE 'open' END AS phase,
        EXISTS(SELECT 1 FROM activityregistration ar WHERE ar.activity_id=a.activity_id AND ar.student_id=%s AND ar.registration_status='REGISTERED') AS enrolled,
        (SELECT count(*) FROM activityregistration ar WHERE ar.activity_id=a.activity_id AND ar.registration_status='REGISTERED') AS expected,
        (SELECT count(*) FROM attendancerecord x JOIN activityregistration ar ON ar.student_id=x.student_id AND ar.activity_id=a.activity_id AND ar.registration_status='REGISTERED' WHERE x.attendance_task_id=t.attendance_task_id AND x.attendance_status IN ('PRESENT','LATE')) AS present
        FROM attendancetask t JOIN activity a USING(activity_id) LEFT JOIN attendancerecord r ON r.attendance_task_id=t.attendance_task_id AND r.student_id=%s WHERE a.class_id=ANY(%s::int[]) AND a.activity_status<>'CANCELLED' ORDER BY t.checkin_start DESC""",(sid,sid,ids)).fetchall()
        groups={k:[] for k in ('open','waiting','signed','closed')}
        for t in rows:
            if not t['enrolled']: continue
            key='signed' if t['mine'] in ('PRESENT','LATE') else ('closed' if t['mine'] else t['phase'])
            groups[key].append(t)
    return render_template('attendance.html',active='attendance',rows=rows,groups=groups,manager=manager,sid=sid)

@app.get('/attendance/<int:tid>/records')
@roles_required('MONITOR','TEACHER','ADMIN')
def attendance_records(tid):
    with get_db() as conn:
        _,ids,_=identity(conn)
        t=conn.execute('SELECT t.*,a.class_id FROM attendancetask t JOIN activity a USING(activity_id) WHERE t.attendance_task_id=%s AND a.class_id=ANY(%s::int[])',(tid,ids)).fetchone()
        if not t: abort(404)
        rows=conn.execute('SELECT s.student_no,s.student_name,r.attendance_status,r.checkin_time FROM activityregistration ar JOIN student s USING(student_id) LEFT JOIN attendancerecord r ON r.student_id=s.student_id AND r.attendance_task_id=%s WHERE ar.activity_id=%s AND ar.registration_status=\'REGISTERED\' AND s.class_id=%s ORDER BY r.checkin_time NULLS LAST,s.student_no',(tid,t['activity_id'],t['class_id'])).fetchall()
    return render_template('records75.html',active='attendance',heading=t['attendance_name']+' · 签到记录',rows=rows,attendance_detail=True,back=url_for('activities',detail=t['activity_id']) if request.args.get('source')=='activity' else url_for('attendance'))


@app.route('/funds', methods=['GET','POST'])
@roles_required()
def funds():
    if session['role']=='STUDENT' or (session['role']=='MONITOR' and request.args.get('space')=='personal'): abort(403)
    from decimal import Decimal, InvalidOperation
    from datetime import date
    role=session['role']
    try:
        with get_db() as conn:
            _,ids,_=identity(conn)
            accounts=conn.execute("SELECT v.*, (SELECT count(*) FROM fundexpense e WHERE e.account_id=f.account_id AND e.approval_status='PENDING') AS pending_count FROM v_fund_summary v JOIN fundaccount f USING(account_id) WHERE f.class_id=ANY(%s::int[]) ORDER BY account_id",(ids,)).fetchall()
            if not accounts:
                return render_template('funds.html',active='funds',accounts=[],role=role)
            aid=int(request.form.get('account_id') if request.method=='POST' else request.args.get('account_id',accounts[0]['account_id']))
            account=next((a for a in accounts if a['account_id']==aid),None)
            if not account: abort(404)
            if request.method=='POST':
                verify_csrf()
                op=request.form.get('op')
                if op in ('income','expense','budget'):
                    if role!='MONITOR': abort(403)
                    amount=Decimal(request.form['amount'])
                    name=request.form['name'].strip()
                    if not amount.is_finite() or not Decimal('0.01')<=amount<=Decimal('9999999999.99') or amount!=amount.quantize(Decimal('.01')) or not name or len(name)>100: raise ValueError()
                    if op in ('income','expense'): description=text77('description',255)
                    if op=='income':
                        conn.execute('INSERT INTO fundincome(account_id,user_id,amount,income_source,income_time,description) VALUES (%s,%s,%s,%s,LOCALTIMESTAMP,%s)',(aid,session['user_id'],amount,name,description))
                    elif op=='expense':
                        conn.execute('INSERT INTO fundexpense(account_id,user_id,amount,expense_purpose,expense_time,budget_id,description) VALUES (%s,%s,%s,%s,LOCALTIMESTAMP,%s,%s)',(aid,session['user_id'],amount,name,int(request.form['budget_id']) if request.form.get('budget_id') else None,description))
                    else:
                        start=date.fromisoformat(request.form['start']); end=date.fromisoformat(request.form['end'])
                        if end<start: raise ValueError()
                        conn.execute("INSERT INTO fundbudget(account_id,user_id,budget_name,budget_amount,start_date,end_date,budget_status) VALUES (%s,%s,%s,%s,%s,%s,'ACTIVE')",(aid,session['user_id'],name,amount,start,end))
                elif op=='approve':
                    if role!='TEACHER': abort(403)
                    status=request.form['status']
                    if status not in ('APPROVED','REJECTED'): raise ValueError()
                    conn.execute('SELECT account_id FROM fundaccount WHERE account_id=%s FOR NO KEY UPDATE',(aid,))
                    changed=conn.execute("UPDATE fundexpense SET approval_status=%s,approval_comment=%s,approved_by=%s,approval_time=localtimestamp WHERE expense_id=%s AND account_id=%s AND approval_status='PENDING'",(status,request.form.get('comment','').strip()[:1000],session['user_id'],int(request.form['expense_id']),aid))
                    if changed.rowcount!=1: raise ValueError()
                else: abort(400)
                conn.commit()
                flash('操作成功')
                return redirect(url_for('funds',account_id=aid))
            incomes=conn.execute('SELECT * FROM fundincome WHERE account_id=%s ORDER BY income_time DESC',(aid,)).fetchall()
            expenses=conn.execute('SELECT * FROM fundexpense WHERE account_id=%s ORDER BY expense_time DESC',(aid,)).fetchall()
            budgets=conn.execute('SELECT * FROM fundbudget WHERE account_id=%s ORDER BY budget_id DESC',(aid,)).fetchall()
        return render_template('funds.html',active='funds',accounts=accounts,account=account,incomes=incomes,expenses=expenses,budgets=budgets,role=role,expense_detail=request.args.get('expense',type=int),income_detail=request.args.get('income',type=int))
    except (ValueError,InvalidOperation,KeyError,psycopg.Error):
        flash('操作失败：请检查输入、余额及数据库约束。')
        if request.method=='POST': return redirect(url_for('funds'))
        abort(400)


from datetime import datetime

def text77(key, limit):
    v=request.form.get(key,'').strip()
    if not v or len(v)>limit: raise ValueError(key)
    return v

def dates77():
    a=datetime.fromisoformat(request.form['start']); b=datetime.fromisoformat(request.form['end'])
    if a>=b or a.tzinfo or b.tzinfo: raise ValueError('time')
    return a,b

@app.route('/notices',methods=['GET','POST'])
@roles_required()
def notices():
    role=session['role']; uid=session['user_id']; manager=role in ('MONITOR','TEACHER') and not (role=='MONITOR' and request.args.get('space')=='personal')
    try:
        with get_db() as conn:
            person,ids,_=identity(conn)
            classes=conn.execute('SELECT class_id,class_name FROM classinfo WHERE class_id=ANY(%s::int[])',(ids,)).fetchall()
            if request.method=='POST':
                verify_csrf(); op=request.form.get('op')
                if op=='publish':
                    if not manager: abort(403)
                    cid=int(request.form['class_id'])
                    if cid not in ids: abort(404)
                    conn.execute("INSERT INTO notice(class_id,user_id,notice_title,notice_content,notice_type,publish_time,notice_status) VALUES(%s,%s,%s,%s,'GENERAL',localtimestamp,'PUBLISHED')",(cid,uid,text77('title',200),text77('content',10000)))
                    flash('通知发布成功')
                elif op=='edit':
                    if not manager: abort(403)
                    nid=int(request.form['notice_id'])
                    if not conn.execute("UPDATE notice SET notice_title=%s,notice_content=%s WHERE notice_id=%s AND class_id=ANY(%s::int[]) AND notice_status='PUBLISHED'",(text77('title',200),text77('content',10000),nid,ids)).rowcount: abort(404)
                    conn.execute('DELETE FROM noticeread WHERE notice_id=%s',(nid,))
                    flash('修改成功','popup')
                elif op=='withdraw':
                    if not manager: abort(403)
                    if not conn.execute("UPDATE notice SET notice_status='WITHDRAWN' WHERE notice_id=%s AND class_id=ANY(%s::int[]) AND notice_status='PUBLISHED'",(int(request.form['notice_id']),ids)).rowcount: abort(404)
                    flash('撤回成功','popup')
                elif op=='read':
                    nid=int(request.form['notice_id'])
                    n=conn.execute("SELECT notice_id FROM notice WHERE notice_id=%s AND class_id=ANY(%s::int[]) AND notice_status='PUBLISHED'",(nid,ids)).fetchone()
                    if not n: abort(404)
                    conn.execute('INSERT INTO noticeread(notice_id,user_id,read_time) VALUES(%s,%s,localtimestamp) ON CONFLICT(notice_id,user_id) DO NOTHING',(nid,uid))
                    return redirect(url_for('notices',detail=nid,space=request.args.get('space')))
                else: abort(400)
                return redirect(url_for('notices'))
            rows=conn.execute("SELECT n.*,c.class_name, EXISTS(SELECT 1 FROM noticeread r WHERE r.notice_id=n.notice_id AND r.user_id=%s) AS seen,(SELECT count(*) FROM noticeread r JOIN student s ON s.user_id=r.user_id WHERE r.notice_id=n.notice_id AND s.class_id=n.class_id) AS readers,(SELECT count(*) FROM student s WHERE s.class_id=n.class_id) AS total FROM notice n JOIN classinfo c USING(class_id) WHERE n.class_id=ANY(%s::int[]) AND n.notice_status='PUBLISHED' ORDER BY publish_time DESC",(uid,ids)).fetchall()
            detail=request.args.get('detail',type=int)
            if detail is not None:
                n=next((n for n in rows if n['notice_id']==detail),None)
                if not n: abort(404)
                conn.execute('INSERT INTO noticeread(notice_id,user_id,read_time) VALUES(%s,%s,localtimestamp) ON CONFLICT(notice_id,user_id) DO NOTHING',(detail,uid))
                n['seen']=True
            return render_template('notices77.html',active='notices',rows=rows,classes=classes,manager=manager,detail=detail)
    except (ValueError,KeyError,psycopg.Error):
        if request.method=='POST': flash('操作失败，请检查输入及数据库约束'); return redirect(url_for('notices'))
        raise

@app.route('/leave',methods=['GET','POST'])
@roles_required()
def leave():
    role=session['role']; learner=role in ('STUDENT','MONITOR')
    if role=='MONITOR' and request.args.get('space')!='personal': return redirect(url_for('leave',space='personal'))
    try:
        with get_db() as conn:
            person,ids,_=identity(conn)
            if request.method=='POST':
                verify_csrf(); op=request.form.get('op')
                if op=='apply':
                    if not learner or not person: abort(403)
                    a,b=dates77(); conn.execute("INSERT INTO leaverequest(student_id,leave_type,leave_reason,start_time,end_time,apply_time,approval_status) VALUES(%s,%s,%s,%s,%s,localtimestamp,'PENDING')",(person['student_id'],text77('type',30),text77('reason',5000),a,b))
                elif op=='approve':
                    if role!='TEACHER' or not person: abort(403)
                    status=request.form['status']; comment=request.form.get('comment','').strip()
                    if status not in ('APPROVED','REJECTED') or len(comment)>255: raise ValueError('status')
                    conn.execute('CALL sp_approve_leave(%s,%s,%s::varchar,%s::varchar)',(int(request.form['leave_id']),person['teacher_id'],status,comment))
                else: abort(400)
                flash('操作成功'); return redirect(url_for('leave',space=request.args.get('space')))
            rows=conn.execute('SELECT l.*,s.student_name,c.class_name FROM leaverequest l JOIN student s USING(student_id) JOIN classinfo c USING(class_id) WHERE s.class_id=ANY(%s::int[]) AND (%s=false OR l.student_id=%s) ORDER BY apply_time DESC',(ids,learner,person['student_id'] if learner and person else None)).fetchall()
            return render_template('leave77.html',active='leave',rows=rows,learner=learner,teacher=role=='TEACHER')
    except (ValueError,KeyError,psycopg.Error):
        if request.method=='POST': flash('操作失败，请检查时间、权限及审批状态'); return redirect(url_for('leave',space=request.args.get('space')))
        raise

@app.route('/votes',methods=['GET','POST'])
@roles_required()
def votes():
    role=session['role']; manager=role in ('MONITOR','TEACHER') and not (role=='MONITOR' and request.args.get('space')=='personal'); learner=role in ('STUDENT','MONITOR')
    try:
        with get_db() as conn:
            person,ids,_=identity(conn); sid=person['student_id'] if learner and person else None
            classes=conn.execute('SELECT class_id,class_name FROM classinfo WHERE class_id=ANY(%s::int[])',(ids,)).fetchall()
            if request.method=='POST':
                verify_csrf(); op=request.form.get('op')
                if op=='create':
                    if not manager: abort(403)
                    cid=int(request.form['class_id']); a,b=dates77(); opts=[x.strip() for x in request.form.getlist('options') if x.strip()]; limit=int(request.form['max_choices'])
                    if cid not in ids: abort(404)
                    if not 2<=len(opts)<=20 or len(set(opts))!=len(opts) or any(len(x)>100 for x in opts) or not 1<=limit<=len(opts): raise ValueError('options')
                    vid=conn.execute("INSERT INTO vote(class_id,user_id,vote_title,vote_description,start_time,end_time,max_choices,vote_status) VALUES(%s,%s,%s,%s,%s,%s,%s,'OPEN') RETURNING vote_id",(cid,session['user_id'],text77('title',100),request.form.get('description','')[:5000],a,b,limit)).fetchone()['vote_id']
                    for opt in opts: conn.execute('INSERT INTO voteoption(vote_id,option_name) VALUES(%s,%s)',(vid,opt))
                    flash('投票发布成功')
                elif op in ('cast','revise'):
                    if manager or not learner or sid is None: abort(403)
                    vid=int(request.form['vote_id']); options=list(dict.fromkeys(int(x) for x in request.form.getlist('option')))
                    v=conn.execute("SELECT *, (vote_status='OPEN' AND localtimestamp BETWEEN start_time AND end_time) AS available FROM vote WHERE vote_id=%s AND class_id=ANY(%s::int[]) FOR UPDATE",(vid,ids)).fetchone()
                    if not v: abort(404)
                    if not v['available'] or not 1<=len(options)<=v['max_choices']: raise ValueError('options')
                    if op=='revise': conn.execute('DELETE FROM voterecord WHERE student_id=%s AND option_id IN (SELECT option_id FROM voteoption WHERE vote_id=%s)',(sid,vid))
                    for oid in options:
                        if not conn.execute('SELECT 1 FROM voteoption WHERE option_id=%s AND vote_id=%s',(oid,vid)).fetchone(): abort(400)
                        conn.execute('CALL sp_cast_vote(%s,%s)',(sid,oid))
                    flash('投票成功')
                else: abort(400)
                return redirect(url_for('votes',detail=request.form.get('vote_id'),space=request.args.get('space')))
            rows=conn.execute("SELECT v.*,c.class_name,CASE WHEN vote_status='CLOSED' OR localtimestamp>end_time THEN '已结束' WHEN vote_status<>'OPEN' THEN '未开放' WHEN localtimestamp<start_time THEN '未开始' ELSE '进行中' END AS phase FROM vote v JOIN classinfo c USING(class_id) WHERE class_id=ANY(%s::int[]) ORDER BY start_time DESC",(ids,)).fetchall()
            for v in rows:
                v['options']=conn.execute('SELECT r.*, EXISTS(SELECT 1 FROM voterecord x WHERE x.option_id=r.option_id AND x.student_id=%s) AS chosen FROM v_vote_results r WHERE vote_id=%s ORDER BY option_id',(sid,v['vote_id'])).fetchall(); v['used']=sum(o['chosen'] for o in v['options']); v['total']=sum(o['votes'] for o in v['options'])
            return render_template('votes77.html',active='votes',rows=rows,classes=classes,manager=manager,learner=learner,detail=request.args.get('detail',type=int))
    except (ValueError,KeyError,psycopg.Error):
        if request.method=='POST': flash('操作失败，请检查投票时间、选项及选择数量'); return redirect(url_for('votes'))
        raise

@app.route('/activities/<int:aid>/summary', methods=['GET','POST'])
@roles_required()
def activity_summary(aid):
    manager=session['role'] in ('MONITOR','TEACHER','ADMIN') and request.args.get('space')!='personal'
    with get_db() as conn:
        _,ids,_=identity(conn)
        a=conn.execute('SELECT *,localtimestamp>end_time AS ended FROM activity WHERE activity_id=%s AND class_id=ANY(%s::int[])',(aid,ids)).fetchone()
        if not a: abort(404)
        if not a['ended'] or a['activity_status']=='CANCELLED': abort(403)
        conn.execute('SELECT finalize_attendance(%s::int[])',(ids,))
        n=conn.execute("SELECT count(DISTINCT r.student_id) AS n FROM attendancerecord r JOIN attendancetask t USING(attendance_task_id) WHERE t.activity_id=%s AND r.attendance_status IN ('PRESENT','LATE')",(aid,)).fetchone()['n']
        if request.method=='POST':
            verify_csrf()
            if not manager or not a['ended']: abort(403)
            try:
                conn.execute("INSERT INTO activitysummary(activity_id,summary_title,summary_content,actual_participants,evaluation,created_at) VALUES(%s,%s,%s,%s,%s,localtimestamp) ON CONFLICT(activity_id) DO UPDATE SET summary_title=excluded.summary_title,summary_content=excluded.summary_content,actual_participants=excluded.actual_participants,evaluation=excluded.evaluation",(aid,text77('title',100),text77('content',10000),n,request.form.get('evaluation','')[:255]))
                flash('总结已保存')
            except (ValueError,psycopg.Error):
                conn.rollback(); flash('保存失败')
            return redirect(url_for('activity_summary',aid=aid,space=request.args.get('space')))
        summary=conn.execute('SELECT * FROM activitysummary WHERE activity_id=%s',(aid,)).fetchone()
        stats=conn.execute("SELECT t.attendance_name,count(ar.student_id) AS total,count(*) FILTER(WHERE r.attendance_status IN ('PRESENT','LATE')) AS present FROM attendancetask t LEFT JOIN activityregistration ar ON ar.activity_id=t.activity_id AND ar.registration_status='REGISTERED' LEFT JOIN attendancerecord r ON r.attendance_task_id=t.attendance_task_id AND r.student_id=ar.student_id WHERE t.activity_id=%s GROUP BY t.attendance_task_id ORDER BY t.attendance_task_id",(aid,)).fetchall()
    return render_template('summary.html',active='activities',a=a,summary=summary,n=n,stats=stats,manager=manager)

def save_checkin(conn,aid,name,start,end):
    a,b=[datetime.fromisoformat(request.form[k]) for k in ('checkin_start','checkin_end')]
    if not start<=a<b<=end: raise ValueError('签到开始和结束必须在活动时间内，且开始早于结束')
    tasks=conn.execute('SELECT attendance_task_id FROM attendancetask WHERE activity_id=%s FOR UPDATE',(aid,)).fetchall()
    if len(tasks)>1: raise ValueError()
    if tasks:
        tid=tasks[0]['attendance_task_id']
        if conn.execute('SELECT 1 FROM attendancerecord WHERE attendance_task_id=%s',(tid,)).fetchone():
            old=conn.execute('SELECT checkin_start,checkin_end FROM attendancetask WHERE attendance_task_id=%s',(tid,)).fetchone()
            if old['checkin_start']!=a or old['checkin_end']!=b: raise ValueError('已有签到记录，不能修改签到时间')
            return
        conn.execute("UPDATE attendancetask SET attendance_name=%s,checkin_start=%s,checkin_end=%s,task_status='OPEN' WHERE attendance_task_id=%s",(name,a,b,tid))
    else: conn.execute("INSERT INTO attendancetask(activity_id,attendance_name,checkin_start,checkin_end,task_status) VALUES(%s,%s,%s,%s,'OPEN')",(aid,name,a,b))

if __name__=='__main__':
    app.run(host='127.0.0.1',port=5000,debug=False)
