import os
from datetime import date, datetime, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, flash
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-in-production")


def connect_db():
    return mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "FITTAU_PartB"),
    )


def get_member_status(cur, user_id):
    today = date.today()
    cur.execute("SELECT IsApproved, HealthDeclaration FROM `Member` WHERE UserID = %s", (user_id,))
    member = cur.fetchone()
    is_approved = bool(member and member["IsApproved"] == 1)
    health_signed = bool(member and member["HealthDeclaration"] == 1)

    cur.execute(
        """
        SELECT p.PurchaseID, p.PlanName, p.StartDate, p.AmountPaid, p.PurchaseDateTime,
               DATE_SUB(DATE_ADD(p.StartDate, INTERVAL m.DurationMonths MONTH), INTERVAL 1 DAY) AS EndDate
        FROM MembershipPurchase p
        JOIN MembershipPlan m ON m.PlanName = p.PlanName
        WHERE p.MemberID = %s
        ORDER BY p.StartDate DESC, p.PurchaseID DESC
        """,
        (user_id,),
    )
    purchases = cur.fetchall()

    latest_end_date = max((p["EndDate"] for p in purchases), default=None)
    has_paid_today = any(p["StartDate"] <= today <= p["EndDate"] for p in purchases)
    is_active_member = is_approved and health_signed and has_paid_today

    return {
        "is_approved": is_approved,
        "health_signed": health_signed,
        "purchases": purchases,
        "latest_end_date": latest_end_date,
        "has_paid_today": has_paid_today,
        "is_active_member": is_active_member,
    }


def get_week_bounds(target_date):
    days_since_sunday = (target_date.weekday() + 1) % 7
    week_start = target_date - timedelta(days=days_since_sunday)
    week_end = week_start + timedelta(days=6)
    return week_start, week_end


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        user_id = request.form["user_id"].strip()
        first_name = request.form["first_name"].strip()
        last_name = request.form["last_name"].strip()
        phone = request.form["phone"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        birth_date = request.form["birth_date"]
        city = request.form["city"].strip()
        street = request.form["street"].strip()
        house_number = request.form["house_number"].strip()
        health_declaration = 1 if request.form.get("health_declaration") else 0

        password_hash = generate_password_hash(password)

        db = connect_db()
        cur = db.cursor()
        try:
            cur.execute(
                """
                INSERT INTO `User` (UserID, FirstName, LastName, PhoneNumber, Password, Email, BirthDate)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, first_name, last_name, phone, password_hash, email, birth_date),
            )
            cur.execute(
                """
                INSERT INTO `Member` (UserID, HealthDeclaration, IsApproved, RegistrationDate, City, Street, HouseNumber)
                VALUES (%s, %s, 0, %s, %s, %s, %s)
                """,
                (user_id, health_declaration, date.today(), city, street, house_number),
            )
            db.commit()
            flash("נרשמת בהצלחה! החשבון שלך ממתין כעת לאישור מנהל.", "success")
            return redirect(url_for("login"))
        except mysql.connector.Error as err:
            db.rollback()
            flash(f"שגיאה בהרשמה (ייתכן שתעודת הזהות או האימייל כבר קיימים): {err.msg}", "error")
        finally:
            cur.close()
            db.close()

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        db = connect_db()
        cur = db.cursor(dictionary=True)
        try:
            cur.execute("SELECT * FROM `User` WHERE Email = %s", (email,))
            user = cur.fetchone()

            if not user or not check_password_hash(user["Password"], password):
                flash("אימייל או סיסמה שגויים.", "error")
                return render_template("login.html")

            cur.execute("SELECT UserID FROM `Manager` WHERE UserID = %s", (user["UserID"],))
            is_manager = cur.fetchone() is not None

            session.clear()
            session["user_id"] = user["UserID"]
            session["first_name"] = user["FirstName"]

            if is_manager:
                session["role"] = "manager"
                return redirect(url_for("manager_dashboard"))

            cur.execute("SELECT IsApproved FROM `Member` WHERE UserID = %s", (user["UserID"],))
            member = cur.fetchone()
            session["role"] = "member"
            session["is_approved"] = bool(member and member["IsApproved"] == 1)

            return redirect(url_for("member_dashboard"))
        finally:
            cur.close()
            db.close()

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("התנתקת בהצלחה.", "success")
    return redirect(url_for("index"))


@app.route("/member")
def member_dashboard():
    if session.get("role") != "member":
        return redirect(url_for("login"))

    user_id = session["user_id"]
    now = datetime.now()
    window_end = now + timedelta(days=14)

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        status = get_member_status(cur, user_id)
        session["is_approved"] = status["is_approved"]

        cur.execute("SELECT PlanName, DurationMonths, Price FROM MembershipPlan ORDER BY DurationMonths")
        plans = cur.fetchall()

        upcoming_sessions = []
        my_registrations = []

        if status["is_active_member"]:
            cur.execute(
                """
                SELECT s.SlotID, s.SessionDate,
                       fs.StartTime, fs.SessionCategory AS SessionType,
                       COALESCE(st.MaxParticipants, 20) AS MaxParticipants,
                       st.TypeName AS SpecialTypeName,
                       st.DifficultyLevel,
                       st.Price AS ExtraPrice,
                       CONCAT(t.FirstName, ' ', t.LastName) AS TrainerName,
                       (
                           SELECT COUNT(*)
                           FROM Registers r2
                           WHERE r2.SlotID = s.SlotID
                             AND r2.SessionDate = s.SessionDate
                             AND r2.CancellationDateTime IS NULL
                       ) AS ActiveCount,
                       (
                           SELECT r3.CancellationDateTime
                           FROM Registers r3
                           WHERE r3.SlotID = s.SlotID
                             AND r3.SessionDate = s.SessionDate
                             AND r3.MemberID = %s
                           LIMIT 1
                       ) AS MyCancelTime,
                       (
                           SELECT r4.MemberID
                           FROM Registers r4
                           WHERE r4.SlotID = s.SlotID
                             AND r4.SessionDate = s.SessionDate
                             AND r4.MemberID = %s
                           LIMIT 1
                       ) AS MyRegMember
                FROM TrainingSession s
                JOIN FixedSlot fs ON fs.SlotID = s.SlotID
                JOIN Trainer t ON t.TrainerID = s.TrainerID
                LEFT JOIN SpecialSession ss ON ss.SlotID = s.SlotID AND ss.SessionDate = s.SessionDate
                LEFT JOIN SpecialType st ON st.TypeName = ss.TypeName
                WHERE TIMESTAMP(s.SessionDate, fs.StartTime) >= %s
                  AND TIMESTAMP(s.SessionDate, fs.StartTime) <= %s
                ORDER BY s.SessionDate, fs.StartTime
                """,
                (user_id, user_id, now, window_end),
            )
            upcoming_sessions = cur.fetchall()
            for s in upcoming_sessions:
                s["AvailableSpots"] = s["MaxParticipants"] - s["ActiveCount"]
                if s["MyRegMember"] is None:
                    s["MemberState"] = "available"
                elif s["MyCancelTime"] is None:
                    s["MemberState"] = "registered"
                else:
                    s["MemberState"] = "cancelled"

            cur.execute(
                """
                SELECT r.SlotID, r.SessionDate, r.AmountPaid, r.RegistrationDateTime, r.CancellationDateTime,
                       fs.StartTime, fs.SessionCategory AS SessionType,
                       st.TypeName AS SpecialTypeName,
                       CONCAT(t.FirstName, ' ', t.LastName) AS TrainerName,
                       (TIMESTAMP(r.SessionDate, fs.StartTime) > %s) AS CanCancel
                FROM Registers r
                JOIN TrainingSession s ON s.SlotID = r.SlotID AND s.SessionDate = r.SessionDate
                JOIN FixedSlot fs ON fs.SlotID = r.SlotID
                JOIN Trainer t ON t.TrainerID = s.TrainerID
                LEFT JOIN SpecialSession ss ON ss.SlotID = r.SlotID AND ss.SessionDate = r.SessionDate
                LEFT JOIN SpecialType st ON st.TypeName = ss.TypeName
                WHERE r.MemberID = %s
                ORDER BY r.SessionDate DESC, fs.StartTime DESC
                """,
                (now, user_id),
            )
            my_registrations = cur.fetchall()

        return render_template(
            "member_dashboard.html",
            is_approved=status["is_approved"],
            health_signed=status["health_signed"],
            plans=plans,
            purchases=status["purchases"],
            latest_end_date=status["latest_end_date"],
            has_paid_today=status["has_paid_today"],
            is_active_member=status["is_active_member"],
            upcoming_sessions=upcoming_sessions,
            my_registrations=my_registrations,
        )
    finally:
        cur.close()
        db.close()


@app.route("/member/sign-health", methods=["POST"])
def sign_health():
    if session.get("role") != "member":
        return redirect(url_for("login"))

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute("UPDATE `Member` SET HealthDeclaration = 1 WHERE UserID = %s", (session["user_id"],))
        db.commit()
        flash("הצהרת הבריאות נחתמה בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בעדכון הצהרת הבריאות.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("member_dashboard"))


@app.route("/member/purchase", methods=["POST"])
def purchase_membership():
    if session.get("role") != "member":
        return redirect(url_for("login"))

    plan_name = request.form.get("plan_name")
    today = date.today()
    now = datetime.now()
    user_id = session["user_id"]

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT IsApproved FROM `Member` WHERE UserID = %s", (user_id,))
        member = cur.fetchone()
        if not member or member["IsApproved"] != 1:
            flash("לא ניתן לרכוש מנוי לפני אישור מנהל.")
            return redirect(url_for("member_dashboard"))

        cur.execute("SELECT PlanName, DurationMonths, Price FROM MembershipPlan WHERE PlanName = %s", (plan_name,))
        plan = cur.fetchone()
        if not plan:
            flash("מסלול המנוי לא נמצא.")
            return redirect(url_for("member_dashboard"))

        cur.execute(
            """
            SELECT MAX(DATE_SUB(DATE_ADD(p.StartDate, INTERVAL m.DurationMonths MONTH), INTERVAL 1 DAY)) AS LastEndDate
            FROM MembershipPurchase p
            JOIN MembershipPlan m ON m.PlanName = p.PlanName
            WHERE p.MemberID = %s
            """,
            (user_id,),
        )
        row = cur.fetchone()
        last_end = row["LastEndDate"] if row else None

        if last_end and last_end >= today:
            start_date = last_end + timedelta(days=1)
        else:
            start_date = today

        cur.execute(
            """
            INSERT INTO MembershipPurchase (PurchaseDateTime, AmountPaid, StartDate, MemberID, PlanName)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (now, plan["Price"], start_date, user_id, plan["PlanName"]),
        )
        db.commit()
        flash(f"המנוי ({plan['PlanName']}) נרכש בהצלחה ותחילתו בתאריך {start_date}.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בביצוע הרכישה.")
    finally:
        cur.close()
        db.close()

    return redirect(url_for("member_dashboard"))


@app.route("/member/register/<int:slot_id>/<session_date>", methods=["POST"])
def register_session(slot_id, session_date):
    if session.get("role") != "member":
        return redirect(url_for("login"))

    user_id = session["user_id"]
    confirm_payment = request.form.get("confirm_payment") == "1"
    now = datetime.now()
    window_end = now + timedelta(days=14)

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        status = get_member_status(cur, user_id)
        if not status["is_active_member"]:
            flash("רק מתאמן בעל מנוי בתוקף יכול להירשם לאימונים.")
            return redirect(url_for("member_dashboard"))

        cur.execute(
            """
            SELECT s.SlotID, s.SessionDate, fs.StartTime, fs.SessionCategory AS SessionType,
                   COALESCE(st.MaxParticipants, 20) AS MaxParticipants,
                   st.TypeName AS SpecialTypeName,
                   st.Price AS ExtraPrice,
                   TIMESTAMP(s.SessionDate, fs.StartTime) AS SessionStart
            FROM TrainingSession s
            JOIN FixedSlot fs ON fs.SlotID = s.SlotID
            LEFT JOIN SpecialSession ss ON ss.SlotID = s.SlotID AND ss.SessionDate = s.SessionDate
            LEFT JOIN SpecialType st ON st.TypeName = ss.TypeName
            WHERE s.SlotID = %s AND s.SessionDate = %s
            """,
            (slot_id, session_date),
        )
        sess = cur.fetchone()
        if not sess:
            flash("האימון לא נמצא.")
            return redirect(url_for("member_dashboard"))

        if sess["SessionStart"] < now or sess["SessionStart"] > window_end:
            flash("לא ניתן להירשם לאימון מחוץ לחלון ההרשמה (14 ימים).")
            return redirect(url_for("member_dashboard"))

        cur.execute(
            "SELECT CancellationDateTime FROM Registers WHERE MemberID = %s AND SlotID = %s AND SessionDate = %s",
            (user_id, slot_id, session_date),
        )
        existing = cur.fetchone()
        if existing:
            if existing["CancellationDateTime"] is None:
                flash("את/ה כבר רשום/ה לאימון זה.")
            else:
                flash("לא ניתן להירשם מחדש לאימון שביטלת בעבר.")
            return redirect(url_for("member_dashboard"))

        cur.execute(
            "SELECT COUNT(*) AS ActiveCount FROM Registers WHERE SlotID = %s AND SessionDate = %s AND CancellationDateTime IS NULL",
            (slot_id, session_date),
        )
        row = cur.fetchone()
        active_count = row["ActiveCount"] if row else 0
        if active_count >= sess["MaxParticipants"]:
            flash(f"האימון מלא ואין מקומות פנויים ({active_count}/{sess['MaxParticipants']}).")
            return redirect(url_for("member_dashboard"))

        amount_to_pay = 0

        if sess["SessionType"] == "Regular":
            week_start, week_end = get_week_bounds(sess["SessionDate"])
            cur.execute(
                """
                SELECT COUNT(*) AS WeeklyCount
                FROM Registers r
                JOIN FixedSlot fs ON fs.SlotID = r.SlotID
                WHERE r.MemberID = %s
                  AND r.CancellationDateTime IS NULL
                  AND fs.SessionCategory = 'Regular'
                  AND r.SessionDate BETWEEN %s AND %s
                """,
                (user_id, week_start, week_end),
            )
            if cur.fetchone()["WeeklyCount"] >= 3:
                flash("הגעת למכסה השבועית של 3 אימונים רגילים בשבוע זה.")
                return redirect(url_for("member_dashboard"))
        else:
            cur.execute(
                """
                SELECT COUNT(*) AS FreeSpecialCount
                FROM Registers r
                JOIN FixedSlot fs ON fs.SlotID = r.SlotID
                WHERE r.MemberID = %s
                  AND r.CancellationDateTime IS NULL
                  AND fs.SessionCategory = 'Special'
                  AND r.AmountPaid = 0
                  AND YEAR(r.SessionDate) = %s
                  AND MONTH(r.SessionDate) = %s
                """,
                (user_id, sess["SessionDate"].year, sess["SessionDate"].month),
            )
            if cur.fetchone()["FreeSpecialCount"] >= 2:
                amount_to_pay = sess["ExtraPrice"]
                if not confirm_payment:
                    return render_template(
                        "confirm_special_payment.html",
                        sess=sess,
                        amount_to_pay=amount_to_pay,
                    )

        is_free_special = 1 if (sess["SessionType"] == "Special" and amount_to_pay == 0) else 0

        cur.execute(
            """
            INSERT INTO Registers (MemberID, SlotID, SessionDate, RegistrationDateTime, CancellationDateTime, AmountPaid, IsFreeSpecial)
            VALUES (%s, %s, %s, %s, NULL, %s, %s)
            """,
            (user_id, slot_id, session_date, now, amount_to_pay, is_free_special),
        )
        db.commit()
        if amount_to_pay > 0:
            flash(
                f"נרשמת לאימון המיוחד בהצלחה! חויבת בסך {amount_to_pay} ש\"ח. (רשומים: {active_count + 1}/{sess['MaxParticipants']})")
        else:
            flash(f"נרשמת לאימון בהצלחה ללא תשלום נוסף! (רשומים: {active_count + 1}/{sess['MaxParticipants']})")
    except mysql.connector.Error as err:
        db.rollback()
        flash(f"אירעה שגיאה בביצוע ההרשמה: {err.msg}")
    finally:
        cur.close()
        db.close()

    return redirect(url_for("member_dashboard"))


@app.route("/member/cancel/<int:slot_id>/<session_date>", methods=["POST"])
def cancel_registration(slot_id, session_date):
    if session.get("role") != "member":
        return redirect(url_for("login"))

    user_id = session["user_id"]
    now = datetime.now()

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT r.CancellationDateTime, r.AmountPaid,
                   TIMESTAMP(r.SessionDate, fs.StartTime) AS SessionStart
            FROM Registers r
            JOIN FixedSlot fs ON fs.SlotID = r.SlotID
            WHERE r.MemberID = %s AND r.SlotID = %s AND r.SessionDate = %s
            """,
            (user_id, slot_id, session_date),
        )
        reg = cur.fetchone()
        if not reg:
            flash("ההרשמה לא נמצאה.")
            return redirect(url_for("member_dashboard"))

        if reg["CancellationDateTime"] is not None:
            flash("הרשמה זו כבר בוטלה.")
            return redirect(url_for("member_dashboard"))

        if reg["SessionStart"] <= now:
            flash("לא ניתן לבטל הרשמה לאימון שכבר התחיל.")
            return redirect(url_for("member_dashboard"))

        cur.execute(
            """
            UPDATE Registers
            SET CancellationDateTime = %s
            WHERE MemberID = %s AND SlotID = %s AND SessionDate = %s
            """,
            (now, user_id, slot_id, session_date),
        )
        db.commit()
        if reg["AmountPaid"] > 0:
            flash("ההרשמה בוטלה. שים לב שתשלום על אימון מיוחד נוסף אינו מוחזר.")
        else:
            flash("ההרשמה בוטלה בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בביטול ההרשמה.")
    finally:
        cur.close()
        db.close()

    return redirect(url_for("member_dashboard"))


@app.route("/manager")
def manager_dashboard():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT u.UserID, u.FirstName, u.LastName, u.Email, u.PhoneNumber,
                   m.RegistrationDate, m.HealthDeclaration, m.IsApproved
            FROM `Member` m
            JOIN `User` u ON u.UserID = m.UserID
            WHERE m.IsApproved = 0
            ORDER BY m.RegistrationDate ASC
            """
        )
        pending_members = cur.fetchall()

        cur.execute(
            """
            SELECT TrainerID, FirstName, LastName, PhoneNumber, BirthDate, RemovalDate
            FROM Trainer
            ORDER BY RemovalDate IS NOT NULL, LastName, FirstName
            """
        )
        trainers = cur.fetchall()

        cur.execute("SELECT TypeName, DifficultyLevel, MaxParticipants, Price FROM SpecialType ORDER BY TypeName")
        special_types = cur.fetchall()

        cur.execute(
            """
            SELECT c.TrainerID, CONCAT(t.FirstName, ' ', t.LastName) AS TrainerName, c.TypeName
            FROM CertifiedFor c
            JOIN Trainer t ON t.TrainerID = c.TrainerID
            ORDER BY t.LastName, t.FirstName, c.TypeName
            """
        )
        certifications = cur.fetchall()

        cur.execute("SELECT PlanName, DurationMonths, Price FROM MembershipPlan ORDER BY DurationMonths")
        plans = cur.fetchall()

        cur.execute("SELECT SlotID, SessionCategory, DayOfWeek, StartTime FROM FixedSlot ORDER BY SlotID")
        slots = cur.fetchall()

        cur.execute(
            """
            SELECT s.SlotID, s.SessionDate, s.TrainerID,
                   fs.SessionCategory, fs.DayOfWeek, fs.StartTime,
                   ss.TypeName AS SpecialTypeName,
                   CONCAT(t.FirstName, ' ', t.LastName) AS TrainerName,
                   (
                       SELECT COUNT(*)
                       FROM Registers r
                       WHERE r.SlotID = s.SlotID
                         AND r.SessionDate = s.SessionDate
                         AND r.CancellationDateTime IS NULL
                   ) AS ActiveRegs
            FROM TrainingSession s
            JOIN FixedSlot fs ON fs.SlotID = s.SlotID
            JOIN Trainer t ON t.TrainerID = s.TrainerID
            LEFT JOIN SpecialSession ss ON ss.SlotID = s.SlotID AND ss.SessionDate = s.SessionDate
            WHERE s.SessionDate >= CURDATE()
            ORDER BY s.SessionDate, fs.StartTime
            """
        )
        upcoming_sessions = cur.fetchall()

        # --- דוחות ניהוליים ---
        # דוח 1: סטטוס מתאמנים (מאושרים לעומת ממתינים לאישור)
        cur.execute(
            """
            SELECT
                SUM(CASE WHEN IsApproved = 1 THEN 1 ELSE 0 END) AS ApprovedMembers,
                SUM(CASE WHEN IsApproved = 0 THEN 1 ELSE 0 END) AS PendingMembers
            FROM `Member`
            """
        )
        report_members = cur.fetchone()

        # דוח 2: הרשמות פעילות לעומת ביטולים
        cur.execute(
            """
            SELECT
                COUNT(*) AS TotalRegistrations,
                SUM(CASE WHEN CancellationDateTime IS NULL THEN 1 ELSE 0 END) AS ActiveRegistrations,
                SUM(CASE WHEN CancellationDateTime IS NOT NULL THEN 1 ELSE 0 END) AS CancelledRegistrations
            FROM Registers
            """
        )
        report_registrations = cur.fetchone()

        # דוח 3: הכנסות נוספות מאימונים מיוחדים בתשלום
        cur.execute(
            """
            SELECT
                COUNT(*) AS PaidSpecialSessions,
                COALESCE(SUM(AmountPaid), 0) AS TotalSpecialRevenue
            FROM Registers
            WHERE IsFreeSpecial = 0 AND CancellationDateTime IS NULL
            """
        )
        report_revenue = cur.fetchone()

        # דוח 4: הכנסות ממנויים
        cur.execute(
            """
            SELECT
                COUNT(*) AS TotalPurchases,
                COALESCE(SUM(AmountPaid), 0) AS TotalPlanRevenue
            FROM MembershipPurchase
            """
        )
        report_plans = cur.fetchone()

        return render_template(
            "manager_dashboard.html",
            pending_members=pending_members,
            trainers=trainers,
            special_types=special_types,
            certifications=certifications,
            plans=plans,
            slots=slots,
            upcoming_sessions=upcoming_sessions,
            report_members=report_members,
            report_registrations=report_registrations,
            report_revenue=report_revenue,
            report_plans=report_plans,
        )
    finally:
        cur.close()
        db.close()


@app.route("/manager/approve-member/<user_id>", methods=["POST"])
def approve_member(user_id):
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute("UPDATE `Member` SET IsApproved = 1 WHERE UserID = %s", (user_id,))
        db.commit()
        flash(f"המתאמן ({user_id}) אושר בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה באישור המתאמן.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/add-trainer", methods=["POST"])
def add_trainer():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    trainer_id = request.form["trainer_id"].strip()
    first_name = request.form["first_name"].strip()
    last_name = request.form["last_name"].strip()
    phone = request.form["phone"].strip()
    birth_date = request.form["birth_date"]

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            INSERT INTO Trainer (TrainerID, FirstName, LastName, PhoneNumber, BirthDate, RemovalDate)
            VALUES (%s, %s, %s, %s, %s, NULL)
            """,
            (trainer_id, first_name, last_name, phone, birth_date),
        )
        db.commit()
        flash("המאמן נוסף בהצלחה.")
    except mysql.connector.Error as err:
        db.rollback()
        flash(f"שגיאה בהוספת מאמן: {err.msg}")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/remove-trainer/<trainer_id>", methods=["POST"])
def remove_trainer(trainer_id):
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT COUNT(*) AS FutureCount
            FROM TrainingSession
            WHERE TrainerID = %s AND SessionDate >= CURDATE()
            """,
            (trainer_id,),
        )
        if cur.fetchone()["FutureCount"] > 0:
            flash("לא ניתן להסיר מאמן שמשובץ לאימונים עתידיים. החלף/י קודם את המאמן באימונים אלו.")
            return redirect(url_for("manager_dashboard"))

        cur.execute("UPDATE Trainer SET RemovalDate = %s WHERE TrainerID = %s", (date.today(), trainer_id))
        db.commit()
        flash("המאמן הוסר (הסרה רכה) בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בהסרת המאמן.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/add-certification", methods=["POST"])
def add_certification():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    trainer_id = request.form["trainer_id"]
    type_name = request.form["type_name"]

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute(
            "INSERT INTO CertifiedFor (TrainerID, TypeName) VALUES (%s, %s)",
            (trainer_id, type_name),
        )
        db.commit()
        flash("ההסמכה נוספה בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("לא ניתן להוסיף הסמכה (ייתכן שהיא כבר קיימת).")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/remove-certification", methods=["POST"])
def remove_certification():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    trainer_id = request.form["trainer_id"]
    type_name = request.form["type_name"]

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute(
            """
            SELECT COUNT(*) AS FutureCount
            FROM TrainingSession s
            JOIN SpecialSession ss ON ss.SlotID = s.SlotID AND ss.SessionDate = s.SessionDate
            WHERE s.TrainerID = %s AND ss.TypeName = %s AND s.SessionDate >= CURDATE()
            """,
            (trainer_id, type_name),
        )
        if cur.fetchone()["FutureCount"] > 0:
            flash("לא ניתן להסיר הסמכה ממאמן שמשובץ לאימון מיוחד עתידי מסוג זה.")
            return redirect(url_for("manager_dashboard"))

        cur.execute(
            "DELETE FROM CertifiedFor WHERE TrainerID = %s AND TypeName = %s",
            (trainer_id, type_name),
        )
        db.commit()
        flash("ההסמכה הוסרה בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בהסרת ההסמכה.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/add-special-type", methods=["POST"])
def add_special_type():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    type_name = request.form["type_name"].strip()
    difficulty = int(request.form["difficulty_level"])
    max_participants = int(request.form["max_participants"])
    price = request.form["price"]

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute(
            """
            INSERT INTO SpecialType (TypeName, DifficultyLevel, MaxParticipants, Price)
            VALUES (%s, %s, %s, %s)
            """,
            (type_name, difficulty, max_participants, price),
        )
        db.commit()
        flash("סוג האימון המיוחד נוסף בהצלחה.")
    except mysql.connector.Error as err:
        db.rollback()
        flash(f"שגיאה בהוספת סוג אימון: {err.msg}")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/update-special-price", methods=["POST"])
def update_special_price():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    type_name = request.form["type_name"]
    new_price = request.form["price"]

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute("UPDATE SpecialType SET Price = %s WHERE TypeName = %s", (new_price, type_name))
        db.commit()
        flash(f"המחיר של {type_name} עודכן בהצלחה (תשלומים קודמים לא השתנו).")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בעדכון המחיר.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/update-plan-price", methods=["POST"])
def update_plan_price():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    plan_name = request.form["plan_name"]
    new_price = request.form["price"]

    db = connect_db()
    cur = db.cursor()
    try:
        cur.execute("UPDATE MembershipPlan SET Price = %s WHERE PlanName = %s", (new_price, plan_name))
        db.commit()
        flash(f"המחיר של מסלול {plan_name} עודכן בהצלחה (רכישות קודמות לא השתנו).")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בעדכון מחיר המסלול.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/schedule-session", methods=["POST"])
def schedule_session():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    slot_id = int(request.form["slot_id"])
    session_date = request.form["session_date"]
    trainer_id = request.form["trainer_id"]
    special_type = request.form.get("type_name") or None
    manager_id = session["user_id"]

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT SlotID, SessionCategory FROM FixedSlot WHERE SlotID = %s", (slot_id,))
        slot = cur.fetchone()
        if not slot:
            flash("המשבצת לא נמצאה.")
            return redirect(url_for("manager_dashboard"))

        cur.execute("SELECT RemovalDate FROM Trainer WHERE TrainerID = %s", (trainer_id,))
        trainer = cur.fetchone()
        if not trainer or trainer["RemovalDate"] is not None:
            flash("לא ניתן לשבץ מאמן שאינו פעיל.")
            return redirect(url_for("manager_dashboard"))

        if slot["SessionCategory"] == "Special":
            if not special_type:
                flash("עבור משבצת של אימון מיוחד חובה לבחור סוג אימון מיוחד.")
                return redirect(url_for("manager_dashboard"))
            cur.execute(
                "SELECT 1 FROM CertifiedFor WHERE TrainerID = %s AND TypeName = %s",
                (trainer_id, special_type),
            )
            if not cur.fetchone():
                flash("המאמן הנבחר אינו מוסמך לסוג האימון המיוחד שנבחר.")
                return redirect(url_for("manager_dashboard"))

        cur.execute(
            """
            INSERT INTO TrainingSession (SlotID, SessionDate, TrainerID, ManagerID)
            VALUES (%s, %s, %s, %s)
            """,
            (slot_id, session_date, trainer_id, manager_id),
        )
        if slot["SessionCategory"] == "Regular":
            cur.execute(
                "INSERT INTO RegularSession (SlotID, SessionDate) VALUES (%s, %s)",
                (slot_id, session_date),
            )
        else:
            cur.execute(
                "INSERT INTO SpecialSession (SlotID, SessionDate, TypeName) VALUES (%s, %s, %s)",
                (slot_id, session_date, special_type),
            )

        db.commit()
        flash("האימון שובץ בהצלחה!")
    except mysql.connector.Error as err:
        db.rollback()
        flash(f"שגיאה בשיבוץ אימון (ייתכן שכבר קיים אימון במשבצת ותאריך זה): {err.msg}")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


@app.route("/manager/change-session-trainer", methods=["POST"])
def change_session_trainer():
    if session.get("role") != "manager":
        return redirect(url_for("login"))

    slot_id = int(request.form["slot_id"])
    session_date = request.form["session_date"]
    new_trainer_id = request.form["trainer_id"]

    db = connect_db()
    cur = db.cursor(dictionary=True)
    try:
        cur.execute("SELECT RemovalDate FROM Trainer WHERE TrainerID = %s", (new_trainer_id,))
        trainer = cur.fetchone()
        if not trainer or trainer["RemovalDate"] is not None:
            flash("לא ניתן לשבץ מאמן שאינו פעיל.")
            return redirect(url_for("manager_dashboard"))

        cur.execute(
            "SELECT TypeName FROM SpecialSession WHERE SlotID = %s AND SessionDate = %s",
            (slot_id, session_date),
        )
        special = cur.fetchone()
        if special:
            cur.execute(
                "SELECT 1 FROM CertifiedFor WHERE TrainerID = %s AND TypeName = %s",
                (new_trainer_id, special["TypeName"]),
            )
            if not cur.fetchone():
                flash("המאמן החדש אינו מוסמך לסוג אימון מיוחד זה.")
                return redirect(url_for("manager_dashboard"))

        cur.execute(
            "UPDATE TrainingSession SET TrainerID = %s WHERE SlotID = %s AND SessionDate = %s",
            (new_trainer_id, slot_id, session_date),
        )
        db.commit()
        flash("המאמן הוחלף בהצלחה.")
    except mysql.connector.Error:
        db.rollback()
        flash("אירעה שגיאה בהחלפת המאמן.")
    finally:
        cur.close()
        db.close()
    return redirect(url_for("manager_dashboard"))


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1", port=5001)
