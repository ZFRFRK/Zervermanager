from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime

from . import core
from . import system


def ensure_mariadb():
    """Install MariaDB if missing and ensure it is running."""
    if core.is_installed("mariadb-server"):
        return True
    core.info("MariaDB not found. Installing mariadb-server...")
    system.fix_dpkg()
    core.run_live(["apt-get", "update"])
    rc, stderr = core.run_live(["apt-get", "install", "-y", "--no-install-recommends",
                           "mariadb-server", "mariadb-client"])
    if rc != 0:
        core.err(f"Failed to install MariaDB: {stderr.strip()}")
        return False
    r2 = core.run(["systemctl", "enable", "--now", "mariadb"])
    core.ok("MariaDB installed and started.") if r2.returncode == 0 else core.err(r2.stderr.strip())
    return r2.returncode == 0


#  Make Services menu (Mail Server)

#  MariaDB Manager

def mariadb_run_sql(sql, fetch=False):
    if core.DRY_RUN:
        core.step(f"[dry-run] Would run SQL: {sql}")
        return "" if fetch else 0
    cmd = ["mysql", "-u", "root", "-e", sql]
    r = core.run(cmd)
    if fetch:
        return r.stdout
    return r.returncode

def mariadb_list_databases():
    res = mariadb_run_sql("SHOW DATABASES;", fetch=True)
    if not res:
        return
    core.step("Databases:")
    exclude = {"information_schema", "performance_schema", "mysql", "sys"}
    for line in res.splitlines():
        line = line.strip()
        if line and line != "Database" and line not in exclude:
            print(f"    - {line}")

def mariadb_create_database():
    while True:
        name = input("  Database name: ").strip()
        if not name:
            return
        if re.match(r"^[a-zA-Z0-9_]{1,64}$", name):
            break
        core.err("Invalid database name. Only alphanumeric and underscore, max 64 chars.")
    sql = f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"Database '{name}' created.")

def mariadb_drop_database():
    mariadb_list_databases()
    name = input("\n  Database name to drop: ").strip()
    if not name:
        return
    confirm = input(f"  Type '{name}' to confirm drop: ").strip()
    if confirm != name:
        core.warn("Mismatch. Aborting drop.")
        return
    sql = f"DROP DATABASE IF EXISTS `{name}`;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"Database '{name}' dropped.")

def mariadb_list_users():
    sql = "SELECT User, Host FROM mysql.user ORDER BY User;"
    res = mariadb_run_sql(sql, fetch=True)
    if not res:
        return
    core.step("Users:")
    for line in res.splitlines():
        if line.startswith("User\tHost"):
            continue
        parts = line.split("\t")
        if len(parts) == 2:
            print(f"    - {parts[0]}@{parts[1]}")

def mariadb_create_user():
    user = input("  Username: ").strip()
    if not re.match(r"^[a-zA-Z0-9_]{1,32}$", user):
        core.err("Invalid username. Only alphanumeric and underscore, max 32 chars.")
        return
    password = input("  Password: ")
    if not password:
        core.err("Password cannot be blank.")
        return
    sql = f"CREATE USER IF NOT EXISTS '{user}'@'localhost' IDENTIFIED BY '{password}';"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"User '{user}'@'localhost' created.")

def mariadb_drop_user():
    mariadb_list_users()
    user = input("\n  Username to drop: ").strip()
    if not user:
        return
    confirm = input(f"  Type '{user}' to confirm drop: ").strip()
    if confirm != user:
        core.warn("Mismatch. Aborting drop.")
        return
    sql = f"DROP USER IF EXISTS '{user}'@'localhost'; FLUSH PRIVILEGES;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"User '{user}'@'localhost' dropped.")

def mariadb_grant_privileges():
    user = input("  Username: ").strip()
    if not user:
        return
    db = input("  Database (or * for all): ").strip()
    if not db:
        return
    if db != "*" and not re.match(r"^[a-zA-Z0-9_]+$", db):
        core.err("Invalid database name.")
        return
        
    print("  Privilege levels:")
    print("  1) ALL")
    print("  2) SELECT, INSERT, UPDATE, DELETE")
    print("  3) SELECT only")
    choice = input("  Choice: ").strip()
    if choice == "1":
        level = "ALL PRIVILEGES"
    elif choice == "2":
        level = "SELECT, INSERT, UPDATE, DELETE"
    elif choice == "3":
        level = "SELECT"
    else:
        core.warn("Invalid choice.")
        return
        
    sql = f"GRANT {level} ON `{db}`.* TO '{user}'@'localhost'; FLUSH PRIVILEGES;" if db != "*" else f"GRANT {level} ON *.* TO '{user}'@'localhost'; FLUSH PRIVILEGES;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"Privileges granted to '{user}'@'localhost'.")

def mariadb_revoke_privileges():
    user = input("  Username: ").strip()
    if not user:
        return
    db = input("  Database (or * for all): ").strip()
    if not db:
        return
    if db != "*" and not re.match(r"^[a-zA-Z0-9_]+$", db):
        core.err("Invalid database name.")
        return
    sql = f"REVOKE ALL PRIVILEGES ON `{db}`.* FROM '{user}'@'localhost'; FLUSH PRIVILEGES;" if db != "*" else f"REVOKE ALL PRIVILEGES ON *.* FROM '{user}'@'localhost'; FLUSH PRIVILEGES;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"Privileges revoked for '{user}'@'localhost'.")

def mariadb_change_password():
    mariadb_list_users()
    user = input("\n  Username: ").strip()
    if not user:
        return
    password = input("  New password: ")
    if not password:
        core.err("Password cannot be blank.")
        return
    sql = f"ALTER USER '{user}'@'localhost' IDENTIFIED BY '{password}'; FLUSH PRIVILEGES;"
    if mariadb_run_sql(sql) == 0:
        core.ok(f"Password changed for '{user}'@'localhost'.")

def mariadb_backup():
    mariadb_list_databases()
    name = input("\n  Database name to backup: ").strip()
    if not name:
        return
    if not re.match(r"^[a-zA-Z0-9_]+$", name):
        core.err("Invalid database name.")
        return
    today = datetime.today().strftime("%Y-%m-%d")
    default_path = f"/root/{name}_{today}.sql"
    path = input(f"  Save to [{default_path}]: ").strip()
    if not path:
        path = default_path
        
    if core.DRY_RUN:
        core.step(f"[dry-run] Would run: mysqldump -u root {name} --result-file {path}")
    else:
        core.step(f"Backing up database '{name}' to {path} ...")
        rc, _ = core.run_live(["mysqldump", "-u", "root", name, "--result-file", path])
        if rc == 0:
            core.ok(f"Backup saved to {path}")
        else:
            core.err("Backup failed.")

def mariadb_restore():
    file = input("  Path to .sql file: ").strip()
    if not os.path.isfile(file):
        core.err(f"File not found: {file}")
        return
    db = input("  Target database name: ").strip()
    if not re.match(r"^[a-zA-Z0-9_]+$", db):
        core.err("Invalid database name.")
        return
    core.warn(f"Target database '{db}' will be overwritten.")
    confirm = input("  Continue? (yes/no): ").strip()
    if confirm != "yes":
        return
        
    if core.DRY_RUN:
        core.step(f"[dry-run] Would restore {file} into {db}")
    else:
        core.step(f"Restoring {file} into database '{db}' ...")
        with open(file) as f:
            r = subprocess.run(["mysql", "-u", "root", db], stdin=f)
            if r.returncode == 0:
                core.ok(f"Restored {file} into database '{db}'.")
            else:
                core.err("Restore failed.")

# OLD CODE
# def mariadb_menu():
#     while True:
#         menu_header("Manage MariaDB")
#         print("1. List Databases")
#         print("2. Create Database")
#         print("3. Drop Database")
#         print("4. List Users")
#         print("5. Create User")
#         print("6. Drop User")
#         print("7. Grant Privileges")
#         print("8. Revoke Privileges")
#         print("9. Change User Password")
#         print("10. Backup Database")
#         print("11. Restore Database")
#         print("0. Back")
#         menu_separator()
#         choice = input("  Choice: ").strip()
#         if not choice.isdigit():
#             warn("Please enter a number.")
#             continue
#         if choice == "1":
#             mariadb_list_databases()
#         elif choice == "2":
#             mariadb_create_database()
#         elif choice == "3":
#             mariadb_drop_database()
#         elif choice == "4":
#             mariadb_list_users()
#         elif choice == "5":
#             mariadb_create_user()
#         elif choice == "6":
#             mariadb_drop_user()
#         elif choice == "7":
#             mariadb_grant_privileges()
#         elif choice == "8":
#             mariadb_revoke_privileges()
#         elif choice == "9":
#             mariadb_change_password()
#         elif choice == "10":
#             mariadb_backup()
#         elif choice == "11":
#             mariadb_restore()
#         elif choice == "0":
#             break
#         else:
#             warn("Invalid choice.")
# OLD CODE END

# OLD CODE
# def mariadb_inspect_database():
#     mariadb_list_databases()
#     db = input("\n  Database name to inspect: ").strip()
#     if not db:
#         return
#     if not re.match(r"^[a-zA-Z0-9_]+$", db):
#         err("Invalid database name.")
#         return
#     res = mariadb_run_sql(f"SHOW TABLES FROM `{db}`;", fetch=True)
#     if not res:
#         err(f"Database '{db}' does not exist or has no tables.")
#         return
#     step(f"Tables in '{db}':")
#     for line in res.splitlines():
#         if line.startswith(f"Tables_in_{db}"):
#             continue
#         line = line.strip()
#         if line:
#             print(f"    - {line}")
#     while True:
#         table = input("\n  Enter table name to inspect (or 0 to go back): ").strip()
#         if not table or table == "0":
#             break
#         if not re.match(r"^[a-zA-Z0-9_]+$", table):
#             err("Invalid table name.")
#             continue
#         res_desc = mariadb_run_sql(f"DESCRIBE `{db}`.`{table}`;", fetch=True)
#         if not res_desc:
#             err(f"Table '{table}' does not exist.")
#             step(f"Tables in '{db}':")
#             for line in res.splitlines():
#                 if line.startswith(f"Tables_in_{db}"):
#                     continue
#                 line = line.strip()
#                 if line:
#                     print(f"    - {line}")
#             continue
#         step(f"Schema for `{db}`.`{table}`:")
#         for line in res_desc.splitlines():
#             print(f"    {line}")
# OLD CODE END

def mariadb_inspect_database():
    res_db = mariadb_run_sql("SHOW DATABASES;", fetch=True)
    if not res_db:
        return
        
    exclude = {"information_schema", "performance_schema", "mysql", "sys"}
    databases = []
    for line in res_db.splitlines():
        line = line.strip()
        if line and line != "Database" and line not in exclude:
            databases.append(line)
            
    if not databases:
        core.warn("No user databases found.")
        return
        
    while True:
        core.menu_header("Inspect Database - Select DB")
        for i, d in enumerate(databases, 1):
            print(f"{i}. {d}")
        print("0. Back")
        core.menu_separator()
        
        choice = input("  Choice: ").strip()
        if not choice:
            continue
        if choice == "0":
            return
            
        if not choice.isdigit() or not (1 <= int(choice) <= len(databases)):
            core.warn("Invalid choice.")
            continue
            
        db = databases[int(choice) - 1]
        break

    while True:
        res = mariadb_run_sql(f"SHOW TABLES FROM `{db}`;", fetch=True)
        if not res:
            core.err(f"Database '{db}' does not exist or has no tables.")
            return
            
        tables = []
        for line in res.splitlines():
            if line.startswith(f"Tables_in_{db}"):
                continue
            line = line.strip()
            if line:
                tables.append(line)
                
        if not tables:
            core.err(f"No tables found in '{db}'.")
            return
            
        core.menu_header(f"Inspect Database: {db} - Select Table")
        for i, t in enumerate(tables, 1):
            print(f"{i}. {t}")
        print("0. Back")
        core.menu_separator()
        
        choice = input("  Choice: ").strip()
        if not choice:
            continue
        if choice == "0":
            break
            
        if not choice.isdigit() or not (1 <= int(choice) <= len(tables)):
            core.warn("Invalid choice.")
            continue
            
        table = tables[int(choice) - 1]
        
        res_desc = mariadb_run_sql(f"DESCRIBE `{db}`.`{table}`;", fetch=True)
        if not res_desc:
            core.err(f"Table '{table}' does not exist.")
            continue
            
        core.step(f"Schema for `{db}`.`{table}`:")
        for line in res_desc.splitlines():
            print(f"    {line}")
            
        core.warn("Selecting all rows from a large table might flood the terminal.")
        confirm = core.prompt_confirm("Limit output to 50 rows?", default="yes")
        
        limit_clause = " LIMIT 50" if confirm else ""
        res_data = mariadb_run_sql(f"SELECT * FROM `{db}`.`{table}`{limit_clause};", fetch=True)
        
        core.step(f"Data in `{db}`.`{table}`:")
        if not res_data:
            print("    (Empty set)")
        else:
            for line in res_data.splitlines():
                print(f"    {line}")
        
        input("\n  Press Enter to continue...")

def mariadb_databases_menu():
    while True:
        core.menu_header("Manage Databases")
        print("1. List Databases")
        print("2. Create Database")
        print("3. Drop Database")
        print("4. Inspect Database")
        print("5. Backup Database")
        print("6. Restore Database")
        print("0. Back")
        core.menu_separator()
        
        choice = input("  Choice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
            
        if choice == "1":
            mariadb_list_databases()
        elif choice == "2":
            mariadb_create_database()
        elif choice == "3":
            mariadb_drop_database()
        elif choice == "4":
            mariadb_inspect_database()
        elif choice == "5":
            mariadb_backup()
        elif choice == "6":
            mariadb_restore()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")

def mariadb_users_menu():
    while True:
        core.menu_header("Manage Users")
        print("1. List Users")
        print("2. Create User")
        print("3. Drop User")
        print("4. Change User Password")
        print("5. Grant Privileges")
        print("6. Revoke Privileges")
        print("0. Back")
        core.menu_separator()
        
        choice = input("  Choice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
            
        if choice == "1":
            mariadb_list_users()
        elif choice == "2":
            mariadb_create_user()
        elif choice == "3":
            mariadb_drop_user()
        elif choice == "4":
            mariadb_change_password()
        elif choice == "5":
            mariadb_grant_privileges()
        elif choice == "6":
            mariadb_revoke_privileges()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")

def mariadb_menu():
    while True:
        core.menu_header("Manage MariaDB")
        print("1. Manage Databases")
        print("2. Manage Users")
        print("0. Back")
        core.menu_separator()
        
        choice = input("  Choice: ").strip()
        if not choice.isdigit():
            core.warn("Please enter a number.")
            continue
            
        if choice == "1":
            mariadb_databases_menu()
        elif choice == "2":
            mariadb_users_menu()
        elif choice == "0":
            break
        else:
            core.warn("Invalid choice.")
