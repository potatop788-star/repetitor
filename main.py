import tkinter as tk
from tkinter import ttk, messagebox
import ttkbootstrap as tb
from ttkbootstrap.constants import *
import pymysql
from db_config import DB_CONFIG
import hashlib
from datetime import datetime
from decimal import Decimal

# ------------------- БАЗА ДАННЫХ -------------------
class Database:
    @staticmethod
    def get_connection():
        return pymysql.connect(**DB_CONFIG, cursorclass=pymysql.cursors.DictCursor)

    @staticmethod
    def init_db():
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                # Добавляем столбцы, если их нет
                cur.execute("SHOW COLUMNS FROM tutors LIKE 'city'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE tutors ADD city VARCHAR(100) DEFAULT ''")
                cur.execute("SHOW COLUMNS FROM tutors LIKE 'format'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE tutors ADD format ENUM('online','offline') DEFAULT 'online'")
                cur.execute("SHOW COLUMNS FROM users LIKE 'password_hash'")
                if not cur.fetchone():
                    cur.execute("ALTER TABLE users ADD password_hash VARCHAR(255) DEFAULT NULL")
                # Таблица связи родитель-ученик
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS parent_students (
                        parent_id INT NOT NULL,
                        student_id INT NOT NULL,
                        PRIMARY KEY (parent_id, student_id),
                        FOREIGN KEY (parent_id) REFERENCES parents(user_id) ON DELETE CASCADE,
                        FOREIGN KEY (student_id) REFERENCES students(user_id) ON DELETE CASCADE
                    )
                """)
                # Таблица предметов репетитора
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS tutor_subject (
                        tutor_id INT NOT NULL,
                        subject_id INT NOT NULL,
                        PRIMARY KEY (tutor_id, subject_id),
                        FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE,
                        FOREIGN KEY (subject_id) REFERENCES subjects(subject_id) ON DELETE CASCADE
                    )
                """)
                # Разрешаем NULL для parent_id в lessons
                cur.execute("SHOW COLUMNS FROM lessons LIKE 'parent_id'")
                col_info = cur.fetchone()
                if col_info and col_info.get('Null') == 'NO':
                    cur.execute("ALTER TABLE lessons MODIFY parent_id INT NULL")
                # Базовые предметы
                cur.execute("SELECT COUNT(*) as cnt FROM subjects")
                if cur.fetchone()['cnt'] == 0:
                    subjects = [('Математика', 'Алгебра, геометрия', '7-11'),
                                ('Русский язык', 'Грамматика', '1-11'),
                                ('Английский язык', 'Разговорный', '1-11'),
                                ('Физика', 'Механика, оптика', '7-11'),
                                ('Химия', 'Органика', '8-11'),
                                ('История', 'Российская и всемирная', '5-11')]
                    for name, desc, age in subjects:
                        cur.execute("INSERT INTO subjects (name, description, age_category) VALUES (%s,%s,%s)",
                                    (name, desc, age))
                conn.commit()
        finally:
            conn.close()

    @staticmethod
    def get_user_by_email(email):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT u.*, 
                           CASE 
                               WHEN t.user_id IS NOT NULL THEN 'tutor'
                               WHEN s.user_id IS NOT NULL THEN 'student'
                               WHEN p.user_id IS NOT NULL THEN 'parent'
                               ELSE 'coordinator'
                           END as role,
                           t.university, t.specialty, t.course, t.rating, t.cost_per_hour, t.city, t.format as tutor_format,
                           s.class, s.age, s.school
                    FROM users u
                    LEFT JOIN tutors t ON u.user_id = t.user_id
                    LEFT JOIN students s ON u.user_id = s.user_id
                    LEFT JOIN parents p ON u.user_id = p.user_id
                    WHERE u.email = %s
                """, (email,))
                return cur.fetchone()
        finally:
            conn.close()

    @staticmethod
    def get_user_by_id(user_id):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT u.*, 
                           CASE 
                               WHEN t.user_id IS NOT NULL THEN 'tutor'
                               WHEN s.user_id IS NOT NULL THEN 'student'
                               WHEN p.user_id IS NOT NULL THEN 'parent'
                               ELSE 'coordinator'
                           END as role,
                           t.university, t.specialty, t.course, t.rating, t.cost_per_hour, t.city, t.format as tutor_format,
                           s.class, s.age, s.school
                    FROM users u
                    LEFT JOIN tutors t ON u.user_id = t.user_id
                    LEFT JOIN students s ON u.user_id = s.user_id
                    LEFT JOIN parents p ON u.user_id = p.user_id
                    WHERE u.user_id = %s
                """, (user_id,))
                return cur.fetchone()
        finally:
            conn.close()

    @staticmethod
    def authenticate(email, password):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT user_id, email, full_name, verification_status, password_hash FROM users WHERE email = %s", (email,))
                user = cur.fetchone()
                if user and user['password_hash'] and user['password_hash'] == hashlib.sha256(password.encode()).hexdigest():
                    if user['verification_status'] != 'verified':
                        return None, "Аккаунт не подтверждён координатором"
                    return user, None
                return None, "Неверный email или пароль"
        finally:
            conn.close()

    @staticmethod
    def create_user(full_name, email, phone, password, role, extra):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO users (full_name, email, phone, registration_date, verification_status, password_hash)
                    VALUES (%s, %s, %s, CURDATE(), 'pending', %s)
                """, (full_name, email, phone, hashlib.sha256(password.encode()).hexdigest()))
                user_id = cur.lastrowid
                if role == 'tutor':
                    cur.execute("""
                        INSERT INTO tutors (user_id, university, specialty, course, cost_per_hour, city, format)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, (user_id, extra.get('university'), extra.get('specialty'), extra.get('course'),
                          extra.get('cost_per_hour'), extra.get('city'), extra.get('tutor_format', 'online')))
                    subject_id = extra.get('subject_id')
                    if subject_id:
                        cur.execute("INSERT INTO tutor_subject (tutor_id, subject_id) VALUES (%s, %s)", (user_id, subject_id))
                elif role == 'student':
                    cur.execute("""
                        INSERT INTO students (user_id, class, age, school)
                        VALUES (%s, %s, %s, %s)
                    """, (user_id, extra.get('class'), extra.get('age'), extra.get('school')))
                elif role == 'parent':
                    cur.execute("INSERT INTO parents (user_id) VALUES (%s)", (user_id,))
                    if extra.get('student_name'):
                        cur.execute("""
                            INSERT INTO users (full_name, email, phone, registration_date, verification_status, password_hash)
                            VALUES (%s, %s, %s, CURDATE(), 'pending', %s)
                        """, (extra['student_name'], extra.get('student_email', email+'_student'),
                              extra.get('student_phone', phone),
                              hashlib.sha256(extra.get('student_password', '123').encode()).hexdigest()))
                        student_id = cur.lastrowid
                        cur.execute("""
                            INSERT INTO students (user_id, class, age, school)
                            VALUES (%s, %s, %s, %s)
                        """, (student_id, extra.get('student_class'), extra.get('student_age'), extra.get('student_school')))
                        cur.execute("INSERT INTO parent_students (parent_id, student_id) VALUES (%s, %s)", (user_id, student_id))
                conn.commit()
                return user_id
        finally:
            conn.close()

    @staticmethod
    def get_subjects():
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT subject_id, name FROM subjects")
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def search_tutors(filters):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                sql = """
                    SELECT u.user_id, u.full_name, u.email, u.phone,
                           t.university, t.specialty, t.course, t.rating, t.cost_per_hour, t.city, t.format as tutor_format
                    FROM users u
                    JOIN tutors t ON u.user_id = t.user_id
                    WHERE u.verification_status = 'verified'
                """
                params = []
                if filters.get('min_cost'):
                    sql += " AND t.cost_per_hour >= %s"
                    params.append(filters['min_cost'])
                if filters.get('max_cost'):
                    sql += " AND t.cost_per_hour <= %s"
                    params.append(filters['max_cost'])
                if filters.get('format'):
                    sql += " AND t.format = %s"
                    params.append(filters['format'])
                if filters.get('city'):
                    sql += " AND t.city LIKE %s"
                    params.append(f"%{filters['city']}%")
                if filters.get('subject'):
                    sql += " AND EXISTS (SELECT 1 FROM tutor_subject ts WHERE ts.tutor_id = t.user_id AND ts.subject_id = (SELECT subject_id FROM subjects WHERE name = %s))"
                    params.append(filters['subject'])
                sql += " ORDER BY t.rating DESC"
                cur.execute(sql, params)
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def book_lesson(tutor_id, student_id, parent_id, subject_id, date_time, duration, format_type):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO lessons (tutor_id, student_id, parent_id, subject_id, date_time, duration, format, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'planned')
                """, (tutor_id, student_id, parent_id, subject_id, date_time, duration, format_type))
                lesson_id = cur.lastrowid
                conn.commit()
                return lesson_id
        finally:
            conn.close()

    @staticmethod
    def get_lessons(user_id, role):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                if role == 'tutor':
                    cur.execute("""
                        SELECT l.lesson_id, l.date_time, l.duration, l.format, l.status,
                               u.full_name as student_name, sub.name as subject_name
                        FROM lessons l
                        JOIN students s ON l.student_id = s.user_id
                        JOIN users u ON s.user_id = u.user_id
                        JOIN subjects sub ON l.subject_id = sub.subject_id
                        WHERE l.tutor_id = %s
                        ORDER BY l.date_time DESC
                    """, (user_id,))
                elif role == 'student':
                    cur.execute("""
                        SELECT l.lesson_id, l.date_time, l.duration, l.format, l.status,
                               tu.full_name as tutor_name, sub.name as subject_name
                        FROM lessons l
                        JOIN tutors t ON l.tutor_id = t.user_id
                        JOIN users tu ON t.user_id = tu.user_id
                        JOIN subjects sub ON l.subject_id = sub.subject_id
                        WHERE l.student_id = %s
                        ORDER BY l.date_time DESC
                    """, (user_id,))
                elif role == 'parent':
                    cur.execute("""
                        SELECT l.lesson_id, l.date_time, l.duration, l.format, l.status,
                               tu.full_name as tutor_name, stu.full_name as student_name, sub.name as subject_name
                        FROM lessons l
                        JOIN tutors t ON l.tutor_id = t.user_id
                        JOIN users tu ON t.user_id = tu.user_id
                        JOIN students s ON l.student_id = s.user_id
                        JOIN users stu ON s.user_id = stu.user_id
                        JOIN subjects sub ON l.subject_id = sub.subject_id
                        WHERE l.parent_id = %s
                        ORDER BY l.date_time DESC
                    """, (user_id,))
                else:
                    return []
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def update_lesson_status(lesson_id, status):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE lessons SET status = %s WHERE lesson_id = %s", (status, lesson_id))
                conn.commit()
        finally:
            conn.close()

    @staticmethod
    def add_assessment(lesson_id, knowledge_score, comment):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO assessments (lesson_id, knowledge_score, comment, assessment_date)
                    VALUES (%s, %s, %s, CURDATE())
                    ON DUPLICATE KEY UPDATE knowledge_score = %s, comment = %s
                """, (lesson_id, knowledge_score, comment, knowledge_score, comment))
                conn.commit()
        finally:
            conn.close()

    @staticmethod
    def add_review(lesson_id, quality_score, review_text):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO reviews (lesson_id, quality_score, review_text, review_date)
                    VALUES (%s, %s, %s, CURDATE())
                    ON DUPLICATE KEY UPDATE quality_score = %s, review_text = %s
                """, (lesson_id, quality_score, review_text, quality_score, review_text))
                cur.execute("""
                    UPDATE tutors t
                    SET rating = (
                        SELECT AVG(quality_score) FROM reviews r
                        JOIN lessons l ON r.lesson_id = l.lesson_id
                        WHERE l.tutor_id = t.user_id
                    )
                    WHERE t.user_id = (SELECT tutor_id FROM lessons WHERE lesson_id = %s)
                """, (lesson_id,))
                conn.commit()
                return True
        except Exception:
            return False

    @staticmethod
    def create_payment(lesson_id, amount):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO payments (lesson_id, amount, status, payment_date)
                    VALUES (%s, %s, 'paid', CURDATE())
                """, (lesson_id, amount))
                conn.commit()
                return True
        except:
            return False

    @staticmethod
    def get_progress(student_id):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT a.knowledge_score, a.assessment_date, sub.name as subject_name
                    FROM assessments a
                    JOIN lessons l ON a.lesson_id = l.lesson_id
                    JOIN subjects sub ON l.subject_id = sub.subject_id
                    WHERE l.student_id = %s
                    ORDER BY a.assessment_date
                """, (student_id,))
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def get_children(parent_id):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT u.user_id, u.full_name, s.class, s.age, s.school
                    FROM parent_students ps
                    JOIN students s ON ps.student_id = s.user_id
                    JOIN users u ON s.user_id = u.user_id
                    WHERE ps.parent_id = %s
                """, (parent_id,))
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def get_all_users():
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT u.user_id, u.full_name, u.email, u.phone, u.verification_status,
                           CASE WHEN t.user_id IS NOT NULL THEN 'tutor'
                                WHEN s.user_id IS NOT NULL THEN 'student'
                                WHEN p.user_id IS NOT NULL THEN 'parent'
                                ELSE 'coordinator' END as role,
                           t.university, t.specialty, t.course, t.cost_per_hour, t.city, t.format,
                           s.class, s.age, s.school
                    FROM users u
                    LEFT JOIN tutors t ON u.user_id = t.user_id
                    LEFT JOIN students s ON u.user_id = s.user_id
                    LEFT JOIN parents p ON u.user_id = p.user_id
                    ORDER BY u.registration_date DESC
                """)
                return cur.fetchall()
        finally:
            conn.close()

    @staticmethod
    def update_user_by_coordinator(user_id, data):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET full_name=%s, email=%s, phone=%s, verification_status=%s WHERE user_id=%s",
                            (data['full_name'], data['email'], data['phone'], data['verification_status'], user_id))
                role = data['role']
                if role == 'tutor':
                    cur.execute("""
                        UPDATE tutors SET university=%s, specialty=%s, course=%s, cost_per_hour=%s, city=%s, format=%s
                        WHERE user_id=%s
                    """, (data['university'], data['specialty'], data['course'],
                          data['cost_per_hour'], data['city'], data['format'], user_id))
                elif role == 'student':
                    cur.execute("""
                        UPDATE students SET class=%s, age=%s, school=%s WHERE user_id=%s
                    """, (data['class'], data['age'], data['school'], user_id))
                conn.commit()
                return True
        except Exception as e:
            print("Ошибка update_user_by_coordinator:", e)
            return False

    @staticmethod
    def delete_user(user_id):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM tutor_subject WHERE tutor_id = %s", (user_id,))
                cur.execute("DELETE FROM parent_students WHERE parent_id = %s OR student_id = %s", (user_id, user_id))
                cur.execute("""
                    DELETE FROM assessments WHERE lesson_id IN (
                        SELECT lesson_id FROM lessons WHERE tutor_id = %s OR student_id = %s OR parent_id = %s
                    )
                """, (user_id, user_id, user_id))
                cur.execute("""
                    DELETE FROM reviews WHERE lesson_id IN (
                        SELECT lesson_id FROM lessons WHERE tutor_id = %s OR student_id = %s OR parent_id = %s
                    )
                """, (user_id, user_id, user_id))
                cur.execute("""
                    DELETE FROM payments WHERE lesson_id IN (
                        SELECT lesson_id FROM lessons WHERE tutor_id = %s OR student_id = %s OR parent_id = %s
                    )
                """, (user_id, user_id, user_id))
                cur.execute("DELETE FROM lessons WHERE tutor_id = %s OR student_id = %s OR parent_id = %s", (user_id, user_id, user_id))
                cur.execute("DELETE FROM tutors WHERE user_id = %s", (user_id,))
                cur.execute("DELETE FROM students WHERE user_id = %s", (user_id,))
                cur.execute("DELETE FROM parents WHERE user_id = %s", (user_id,))
                cur.execute("DELETE FROM users WHERE user_id = %s", (user_id,))
                conn.commit()
                return True
        except Exception as e:
            print("Ошибка delete_user:", e)
            return False

    @staticmethod
    def get_financial_report(start_date, end_date):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT SUM(amount) as total, COUNT(*) as count
                    FROM payments
                    WHERE payment_date BETWEEN %s AND %s AND status = 'paid'
                """, (start_date, end_date))
                return cur.fetchone()
        finally:
            conn.close()


# ------------------- ГЛАВНОЕ ПРИЛОЖЕНИЕ -------------------
class TutorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Репетитор - Студент-школьник")
        self.root.geometry("1100x750")
        self.style = tb.Style(theme='flatly')
        self.root.configure(bg='#f4f7fc')
        self.current_user = None
        Database.init_db()
        self.show_login()

    def clear_window(self):
        for widget in self.root.winfo_children():
            widget.destroy()

    def show_login(self):
        self.clear_window()
        card = tb.Frame(self.root, bootstyle="light", borderwidth=2, relief="ridge")
        card.place(relx=0.5, rely=0.5, anchor='center', width=400, height=380)
        tb.Label(card, text="Авторизация", font=('Segoe UI', 20, 'bold')).pack(pady=25)
        tb.Label(card, text="Email", font=('Segoe UI', 10)).pack(anchor='w', padx=30)
        email_entry = tb.Entry(card, width=35)
        email_entry.pack(padx=30, pady=(0,10))
        tb.Label(card, text="Пароль", font=('Segoe UI', 10)).pack(anchor='w', padx=30)
        pass_entry = tb.Entry(card, width=35, show='*')
        pass_entry.pack(padx=30, pady=(0,20))
        def do_login():
            user, error = Database.authenticate(email_entry.get(), pass_entry.get())
            if user:
                self.current_user = Database.get_user_by_id(user['user_id'])
                self.show_dashboard()
            else:
                messagebox.showerror("Ошибка", error)
        tb.Button(card, text="Вход", command=do_login, bootstyle="primary", width=20).pack(pady=5)
        tb.Button(card, text="Регистрация", command=self.show_register, bootstyle="secondary", width=20).pack(pady=10)

    def show_register(self):
        self.clear_window()
        main_frame = tb.Frame(self.root, bootstyle="light")
        main_frame.pack(fill='both', expand=True, padx=40, pady=40)
        tb.Label(main_frame, text="Регистрация", font=('Segoe UI', 20, 'bold')).pack(pady=10)
        role_var = tk.StringVar(value='student')
        role_frame = tb.Frame(main_frame)
        role_frame.pack()
        tb.Radiobutton(role_frame, text="Ученик", variable=role_var, value='student', bootstyle="primary").pack(side='left', padx=10)
        tb.Radiobutton(role_frame, text="Родитель", variable=role_var, value='parent', bootstyle="primary").pack(side='left', padx=10)
        tb.Radiobutton(role_frame, text="Репетитор", variable=role_var, value='tutor', bootstyle="primary").pack(side='left', padx=10)

        form_frame = tb.Frame(main_frame)
        form_frame.pack(pady=20)
        entries = {}

        def update_form(*args):
            for widget in form_frame.winfo_children():
                widget.destroy()
            role = role_var.get()
            common = [("ФИО", "full_name"), ("Email", "email"), ("Телефон", "phone"), ("Пароль", "password")]
            for i, (label, key) in enumerate(common):
                tb.Label(form_frame, text=label).grid(row=i, column=0, sticky='w', padx=5, pady=5)
                e = tb.Entry(form_frame, width=30)
                e.grid(row=i, column=1, padx=5, pady=5)
                entries[key] = e
            row = len(common)
            if role == 'tutor':
                extra = [("ВУЗ", "university"), ("Специальность", "specialty"), ("Курс", "course"),
                         ("Стоимость в час", "cost_per_hour"), ("Город", "city"), ("Формат (online/offline)", "format")]
                for label, key in extra:
                    tb.Label(form_frame, text=label).grid(row=row, column=0, sticky='w', padx=5, pady=5)
                    e = tb.Entry(form_frame, width=30)
                    e.grid(row=row, column=1, padx=5, pady=5)
                    entries[key] = e
                    row += 1
                subjects = Database.get_subjects()
                subject_names = [s['name'] for s in subjects]
                tb.Label(form_frame, text="Предмет").grid(row=row, column=0, sticky='w', padx=5, pady=5)
                subject_combo = ttk.Combobox(form_frame, values=subject_names, state='readonly', width=27)
                subject_combo.grid(row=row, column=1, padx=5, pady=5)
                entries['subject'] = subject_combo
                row += 1
            elif role == 'student':
                extra = [("Класс", "class"), ("Возраст", "age"), ("Школа", "school")]
                for label, key in extra:
                    tb.Label(form_frame, text=label).grid(row=row, column=0, sticky='w', padx=5, pady=5)
                    e = tb.Entry(form_frame, width=30)
                    e.grid(row=row, column=1, padx=5, pady=5)
                    entries[key] = e
                    row += 1
            elif role == 'parent':
                tb.Label(form_frame, text="Имя ученика (если есть)").grid(row=row, column=0, sticky='w', padx=5, pady=5)
                e = tb.Entry(form_frame, width=30)
                e.grid(row=row, column=1, padx=5, pady=5)
                entries['student_name'] = e
                row += 1
                for label, key in [("Класс ученика", "student_class"), ("Возраст ученика", "student_age"), ("Школа ученика", "student_school")]:
                    tb.Label(form_frame, text=label).grid(row=row, column=0, sticky='w', padx=5, pady=5)
                    e = tb.Entry(form_frame, width=30)
                    e.grid(row=row, column=1, padx=5, pady=5)
                    entries[key] = e
                    row += 1
        role_var.trace('w', update_form)
        update_form()

        def do_register():
            role = role_var.get()
            extra = {}
            if role == 'tutor':
                extra = {k: entries[k].get() for k in ['university','specialty','course','cost_per_hour','city','format']}
                subject_name = entries.get('subject').get() if entries.get('subject') else None
                if subject_name:
                    subjects = Database.get_subjects()
                    for s in subjects:
                        if s['name'] == subject_name:
                            extra['subject_id'] = s['subject_id']
                            break
            elif role == 'student':
                extra = {k: entries[k].get() for k in ['class','age','school']}
            elif role == 'parent':
                extra = {k: entries.get(k, tk.StringVar()).get() for k in ['student_name','student_class','student_age','student_school']}
            try:
                Database.create_user(
                    full_name=entries['full_name'].get(),
                    email=entries['email'].get(),
                    phone=entries['phone'].get(),
                    password=entries['password'].get(),
                    role=role,
                    extra=extra
                )
                messagebox.showinfo("Успех", "Регистрация выполнена! Дождитесь подтверждения координатора.")
                self.show_login()
            except Exception as e:
                messagebox.showerror("Ошибка", str(e))
        tb.Button(main_frame, text="Зарегистрироваться", command=do_register, bootstyle="success").pack(pady=20)
        tb.Button(main_frame, text="Назад", command=self.show_login, bootstyle="secondary").pack()

    def show_dashboard(self):
        self.clear_window()
        user = self.current_user
        role = user['role']
        top_frame = tb.Frame(self.root, bootstyle="light", height=60)
        top_frame.pack(fill='x', side='top', pady=(0,5))
        tb.Label(top_frame, text=f"👋 Здравствуйте, {user['full_name']}", font=('Segoe UI', 12)).pack(side='left', padx=20)
        tb.Button(top_frame, text="Выйти", command=self.logout, bootstyle="danger-outline").pack(side='right', padx=20, pady=10)

        container = tb.Frame(self.root)
        container.pack(fill='both', expand=True, padx=10, pady=10)
        container.columnconfigure(0, weight=1)
        container.columnconfigure(1, weight=4)
        container.rowconfigure(0, weight=1)

        menu_frame = tb.Frame(container, bootstyle="light", width=220)
        menu_frame.grid(row=0, column=0, sticky='nsew', padx=(0,10))
        menu_frame.grid_propagate(False)
        content_frame = tb.Frame(container, bootstyle="light")
        content_frame.grid(row=0, column=1, sticky='nsew')
        content_frame.columnconfigure(0, weight=1)
        content_frame.rowconfigure(0, weight=1)

        def show_content(widget_func):
            for w in content_frame.winfo_children():
                w.destroy()
            inner = tb.Frame(content_frame)
            inner.pack(fill='both', expand=True, padx=20, pady=20)
            widget_func(inner)

        if role == 'tutor':
            buttons = [("📚 Мои занятия", self.tutor_lessons), ("⭐ Оценить ученика", self.tutor_assess), ("✏️ Профиль", self.edit_profile)]
        elif role == 'student':
            buttons = [("🔍 Поиск репетитора", self.student_search), ("📅 Мои занятия", self.student_lessons), ("📈 Мой прогресс", self.student_progress), ("✏️ Профиль", self.edit_profile)]
        elif role == 'parent':
            buttons = [("🔍 Поиск репетитора", self.parent_search), 
                       ("👨‍👩‍👧 Занятия детей", self.parent_lessons),
                       ("📊 Прогресс детей", self.parent_progress),
                       ("✏️ Профиль", self.edit_profile)]
        elif role == 'coordinator':
            buttons = [("👥 Пользователи", self.coord_users), ("💰 Финансовый отчёт", self.coord_report), ("✏️ Профиль", self.edit_profile)]
        else:
            buttons = []

        for text, func in buttons:
            btn = tb.Button(menu_frame, text=text, command=lambda f=func: show_content(f), bootstyle="secondary", width=20)
            btn.pack(pady=5, padx=10, fill='x')
        if buttons:
            show_content(buttons[0][1])

    # ------------------- ПРОФИЛЬ -------------------
    def edit_profile(self, parent_frame):
        user = self.current_user
        frame = parent_frame
        tb.Label(frame, text="Редактирование профиля", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,20))
        photo_label = tk.Label(frame, text="ФОТО", bg='gray', width=15, height=5, relief='ridge')
        photo_label.pack(pady=10)
        form = tb.Frame(frame)
        form.pack()
        fields = [("ФИО", "full_name"), ("Телефон", "phone")]
        entries = {}
        for i, (label, key) in enumerate(fields):
            tb.Label(form, text=label).grid(row=i, column=0, padx=5, pady=5, sticky='w')
            e = tb.Entry(form, width=40)
            e.insert(0, user.get(key, ''))
            e.grid(row=i, column=1, padx=5, pady=5)
            entries[key] = e
        if user['role'] == 'tutor':
            extra = [("ВУЗ", "university"), ("Специальность", "specialty"), ("Курс", "course"),
                     ("Стоимость/час", "cost_per_hour"), ("Город", "city"), ("Формат", "tutor_format")]
            for i, (label, key) in enumerate(extra, start=len(fields)):
                tb.Label(form, text=label).grid(row=i, column=0, padx=5, pady=5, sticky='w')
                e = tb.Entry(form, width=40)
                e.insert(0, user.get(key, ''))
                e.grid(row=i, column=1, padx=5, pady=5)
                entries[key] = e
        elif user['role'] == 'student':
            extra = [("Класс", "class"), ("Возраст", "age"), ("Школа", "school")]
            for i, (label, key) in enumerate(extra, start=len(fields)):
                tb.Label(form, text=label).grid(row=i, column=0, padx=5, pady=5, sticky='w')
                e = tb.Entry(form, width=40)
                e.insert(0, user.get(key, ''))
                e.grid(row=i, column=1, padx=5, pady=5)
                entries[key] = e
        def save():
            conn = Database.get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("UPDATE users SET full_name=%s, phone=%s WHERE user_id=%s",
                                (entries['full_name'].get(), entries['phone'].get(), user['user_id']))
                    if user['role'] == 'tutor':
                        cur.execute("""
                            UPDATE tutors SET university=%s, specialty=%s, course=%s, cost_per_hour=%s, city=%s, format=%s
                            WHERE user_id=%s
                        """, (entries['university'].get(), entries['specialty'].get(), entries['course'].get(),
                              entries['cost_per_hour'].get(), entries['city'].get(), entries['tutor_format'].get(), user['user_id']))
                    elif user['role'] == 'student':
                        cur.execute("UPDATE students SET class=%s, age=%s, school=%s WHERE user_id=%s",
                                    (entries['class'].get(), entries['age'].get(), entries['school'].get(), user['user_id']))
                    conn.commit()
                    messagebox.showinfo("Успех", "Профиль обновлён")
                    self.current_user = Database.get_user_by_id(user['user_id'])
            finally:
                conn.close()
        tb.Button(frame, text="Сохранить", command=save, bootstyle="success").pack(pady=20)

    # ------------------- СТУДЕНТ -------------------
    def student_search(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="🔍 Поиск репетиторов", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        filter_frame = tb.LabelFrame(parent_frame, text="Фильтры")
        filter_frame.pack(fill='x', pady=10)
        row_f = 0
        tb.Label(filter_frame, text="Цена от (₽):").grid(row=row_f, column=0, padx=5, pady=5, sticky='e')
        min_cost = tb.Entry(filter_frame, width=12)
        min_cost.grid(row=row_f, column=1, padx=5)
        tb.Label(filter_frame, text="до:").grid(row=row_f, column=2, padx=5)
        max_cost = tb.Entry(filter_frame, width=12)
        max_cost.grid(row=row_f, column=3, padx=5)
        tb.Label(filter_frame, text="Формат:").grid(row=row_f, column=4, padx=10)
        format_var = tk.StringVar()
        format_combo = ttk.Combobox(filter_frame, textvariable=format_var, values=['', 'online', 'offline'], width=10)
        format_combo.grid(row=row_f, column=5, padx=5)
        tb.Label(filter_frame, text="Город:").grid(row=row_f+1, column=0, padx=5, sticky='e')
        city_entry = tb.Entry(filter_frame, width=15)
        city_entry.grid(row=row_f+1, column=1, padx=5)
        tb.Label(filter_frame, text="Предмет:").grid(row=row_f+1, column=2, padx=5, sticky='e')
        subjects = Database.get_subjects()
        subject_names = [''] + [s['name'] for s in subjects]
        subject_var = tk.StringVar()
        subject_combo = ttk.Combobox(filter_frame, textvariable=subject_var, values=subject_names, width=15)
        subject_combo.grid(row=row_f+1, column=3, padx=5)

        canvas = tk.Canvas(parent_frame, bg='#f4f7fc', highlightthickness=0)
        scrollbar = ttk.Scrollbar(parent_frame, orient='vertical', command=canvas.yview)
        results_frame = tb.Frame(canvas)
        results_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0,0), window=results_frame, anchor='nw')
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

        def apply_filters():
            for w in results_frame.winfo_children():
                w.destroy()
            filters = {
                'min_cost': min_cost.get() or None,
                'max_cost': max_cost.get() or None,
                'format': format_var.get() or None,
                'city': city_entry.get() or None,
                'subject': subject_var.get() or None
            }
            tutors = Database.search_tutors(filters)
            if not tutors:
                tb.Label(results_frame, text="Репетиторы не найдены", bootstyle="secondary").pack(pady=20)
                return
            for tutor in tutors:
                card = tb.Frame(results_frame, bootstyle="light", borderwidth=1, relief="solid")
                card.pack(fill='x', pady=5, padx=5)
                card.columnconfigure(1, weight=1)
                avatar = tk.Label(card, text="📷", font=('Segoe UI', 24), width=4, height=2, bg='#e9ecef')
                avatar.grid(row=0, column=0, rowspan=3, padx=10, pady=10)
                name_label = tb.Label(card, text=tutor['full_name'], font=('Segoe UI', 12, 'bold'))
                name_label.grid(row=0, column=1, sticky='w', padx=5, pady=(10,0))
                rating = tutor['rating'] or 0
                stars = "⭐" * int(round(rating)) + "☆" * (5 - int(round(rating)))
                tb.Label(card, text=f"{stars} {rating:.1f}", font=('Segoe UI', 9)).grid(row=0, column=2, padx=10, sticky='e')
                tb.Label(card, text=f"💰 {tutor['cost_per_hour']} ₽/час • {tutor.get('city', 'Не указан')} • {tutor.get('tutor_format', 'online')}").grid(row=1, column=1, sticky='w', padx=5)
                tb.Label(card, text=f"🎓 {tutor.get('university', '—')}, {tutor.get('specialty', '')}").grid(row=2, column=1, sticky='w', padx=5, pady=(0,10))
                btn = tb.Button(card, text="Записаться", command=lambda t_id=tutor['user_id']: self.book_tutor(t_id, parent_frame), bootstyle="primary-outline", width=12)
                btn.grid(row=1, column=2, rowspan=2, padx=10, sticky='e')
        tb.Button(filter_frame, text="🔍 Найти", command=apply_filters, bootstyle="primary", width=15).grid(row=row_f+1, column=4, columnspan=2, pady=10)
        apply_filters()

    def book_tutor(self, tutor_id, parent_frame):
        win = tb.Toplevel(self.root)
        win.title("Запись на занятие")
        win.geometry("500x550")
        win.resizable(False, False)
        subjects = Database.get_subjects()
        if not subjects:
            messagebox.showerror("Ошибка", "Нет доступных предметов")
            win.destroy()
            return
        subject_dict = {s['name']: s['subject_id'] for s in subjects}
        subject_list = list(subject_dict.keys())
        main = tb.Frame(win, padding=20)
        main.pack(fill='both', expand=True)
        tb.Label(main, text="Бронирование занятия", font=('Segoe UI', 16, 'bold')).pack(pady=(0,20))
        tb.Label(main, text="Дата и время (ГГГГ-ММ-ДД ЧЧ:ММ:СС)", font=('Segoe UI', 10)).pack(anchor='w')
        dt_entry = tb.Entry(main, width=40)
        dt_entry.pack(pady=(0,5))
        tb.Label(main, text="Пример: 2026-06-20 15:30:00", font=('Segoe UI', 8), bootstyle="secondary").pack(anchor='w')
        tb.Label(main, text="Длительность (минуты)", font=('Segoe UI', 10)).pack(anchor='w', pady=(10,0))
        duration_entry = tb.Entry(main, width=20)
        duration_entry.insert(0, "60")
        duration_entry.pack(anchor='w', pady=(0,10))
        tb.Label(main, text="Предмет", font=('Segoe UI', 10)).pack(anchor='w')
        subject_var = tk.StringVar()
        subject_combo = ttk.Combobox(main, textvariable=subject_var, values=subject_list, state='readonly', width=37)
        subject_combo.pack(anchor='w', pady=(0,10))
        if subject_list:
            subject_combo.current(0)
        tb.Label(main, text="Формат", font=('Segoe UI', 10)).pack(anchor='w')
        format_var = tk.StringVar(value="online")
        format_frame = tb.Frame(main)
        format_frame.pack(anchor='w', pady=(0,10))
        tb.Radiobutton(format_frame, text="Онлайн", variable=format_var, value="online", bootstyle="primary").pack(side='left', padx=5)
        tb.Radiobutton(format_frame, text="Оффлайн", variable=format_var, value="offline", bootstyle="primary").pack(side='left', padx=5)

        student_id = self.current_user['user_id']
        if self.current_user['role'] == 'parent':
            conn = Database.get_connection()
            try:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT u.user_id, u.full_name
                        FROM parent_students ps
                        JOIN students s ON ps.student_id = s.user_id
                        JOIN users u ON s.user_id = u.user_id
                        WHERE ps.parent_id = %s
                    """, (self.current_user['user_id'],))
                    children = cur.fetchall()
                    if children:
                        tb.Label(main, text="Выберите ученика", font=('Segoe UI', 10)).pack(anchor='w')
                        child_var = tk.StringVar()
                        child_combo = ttk.Combobox(main, textvariable=child_var, values=[c['full_name'] for c in children], state='readonly', width=37)
                        child_combo.pack(anchor='w', pady=(0,10))
                        if children:
                            child_combo.current(0)
                        def on_child_select(event):
                            nonlocal student_id
                            selected_name = child_var.get()
                            for c in children:
                                if c['full_name'] == selected_name:
                                    student_id = c['user_id']
                                    break
                        child_combo.bind('<<ComboboxSelected>>', on_child_select)
                        on_child_select(None)
            finally:
                conn.close()
        def confirm():
            date_time = dt_entry.get().strip()
            if not date_time:
                messagebox.showerror("Ошибка", "Введите дату и время")
                return
            try:
                duration = int(duration_entry.get())
                if duration <= 0:
                    raise ValueError
            except:
                messagebox.showerror("Ошибка", "Длительность должна быть положительным числом")
                return
            subject_name = subject_var.get()
            if not subject_name or subject_name not in subject_dict:
                messagebox.showerror("Ошибка", "Выберите предмет из списка")
                return
            subject_id = subject_dict[subject_name]
            parent_id = self.current_user['user_id'] if self.current_user['role'] == 'parent' else None
            try:
                lesson_id = Database.book_lesson(tutor_id, student_id, parent_id, subject_id, date_time, duration, format_var.get())
                messagebox.showinfo("Успех", f"Занятие забронировано!\nID: {lesson_id}")
                win.destroy()
                if messagebox.askyesno("Оплата", "Перейти к оплате?"):
                    self.pay_lesson(lesson_id)
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось забронировать:\n{str(e)}")
        tb.Button(main, text="Подтвердить", command=confirm, bootstyle="success", width=20).pack(pady=20)

    def pay_lesson(self, lesson_id):
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT l.lesson_id, t.cost_per_hour, l.duration
                    FROM lessons l
                    JOIN tutors t ON l.tutor_id = t.user_id
                    WHERE l.lesson_id = %s
                """, (lesson_id,))
                lesson = cur.fetchone()
                cost = float(lesson['cost_per_hour'])
                duration = lesson['duration']
                amount = cost * (duration / 60)
                if Database.create_payment(lesson_id, amount):
                    messagebox.showinfo("Оплата", f"Оплачено {amount:.2f} руб.")
                else:
                    messagebox.showerror("Ошибка", "Не удалось оплатить")
        finally:
            conn.close()

    def student_lessons(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="📅 Мои занятия", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        lessons = Database.get_lessons(self.current_user['user_id'], 'student')
        if not lessons:
            tb.Label(parent_frame, text="Нет занятий", bootstyle="secondary").pack()
            return
        tree = ttk.Treeview(parent_frame, columns=('ID','Дата','Предмет','Репетитор','Статус'), show='headings', height=15)
        for col in tree['columns']:
            tree.heading(col, text=col)
            tree.column(col, width=100)
        tree.pack(fill='both', expand=True)
        for l in lessons:
            tree.insert('', 'end', values=(l['lesson_id'], l['date_time'], l['subject_name'], l['tutor_name'], l['status']))

        def open_review():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Ошибка", "Выберите занятие")
                return
            item = tree.item(sel[0])
            lesson_id = item['values'][0]
            status = item['values'][4]
            if status != 'completed':
                messagebox.showerror("Ошибка", "Только завершённые занятия можно оценивать")
                return
            win = tb.Toplevel(self.root)
            win.title("Отзыв о репетиторе")
            win.geometry("450x400")
            tb.Label(win, text="Оценка качества (1–5):").pack(pady=10)
            score_spin = tb.Spinbox(win, from_=1, to=5, width=5)
            score_spin.pack()
            tb.Label(win, text="Текст отзыва:").pack(pady=10)
            text_widget = tk.Text(win, height=8, width=50)
            text_widget.pack()
            def save():
                try:
                    score = int(score_spin.get())
                    if score < 1 or score > 5: raise ValueError
                except:
                    messagebox.showerror("Ошибка", "Оценка от 1 до 5")
                    return
                txt = text_widget.get("1.0", tk.END).strip()
                if Database.add_review(lesson_id, score, txt):
                    messagebox.showinfo("Успех", "Спасибо за отзыв!")
                    win.destroy()
                else:
                    messagebox.showerror("Ошибка", "Не удалось сохранить")
            tb.Button(win, text="Сохранить", command=save, bootstyle="success").pack(pady=20)
        tb.Button(parent_frame, text="⭐ Оставить отзыв о репетиторе", command=open_review, bootstyle="primary").pack(pady=10)

    def student_progress(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="📈 Мой прогресс", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        assessments = Database.get_progress(self.current_user['user_id'])
        if not assessments:
            tb.Label(parent_frame, text="Пока нет оценок", bootstyle="secondary").pack()
            return
        tree = ttk.Treeview(parent_frame, columns=('Дата', 'Предмет', 'Оценка'), show='headings', height=15)
        for col in tree['columns']:
            tree.heading(col, text=col)
            tree.column(col, width=150)
        tree.pack(fill='both', expand=True)
        for a in assessments:
            tree.insert('', 'end', values=(a['assessment_date'], a['subject_name'], a['knowledge_score']))

    # ------------------- РОДИТЕЛЬ -------------------
    def parent_search(self, parent_frame):
        self.student_search(parent_frame)

    def parent_lessons(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="👨‍👩‍👧 Занятия детей", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        lessons = Database.get_lessons(self.current_user['user_id'], 'parent')
        if not lessons:
            tb.Label(parent_frame, text="Нет занятий", bootstyle="secondary").pack()
            return
        tree = ttk.Treeview(parent_frame, columns=('Дата', 'Предмет', 'Репетитор', 'Ученик', 'Статус'), show='headings', height=15)
        for col in tree['columns']:
            tree.heading(col, text=col)
            tree.column(col, width=120)
        tree.pack(fill='both', expand=True)
        for l in lessons:
            tree.insert('', 'end', values=(l['date_time'], l['subject_name'], l['tutor_name'], l['student_name'], l['status']))

    def parent_progress(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="📊 Прогресс детей", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        children = Database.get_children(self.current_user['user_id'])
        if not children:
            tb.Label(parent_frame, text="У вас нет привязанных учеников. Добавьте ученика при регистрации или через координатора.", bootstyle="warning").pack()
            return
        tb.Label(parent_frame, text="Выберите ученика:").pack(anchor='w', pady=(10,0))
        child_var = tk.StringVar()
        child_dict = {c['full_name']: c['user_id'] for c in children}
        child_combo = ttk.Combobox(parent_frame, textvariable=child_var, values=list(child_dict.keys()), state='readonly', width=40)
        child_combo.pack(anchor='w', pady=5)
        progress_frame = tb.Frame(parent_frame)
        progress_frame.pack(fill='both', expand=True, pady=10)
        def show_progress(*args):
            for w in progress_frame.winfo_children():
                w.destroy()
            child_name = child_var.get()
            if not child_name:
                return
            child_id = child_dict[child_name]
            assessments = Database.get_progress(child_id)
            if not assessments:
                tb.Label(progress_frame, text="У этого ученика пока нет оценок", bootstyle="secondary").pack()
                return
            tree = ttk.Treeview(progress_frame, columns=('Дата', 'Предмет', 'Оценка'), show='headings', height=15)
            for col in tree['columns']:
                tree.heading(col, text=col)
                tree.column(col, width=150)
            tree.pack(fill='both', expand=True)
            for a in assessments:
                tree.insert('', 'end', values=(a['assessment_date'], a['subject_name'], a['knowledge_score']))
        child_combo.bind('<<ComboboxSelected>>', show_progress)
        if children:
            child_combo.current(0)
            show_progress()

    # ------------------- РЕПЕТИТОР -------------------
    def tutor_lessons(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="📚 Ваши занятия", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        lessons = Database.get_lessons(self.current_user['user_id'], 'tutor')
        if not lessons:
            tb.Label(parent_frame, text="Нет занятий", bootstyle="secondary").pack()
            return
        tree = ttk.Treeview(parent_frame, columns=('ID','Дата','Предмет','Ученик','Статус'), show='headings', height=15)
        for col in tree['columns']:
            tree.heading(col, text=col)
            tree.column(col, width=100)
        tree.pack(fill='both', expand=True)
        for l in lessons:
            tree.insert('', 'end', values=(l['lesson_id'], l['date_time'], l['subject_name'], l['student_name'], l['status']))

        def complete():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Ошибка", "Выберите занятие")
                return
            item = tree.item(sel[0])
            lesson_id = item['values'][0]
            status = item['values'][4]
            if status == 'completed':
                messagebox.showinfo("Инфо", "Занятие уже завершено")
                return
            if messagebox.askyesno("Подтверждение", "Отметить занятие как пройденное?"):
                Database.update_lesson_status(lesson_id, 'completed')
                messagebox.showinfo("Успех", "Зантие отмечено как завершённое")
                self.tutor_lessons(parent_frame)
        tb.Button(parent_frame, text="✅ Отметить как пройденное", command=complete, bootstyle="success").pack(pady=10)

    def tutor_assess(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="⭐ Оценить ученика", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        lessons = Database.get_lessons(self.current_user['user_id'], 'tutor')
        completed = [l for l in lessons if l['status'] == 'completed']
        if not completed:
            tb.Label(parent_frame, text="Нет завершённых занятий").pack()
            return
        tb.Label(parent_frame, text="Выберите занятие:").pack(anchor='w')
        lesson_var = tk.StringVar()
        lesson_dict = {f"{l['date_time']} - {l['student_name']} ({l['subject_name']})": l['lesson_id'] for l in completed}
        combo = ttk.Combobox(parent_frame, textvariable=lesson_var, values=list(lesson_dict.keys()), state='readonly', width=60)
        combo.pack(pady=5)
        tb.Label(parent_frame, text="Оценка знаний (1-5):").pack(anchor='w')
        score_spin = tb.Spinbox(parent_frame, from_=1, to=5, width=5)
        score_spin.pack(anchor='w', pady=5)
        tb.Label(parent_frame, text="Комментарий:").pack(anchor='w')
        comment_text = tk.Text(parent_frame, height=5, width=60)
        comment_text.pack(pady=5)
        def save_assess():
            if not lesson_var.get():
                messagebox.showerror("Ошибка", "Выберите занятие")
                return
            try:
                score = int(score_spin.get())
            except:
                messagebox.showerror("Ошибка", "Введите число от 1 до 5")
                return
            lesson_id = lesson_dict[lesson_var.get()]
            comment = comment_text.get("1.0", tk.END).strip()
            Database.add_assessment(lesson_id, score, comment)
            messagebox.showinfo("Успех", "Оценка сохранена")
            self.tutor_assess(parent_frame)
        tb.Button(parent_frame, text="Сохранить", command=save_assess, bootstyle="success").pack(pady=10)

    # ------------------- КООРДИНАТОР -------------------
    def coord_users(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="👥 Управление пользователями", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        users = Database.get_all_users()
        tree = ttk.Treeview(parent_frame, columns=('ID','ФИО','Email','Роль','Статус'), show='headings', height=20)
        for col in tree['columns']:
            tree.heading(col, text=col)
            tree.column(col, width=120)
        tree.pack(fill='both', expand=True)
        for u in users:
            tree.insert('', 'end', values=(u['user_id'], u['full_name'], u['email'], u['role'], u['verification_status']))

        button_frame = tb.Frame(parent_frame)
        button_frame.pack(pady=10)

        def edit_user():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Ошибка", "Выберите пользователя")
                return
            item = tree.item(sel[0])
            user_id = item['values'][0]
            self.edit_user_window(user_id, parent_frame)

        def delete_user():
            sel = tree.selection()
            if not sel:
                messagebox.showerror("Ошибка", "Выберите пользователя")
                return
            item = tree.item(sel[0])
            user_id = item['values'][0]
            user_name = item['values'][1]
            if user_id == self.current_user['user_id']:
                messagebox.showerror("Ошибка", "Нельзя удалить самого себя")
                return
            if messagebox.askyesno("Подтверждение", f"Удалить пользователя '{user_name}'?\nВсе его данные (занятия, оценки) будут удалены безвозвратно."):
                if Database.delete_user(user_id):
                    messagebox.showinfo("Успех", "Пользователь удалён")
                    self.coord_users(parent_frame)
                else:
                    messagebox.showerror("Ошибка", "Не удалось удалить пользователя")

        tb.Button(button_frame, text="Редактировать", command=edit_user, bootstyle="primary").pack(side='left', padx=5)
        tb.Button(button_frame, text="Удалить", command=delete_user, bootstyle="danger").pack(side='left', padx=5)

    def edit_user_window(self, user_id, parent_frame):
        user = Database.get_user_by_id(user_id)
        win = tb.Toplevel(self.root)
        win.title("Редактирование пользователя")
        win.geometry("550x600")
        win.resizable(False, False)
        fields = {}
        row = 0
        for label, key in [("ФИО", "full_name"), ("Email", "email"), ("Телефон", "phone")]:
            tb.Label(win, text=label).grid(row=row, column=0, padx=10, pady=5, sticky='w')
            e = tb.Entry(win, width=40)
            e.insert(0, user.get(key, ''))
            e.grid(row=row, column=1, padx=10, pady=5)
            fields[key] = e
            row += 1
        status_var = tk.StringVar(value=user['verification_status'])
        tb.Label(win, text="Статус верификации").grid(row=row, column=0, padx=10, pady=5, sticky='w')
        ttk.Combobox(win, textvariable=status_var, values=['pending','verified','not_verified'], width=37).grid(row=row, column=1, padx=10, pady=5)
        row += 1
        if user['role'] == 'tutor':
            for label, key in [("ВУЗ", "university"), ("Специальность", "specialty"), ("Курс", "course"),
                               ("Цена/час", "cost_per_hour"), ("Город", "city"), ("Формат", "tutor_format")]:
                tb.Label(win, text=label).grid(row=row, column=0, padx=10, pady=5, sticky='w')
                e = tb.Entry(win, width=40)
                e.insert(0, user.get(key, ''))
                e.grid(row=row, column=1, padx=10, pady=5)
                fields[key] = e
                row += 1
        elif user['role'] == 'student':
            for label, key in [("Класс", "class"), ("Возраст", "age"), ("Школа", "school")]:
                tb.Label(win, text=label).grid(row=row, column=0, padx=10, pady=5, sticky='w')
                e = tb.Entry(win, width=40)
                e.insert(0, user.get(key, ''))
                e.grid(row=row, column=1, padx=10, pady=5)
                fields[key] = e
                row += 1
        def save():
            data = {
                'full_name': fields['full_name'].get(),
                'email': fields['email'].get(),
                'phone': fields['phone'].get(),
                'verification_status': status_var.get(),
                'role': user['role']
            }
            if user['role'] == 'tutor':
                data.update({
                    'university': fields['university'].get(),
                    'specialty': fields['specialty'].get(),
                    'course': fields['course'].get(),
                    'cost_per_hour': fields['cost_per_hour'].get(),
                    'city': fields['city'].get(),
                    'format': fields['tutor_format'].get()   # ключ 'format', а не 'tutor_format'
                })
            elif user['role'] == 'student':
                data.update({
                    'class': fields['class'].get(),
                    'age': fields['age'].get(),
                    'school': fields['school'].get()
                })
            if Database.update_user_by_coordinator(user_id, data):
                messagebox.showinfo("Успех", "Пользователь обновлён")
                win.destroy()
                self.coord_users(parent_frame)
            else:
                messagebox.showerror("Ошибка", "Не удалось обновить пользователя")
        tb.Button(win, text="Сохранить", command=save, bootstyle="success").grid(row=row, columnspan=2, pady=20)

    def coord_report(self, parent_frame):
        for w in parent_frame.winfo_children():
            w.destroy()
        tb.Label(parent_frame, text="💰 Финансовый отчёт", font=('Segoe UI', 16, 'bold')).pack(anchor='w', pady=(0,15))
        tb.Label(parent_frame, text="Период (ГГГГ-ММ-ДД):").pack(anchor='w')
        frame_period = tb.Frame(parent_frame)
        frame_period.pack(anchor='w', pady=5)
        start_entry = tb.Entry(frame_period, width=15)
        start_entry.pack(side='left', padx=5)
        tb.Label(frame_period, text="—").pack(side='left')
        end_entry = tb.Entry(frame_period, width=15)
        end_entry.pack(side='left', padx=5)
        def show():
            start = start_entry.get()
            end = end_entry.get()
            if not start or not end:
                messagebox.showerror("Ошибка", "Введите даты")
                return
            data = Database.get_financial_report(start, end)
            if data['total']:
                messagebox.showinfo("Отчёт", f"С {start} по {end}\nВсего платежей: {data['count']}\nСумма: {data['total']:.2f} руб.")
            else:
                messagebox.showinfo("Отчёт", "Нет данных за указанный период")
        tb.Button(parent_frame, text="Показать", command=show, bootstyle="primary").pack(pady=10)

    def logout(self):
        self.current_user = None
        self.show_login()

# ------------------- ЗАПУСК -------------------
if __name__ == "__main__":
    root = tb.Window(themename="flatly")
    app = TutorApp(root)
    root.mainloop()