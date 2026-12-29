# Daymark ML | Predicting missed deadlines at assignment

A student project built with Django, SQLite and scikit-learn. It keeps employee accounts, tasks, leave approval, attendance and analytics. Two supervised classifiers estimate the risk that a task will miss its original deadline. All supplied performance figures use simulated tasks. Keep the application for local demonstrations.

## Choose one first run

Install Python 3.12 with pip. Extract the ZIP into a writable folder. The first run needs internet access. Open the **Daymark-ML-Settings** folder containing manage.py in VS Code.

### Keep your existing accounts and work

1. Stop the original server with Ctrl+C. Leave its folder intact and keep a separate backup of your original database.
2. Before running the new project, double-click **Upgrade-Windows.bat** in the new folder. Paste the full path to your old Daymark folder, the one containing db.sqlite3, and press Enter.
3. The importer reads the old database, creates a new database in this folder and migrates that copy. It refuses to replace an existing database. No new sample users or shifts are added on import.
4. Sign in with your existing username and password. Compare your task and leave history. From now on, use **Start-Windows.bat** in the new folder.

For the same process in VS Code PowerShell, replace the example path with your actual old folder.

```powershell
py -3 start.py --import-from "C:\Users\User\Desktop\Daymark"
```

The importer cannot merge two databases. If a fresh demo was already started, extract another copy of the ZIP to an empty folder before importing. Your old folder and the new folder are independent. Changes do not sync between them. This imports database records only. Keep any personal edits to your previous source code separately.

### Start with fictional data

Double-click **Start-Windows.bat**, or run `py -3 start.py` from the extracted project. If the Windows Python launcher is missing, use `python start.py`. On macOS or Linux, use `python3 start.py`. The same `--import-from` option works with the absolute path to the original folder.

Open [Daymark](http://127.0.0.1:8000/) if it does not open automatically. Press Ctrl+C to stop the server.

| Username | Local demo password | What to demonstrate |
| --- | --- | --- |
| employee | Daymark!2026 | Request leave, check in, update tasks and inspect personal analytics |
| manager | Daymark!2026 | Assign tasks, review team leave and check deadlines during leave |
| admin | Daymark!2026 | Review registrations, configure users and holidays, inspect organisation reports |

The sample password applies to a fresh demo only. Additional sample users are listed without usable passwords. Use Administration to set individual passwords. Keep actual staff records and real passwords out of this local teaching environment.

## Settings and your account

The account row and **Settings** stay at the bottom of the sidebar. Scroll inside the list of links to reach the rest of the workspace. On a phone, open the menu or tap the gear in the header.

- **Sign out** appears at the top of Settings. It ends the current browser session.
- **Edit profile** lets you change your first name, last name and contact email. You can also click your name at the bottom of the sidebar. Your sign-in username, department, manager, permissions and leave allowances remain administrator-controlled.
- **Change password** asks for your current password and the new password twice.
- Choose **Light**, **Dark** or **System**. System follows your device. Compact layout reduces spacing. Choose **Save changes** to persist these display settings for your account, or **Discard** to undo the preview.
- Choose a page to open after you sign in. A direct link to a particular task or page takes precedence. The Calendar and Overview week can start on Monday or Sunday. Saturday and Sunday remain non-working days for leave balances.

Existing accounts start with the light theme, regular spacing, Overview and Monday. All four preferences are stored in the local SQLite database. This version migrates the copied database and leaves the old installation untouched.

The included ML study reports the 61 tests from the earlier experiment. The updated verification record covers those tests and ten additional account tests.

## Try the ML feature

1. Sign in and open **Predictions**. The default scenario uses 24 hours of work, four working days, five other open tasks and medium priority. Select the bar marked **8**. The same estimated work now has eight working days. Both scores change without saving a task.
2. Sign in as a manager and choose **Tasks → Assign task**. Enter an effort estimate in whole hours, choose a near-term weekday, then assign it. Open the task to see the two original scores. The assignee can see the same task.
3. A plan can be scored with 1–15 working days, 1–60 estimated hours and 0–12 other open tasks. Workdays include both endpoints and skip configured holidays and weekends. The count excludes the new task and completed tasks. The model has no access to names, comments, attendance or leave reasons.
4. Tasks created before the ML edition have no saved original estimates. Imported ML plans retain their original scores. No training history is invented during an upgrade. New tasks without effort estimates work as usual. Changed plans hide stale scores. The first recorded completion determines whether the original deadline was met, even if a task is later reopened.
5. The review threshold is 50% on the unrounded score. Outputs are estimates from an educational model. Never use them to evaluate staff, grant or deny leave, or take disciplinary action.

## Reproduce the ML study in PowerShell

Normal use needs only the dependencies installed by the launcher. To retrain, use **Python 3.12** in a separate environment in the extracted folder. Stop the server before retraining. The script rebuilds the synthetic CSV and JSON model file. It uses no employee database.

~~~powershell
py -3.12 -m venv .ml
.\.ml\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.ml\Scripts\python.exe -m learning.train
~~~

The script scores the 600 held-out tasks, compares three models, and verifies exported prediction parity on all 3,000 rows. Restart Daymark to reload the file. See learning/simulated_tasks.csv, learning/synthetic.json, docs/Report.md and docs/VIVA.md. Reference figures follow.

| Classifier | Accuracy | Precision | Recall | F1 | Correct / 600 |
| --- | --- | --- | --- | --- | --- |
| Majority baseline | 56.5% | 0% | 0% | 0% | 339 |
| Logistic regression | 86.5% | 85.2% | 83.5% | 84.3% | 519 |
| Random Forest | 84.5% | 82.3% | 82.0% | 82.1% | 507 |

These figures describe one chronological test set generated under the same assumptions as the training set. Independent real-world performance remains unknown. The majority baseline never issued an alert. Its undefined precision is displayed as zero.

## Train on local history later

Each eligible plan enters training only after the original due date has passed. A task open past the original deadline counts as late even when it has never been completed. The target is whether it was marked complete at least once by the original deadline. The script uses whichever tasks are in your database, including any trial tasks you create. Keep test data separate for a real evaluation.

Use the training environment above. This command fits local models and replaces learning/local.json only after training succeeds. It leaves the supplied synthetic models intact.

~~~powershell
.\.ml\Scripts\python.exe manage.py train_delay
~~~

A safety check requires 100 eligible tasks, at least 60 training tasks and 20 test tasks after the time split, with both outcomes on each side. Those minimums are software checks. They do not establish statistical adequacy. If the check fails, keep using the synthetic demonstration. For a genuine study, retain a fresh later period for final evaluation and review calibration, data quality and permission to use the records.

To inspect the new models locally, review the output, stop Daymark and run these commands in the same PowerShell window.

~~~powershell
$env:DAYMARK_MODEL = "local"
py -3 start.py
~~~

To revert, stop the server, run `Remove-Item Env:DAYMARK_MODEL` in that window and launch again. Existing assignments retain their original scores. Never share a local model, database, environment or secret key with the class. The first two are based on local records.

## Verify the application

From the new folder after setup, run the following PowerShell commands. No script activation or policy change is necessary.

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
.\.venv\Scripts\python.exe experiments\replay.py
```

The tests and replay use separate, disposable databases. To compare with version 1, pass `--project "C:\path\to\Daymark"` to replay.py using a trusted copy of the old source. The two included CSV files in experiments contain the measured outputs. In each row, the manager opens the task, the employee either changes its status or leaves it alone, and the manager submits a comment from the first page. The comment is not recorded on conflict until the manager reviews the fresh status and submits again.

For macOS or Linux use `.venv/bin/python` and forward slashes. For a manual start with automatic code reload, run `manage.py runserver` using that virtual environment. The launcher also accepts `--setup-only` to install and migrate without starting the server.

## Project map

| Component | Function |
| --- | --- |
| config/urls.py and config/settings.py | Routes, authentication and environment settings |
| desk/models.py and desk/migrations/ | Eight business models and versioned schema changes |
| desk/forms.py | Input validation, approved manager choices and task revision fields |
| desk/services.py | Access scopes, attendance, approvals, task history and conflict detection |
| desk/insights.py | Monthly summaries, deadline conflicts and scoped CSV data |
| desk/calendar_data.py | Availability without other employees' leave reasons |
| desk/views.py and desk/templates/ | Request handling, HTML screens and reporting |
| desk/static/desk/ | Local styles, scripts, SVG artwork and DM Sans fonts with OFL license |
| desk/tests.py, desk/test_final.py, desk/test_ml.py and desk/test_settings.py | 71 automated tests |
| upgrade.py and start.py | Non-overwriting database copy, setup and local launch |
| learning/ | Training code, synthetic CSV, fitted parameters and prediction runtime |
| desk/predictions.py | Original plans and the local training dataset |
| docs/ | Project report, test record and viva walkthrough |

## Policy choices

- Asia/Kolkata time zone. Each employee receives configurable annual, sick and personal leave. Defaults are 18, 10 and 5 days. Pending and approved requests reserve full working days. Requests cannot overlap or cross calendar years. Weekends and registered holidays do not consume leave. Requests can cover this year or next year.
- Set holidays before processing leave. Stored deductions use the calendar at application time. Reports and coverage checks use the current holiday calendar, so retroactive edits can change reported totals.
- There can be one shift starting per local day and at most one open shift per employee. A shift that crosses midnight is assigned to its start date. Closed minutes are rounded down per shift. Weekend and holiday work is allowed. An approved working day off prevents a new check-in, and an existing check-in prevents leave approval for that date.
- Team analysis uses current active direct reports. Administrators see other active users in team mode. The organisation calendar shows approved names and dates to signed-in users. Approval reasons are restricted to owners and authorised reviewers.
- An account request stays inactive until a superuser approves it and chooses an active manager. Review notes are internal. Rejected usernames remain reserved. Contact applicants manually. No automatic email is sent.
- Analytics counts tasks by due month and current status. A completed task with an earlier due date is counted in its due month. Printed reports use the browser's Print / Save as PDF function. CSV exports use UTF-8.

## Deployment boundary

The local launcher uses Django's development server. Demo data, DEBUG settings and the local server are intended for a classroom demonstration. The non-debug configuration requires DJANGO_DEBUG=0, a private DJANGO_SECRET_KEY and an explicit DJANGO_ALLOWED_HOSTS list. It enables secure cookies and HTTPS redirection. The optional HSTS subdomain and preload policies are left to a real domain owner. Do not enable them solely to silence warnings. Use a separate database without sample accounts, a production server, TLS, static hosting, backups and operational review before any real deployment. This package does not deploy a live service.

## Troubleshooting

- If port 8000 is busy, stop the older terminal or run `.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001` after setup.
- If the manager list is empty, sign in as an administrator, select a user in Administration and enable the manager flag on an active employee first.
- If a report appears empty on an imported database, create a new shift or choose the month containing the relevant deadlines. The upgrade does not invent attendance history.
- For a completely separate demonstration, use a fresh extraction. Never erase your working database to reset a presentation.
