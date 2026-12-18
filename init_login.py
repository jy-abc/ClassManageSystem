from getpass import getpass
from werkzeug.security import generate_password_hash
from db import get_db
password=getpass('Set demo account password (at least 8 characters): ')
if len(password)<8:
    raise SystemExit('Password too short')
with get_db() as conn:
    for username in ('demo_1','demo_2','demo_61'):
        cur=conn.execute('UPDATE useraccount SET password_hash=%s WHERE username=%s AND password_hash=%s',(generate_password_hash(password),username,'DISABLED_DEMO_ACCOUNT'))
        print(username, 'initialized' if cur.rowcount else 'skipped (missing or already initialized)')
