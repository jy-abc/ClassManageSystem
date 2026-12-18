# IEEE 班级事务管理系统

## 1. 项目简介

本项目为数据库系统课程设计，采用 Python、Flask 和 PostgreSQL 实现班级事务管理系统，支持普通学生、班干部和辅导员三类用户，实现活动报名、签到、通知、请假、投票及班费管理等功能。

## 2. 环境配置

- Python 3
- PostgreSQL
- Flask、psycopg、python-dotenv
- 推荐使用 Conda 管理 Python 环境，使用 pgAdmin 4 管理数据库。

进入 `ClassSystem` 项目目录，执行：

```bash
conda create -n ieee_class python=3.11 -y
conda activate ieee_class
python -m pip install -r requirements.txt
```

如果已有 `ieee_class` 环境，无需重复创建。

## 3. 数据库配置（以下两种方式任选其一）

仅复制 Python 项目代码不会同步 PostgreSQL 数据。请先安装并启动 PostgreSQL，推荐使用 pgAdmin 4 进行以下操作。

### 3.1 方式一：直接恢复 Backup（推荐）

适用于使用项目提供的 `ieee_class_management.backup` 备份文件进行部署，可保留原有表结构、业务数据、数据库函数、触发器及登录账号密码哈希。

1. 打开 pgAdmin 4，连接本机 PostgreSQL 服务。
2. 右键 Databases（数据库），选择 Create → Database，创建空数据库 `ieee_class_management`，所有者选择 `postgres`（或本机实际使用的数据库用户）。
3. 右键新建的数据库，选择 Restore（恢复）。
4. Format 选择 `Custom or tar`，Filename 选择项目提供的 `ieee_class_management.backup` 文件（如实际文件名不同，以实际文件为准）。
5. 保持完整恢复，不选择仅数据或仅结构。若目标电脑没有原数据库的所有者或授权角色，可在恢复选项中选择不恢复 Owner 和 Privileges。
6. 点击 Restore，等待恢复成功，刷新数据库，检查 public 模式下的表及数据。
7. 按照 3.3 节配置数据库连接，然后按照第 4 节启动系统。

**注意：** 建议恢复到空数据库，目标 PostgreSQL 版本建议与备份来源一致（原项目使用 PostgreSQL 18）。恢复成功后无需再次执行初始化 SQL、`09_extensions.sql` 或 `init_login.py`。如果使用的是包含最终扩展功能和已初始化账号的完整备份，可直接使用第 5 节的测试账号登录。

### 3.2 方式二：自行初始化数据库

适用于没有 Backup 文件，或者希望从空数据库重新建立系统的情况。

1. 在 pgAdmin 4 中创建空数据库 `ieee_class_management`。
2. 右键该数据库，打开 Query Tool（查询工具）。
3. 按项目提供的 PostgreSQL SQL 脚本编号顺序执行建表、测试数据及其他数据库功能脚本。每个脚本执行成功后再执行下一个，最后执行 `09_extensions.sql`（若尚未执行）。不要重复导入初始数据。
4. 按照 3.3 节配置 `.env` 文件。
5. 在项目根目录执行以下命令，初始化登录密码：

```bash
conda activate ieee_class
python init_login.py
```

按照脚本提示自行设置密码（至少 8 个字符）。为了与本文测试样例一致，建议设置为 `11223344`。测试用户名由测试数据 SQL 脚本创建，密码由 `init_login.py` 初始化；该脚本不会覆盖已初始化账号的密码。

初始化完成后，按照第 4 节启动系统。若自行设置了其他密码，请使用实际设置的密码登录。

### 3.3 配置数据库连接（两种方式均需执行）

在项目根目录的 `.env` 文件中配置数据库连接：

```ini
DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=ieee_class_management
DB_USER=postgres
DB_PASSWORD=你的PostgreSQL密码
```

其中 `DB_PASSWORD` 为本机 PostgreSQL 用户的连接密码，不是网页测试账号密码。迁移到其他电脑时，应根据新电脑的数据库连接信息修改配置。

## 4. 启动系统

在 `ClassSystem` 项目根目录执行：

```bash
conda activate ieee_class
python app.py
```

启动成功后，在浏览器打开终端显示的本地访问地址（Flask 默认地址为 `http://127.0.0.1:5000`），进入登录页面。

## 5. 测试账号

| 用户名 | 密码 | 用户角色 |
| --- | --- | --- |
| demo_1 | 11223344 | 班干部 |
| demo_2 | 11223344 | 普通学生 |
| demo_61 | 11223344 | 辅导员 |

直接恢复包含上述账号的最终 Backup 后，可使用表中原有密码登录；自行初始化时，只有将密码设置为 `11223344` 才能使用表中的密码。以上账号仅用于课程实验与功能演示。

## 6. 系统功能

| 用户角色 | 主要功能 |
| --- | --- |
| 普通学生 | 活动报名与取消报名、个人签到、查看通知、请假申请及进度查询、参与投票与查看结果。 |
| 班干部 | 个人空间包含学生个人事务功能；班级管理包含活动发布、编辑与取消、报名名单、签到管理、活动总结与统计、通知发布与编辑撤回、投票管理、班费收支及预算管理。 |
| 辅导员 | 班级事务查看、请假审批、班费收支审批、查看申请详情及填写审批批注、查看相关统计信息。 |

系统根据登录用户的角色分配相应操作权限，并通过数据库保存业务数据。活动报名、签到、投票等操作受到相应时间及业务状态限制。

## 7. 主要文件

| 文件 | 作用 |
| --- | --- |
| `app.py` | Web 应用入口及业务处理 |
| `db.py` | PostgreSQL 数据库连接 |
| `init_login.py` | 登录账号密码初始化 |
| `requirements.txt` | Python 依赖列表 |
| `.env` | 数据库连接配置 |
| `ieee_class_management.backup` | 完整数据库备份（如随项目提供） |
