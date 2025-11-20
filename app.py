from flask import Flask, render_template, request, jsonify, redirect, url_for
import pymysql
from datetime import datetime
import re
import os

app = Flask(__name__)

# Database configuration
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': 'yourpassword',
    'database': 'hospital',
    'port': 3307,
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor
}

def get_db_connection():
    return pymysql.connect(**db_config)

# Admin token to protect dangerous endpoints; set as environment variable ADMIN_TOKEN
ADMIN_TOKEN = os.getenv('ADMIN_TOKEN')
# Control whether to run the installer automatically at startup (set to '1' or 'true' to enable)
RUN_INSTALLER = os.getenv('RUN_INSTALLER', '0').lower() in ('1', 'true', 'yes')


def install_triggers(sql_file='triggers dbml.sql'):
    """Parse a SQL file that may change DELIMITER and execute statements.
    For CREATE FUNCTION/PROCEDURE/TRIGGER statements, issue a DROP IF EXISTS
    before executing to make the installer idempotent.
    Returns a list of executed statement summaries and a list of errors.
    """
    summaries = []
    errors = []

    if not os.path.exists(sql_file):
        errors.append(f"SQL file not found: {sql_file}")
        return {'executed': summaries, 'errors': errors}

    with open(sql_file, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    delimiter = ';'
    buffer = ''

    def flush_statement(stmt):
        stmt = stmt.strip()
        if not stmt:
            return

        # Determine if this is a CREATE for which we should DROP first
        m = re.search(r"CREATE\s+(?:DEFINER=`?[^`]+`?@`?[^`]+`?\s+)?(FUNCTION|PROCEDURE|TRIGGER)\s+`?([\w_]+)`?",
                      stmt, re.IGNORECASE)
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            if m:
                kind = m.group(1).upper()
                name = m.group(2)
                if kind == 'TRIGGER':
                    drop = f"DROP TRIGGER IF EXISTS `{name}`"
                elif kind == 'FUNCTION':
                    drop = f"DROP FUNCTION IF EXISTS `{name}`"
                elif kind == 'PROCEDURE':
                    drop = f"DROP PROCEDURE IF EXISTS `{name}`"
                else:
                    drop = None

                if drop:
                    try:
                        cur.execute(drop)
                        summaries.append(f"Dropped existing {kind} {name}")
                    except Exception as e:
                        # not fatal, keep going
                        errors.append(f"Failed drop {kind} {name}: {e}")

            # Execute the statement
            cur.execute(stmt)
            conn.commit()
            summaries.append(f"Executed statement (truncated): {stmt[:120].replace('\n',' ')}")
        except Exception as e:
            errors.append(f"Error executing statement: {e} -- SQL: {stmt[:120].replace('\n',' ')}")
        finally:
            try:
                cur.close()
                conn.close()
            except Exception:
                pass

    # Process lines, respecting DELIMITER changes
    for raw in lines:
        line = raw.rstrip('\n')
        delim_match = re.match(r'^\s*DELIMITER\s+(\S+)', line, re.IGNORECASE)
        if delim_match:
            # flush any buffered statement using previous delimiter
            if buffer.strip():
                flush_statement(buffer)
                buffer = ''
            delimiter = delim_match.group(1)
            continue

        # If the line ends with the active delimiter, strip it and flush
        if delimiter != '' and line.endswith(delimiter):
            buffer += line[: -len(delimiter)] + '\n'
            flush_statement(buffer)
            buffer = ''
        else:
            buffer += line + '\n'

    # Flush any remaining buffer
    if buffer.strip():
        flush_statement(buffer)

    return {'executed': summaries, 'errors': errors}

# ==================== DASHBOARD WITH COUNTS ====================
@app.route('/')
def dashboard():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get counts for dashboard
        counts = {}
        tables = {
            'patient': 'patient',
            'doctor': 'doctor', 
            'bill': 'bill',
            'medicine': 'medicine',
            'prescription': 'prescription',
            'room': 'room'
        }
        
        for key, table in tables.items():
            cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
            counts[f'{key}_count'] = cursor.fetchone()['count']
        
        conn.close()
        return render_template('dashboard.html', **counts)
    except Exception as e:
        # If counting fails, still show dashboard without counts
        print(f"Dashboard count error: {e}")
        return render_template('dashboard.html')

# ==================== TRIGGERS SETUP ====================
@app.route('/setup_triggers')
def setup_triggers():
    """Execute all triggers, functions and procedures"""
    try:
        # Require admin token to run this potentially dangerous operation
        token = request.headers.get('X-Admin-Token') or request.args.get('admin_token')
        if not ADMIN_TOKEN:
            return "Admin token not configured on server. /setup_triggers is disabled.", 403
        if token != ADMIN_TOKEN:
            return "Forbidden: invalid admin token", 403

        result = install_triggers('triggers dbml.sql')
        out = "<h2>Trigger / Routine Installer</h2>"
        if result['executed']:
            out += "<h3>Executed:</h3><ul>"
            for s in result['executed']:
                out += f"<li>{s}</li>"
            out += "</ul>"
        if result['errors']:
            out += "<h3>Errors:</h3><ul style='color:darkred;'>"
            for e in result['errors']:
                out += f"<li>{e}</li>"
            out += "</ul>"
        out += "<br><a href='/'>Dashboard</a>"
        return out
    except Exception as e:
        return f"❌ Error: {str(e)}"

# ==================== PATIENT CRUD ====================
@app.route('/patients')
def patients():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patient")
        patients = cursor.fetchall()
        conn.close()
        return render_template('patients.html', patients=patients)
    except Exception as e:
        return f"Database error: {str(e)}"

@app.route('/patients/add', methods=['GET', 'POST'])
def add_patient():
    if request.method == 'POST':
        try:
            pid = request.form['pid']
            first_name = request.form['first_name']
            last_name = request.form['last_name']
            dob = request.form['dob']
            age = request.form['age']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO patient (PID, FirstName, LastName, DOB, Age) VALUES (%s, %s, %s, %s, %s)",
                (pid, first_name, last_name, dob, age)
            )
            conn.commit()
            conn.close()
            return redirect('/patients')
        except Exception as e:
            return f"Error adding patient: {str(e)}"
    
    return render_template('add_patient.html')

@app.route('/patients/edit/<int:pid>', methods=['GET', 'POST'])
def edit_patient(pid):
    if request.method == 'POST':
        try:
            first_name = request.form['first_name']
            last_name = request.form['last_name']
            dob = request.form['dob']
            age = request.form['age']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE patient SET FirstName=%s, LastName=%s, DOB=%s, Age=%s WHERE PID=%s",
                (first_name, last_name, dob, age, pid)
            )
            conn.commit()
            conn.close()
            return redirect('/patients')
        except Exception as e:
            return f"Error updating patient: {str(e)}"
    
    # GET request - show edit form
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM patient WHERE PID = %s", (pid,))
        patient = cursor.fetchone()
        conn.close()
        
        if patient:
            return render_template('edit_patient.html', patient=patient)
        else:
            return "Patient not found"
    except Exception as e:
        return f"Error: {str(e)}"

# ==================== PATIENT UPDATE ====================
@app.route('/patients/update/<int:pid>', methods=['POST'])
def update_patient(pid):
    """Update patient details and trigger audit_patient_update."""
    try:
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE Patient
            SET FirstName = %s, LastName = %s
            WHERE PID = %s
            """,
            (first_name, last_name, pid)
        )
        conn.commit()
        conn.close()
        return redirect(url_for('patients'))
    except Exception as e:
        return f"Error updating patient: {str(e)}"

@app.route('/patients/delete/<int:pid>', methods=['POST'])
def delete_patient(pid):
    """Delete a patient and trigger patient_delete_cascade."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM Patient WHERE PID = %s", (pid,))
        conn.commit()
        conn.close()
        return redirect(url_for('patients'))
    except Exception as e:
        return f"Error deleting patient: {str(e)}"

# ==================== DOCTOR CRUD ====================
@app.route('/doctors')
def doctors():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.EID, e.FirstName, e.LastName, e.Sex, d.Dept, d.Qualification 
            FROM doctor d 
            JOIN employee e ON d.EID = e.EID
        """)
        doctors = cursor.fetchall()
        conn.close()
        return render_template('doctors.html', doctors=doctors)
    except Exception as e:
        return f"Database error: {str(e)}"


@app.route('/doctors/edit/<int:eid>', methods=['GET', 'POST'])
def edit_doctor(eid):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if request.method == 'POST':
            first_name = request.form.get('first_name')
            last_name = request.form.get('last_name')
            sex = request.form.get('sex')
            dept = request.form.get('dept')
            qualification = request.form.get('qualification')

            try:
                cur.execute("START TRANSACTION")
                cur.execute("UPDATE employee SET FirstName=%s, LastName=%s, Sex=%s WHERE EID=%s",
                            (first_name, last_name, sex, eid))
                cur.execute("UPDATE doctor SET Dept=%s, Qualification=%s WHERE EID=%s",
                            (dept, qualification, eid))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return redirect('/doctors')

        cur.execute("SELECT e.EID, e.FirstName, e.LastName, e.Sex, d.Dept, d.Qualification FROM doctor d JOIN employee e ON d.EID = e.EID WHERE e.EID = %s", (eid,))
        doctor = cur.fetchone()
        conn.close()
        if not doctor:
            return "Doctor not found", 404
        return render_template('edit_doctor.html', doctor=doctor)
    except Exception as e:
        return f"Error: {e}"

@app.route('/doctors/add', methods=['GET', 'POST'])
def add_doctor():
    if request.method == 'POST':
        try:
            eid = request.form['eid']
            first_name = request.form['first_name']
            last_name = request.form['last_name']
            sex = request.form['sex']
            dept = request.form['dept']
            qualification = request.form['qualification']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            # wrap in transaction
            try:
                cursor.execute("START TRANSACTION")
                # insert employee only if not exists
                cursor.execute("SELECT 1 FROM employee WHERE EID = %s", (eid,))
                if cursor.fetchone() is None:
                    cursor.execute(
                        "INSERT INTO employee (EID, FirstName, LastName, Sex) VALUES (%s, %s, %s, %s)",
                        (eid, first_name, last_name, sex)
                    )

                # insert doctor subtype (may fail if exists)
                cursor.execute("SELECT 1 FROM doctor WHERE EID = %s", (eid,))
                if cursor.fetchone() is None:
                    cursor.execute(
                        "INSERT INTO doctor (EID, Dept, Qualification) VALUES (%s, %s, %s)",
                        (eid, dept, qualification)
                    )

                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return redirect('/doctors')
        except Exception as e:
            return f"Error adding doctor: {str(e)}"
    
    return render_template('add_doctor.html')

@app.route('/doctors/delete/<int:eid>')
def delete_doctor(eid):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM doctor WHERE EID = %s", (eid,))
        cursor.execute("DELETE FROM employee WHERE EID = %s", (eid,))
        conn.commit()
        conn.close()
        return redirect('/doctors')
    except Exception as e:
        return f"Error deleting doctor: {str(e)}"

# ==================== BILL CRUD ====================
@app.route('/bills')
def bills():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
                        SELECT b.BID, b.Amount, b.BillDate, p.PID, p.FirstName, p.LastName,
                                     -- pick a representative doctor (first assigned) for this patient
                                                         (
                                                             /* Choose the most-recent doctor for the patient by latest prescription date (if any) */
                                                             SELECT CONCAT(e.FirstName, ' ', e.LastName)
                                                             FROM patientdoctor pd2
                                                             JOIN doctor d2 ON pd2.EID = d2.EID
                                                             JOIN employee e ON d2.EID = e.EID
                                                             LEFT JOIN Prescription pr ON pr.EID = pd2.EID AND pr.PID = p.PID
                                                             WHERE pd2.PID = p.PID
                                                             GROUP BY pd2.EID
                                                             ORDER BY MAX(pr.PrescriptionDate) DESC
                                                             LIMIT 1
                                                         ) AS DoctorName,
                                                         (
                                                             SELECT d3.Dept
                                                             FROM patientdoctor pd3
                                                             JOIN doctor d3 ON pd3.EID = d3.EID
                                                             LEFT JOIN Prescription pr2 ON pr2.EID = pd3.EID AND pr2.PID = p.PID
                                                             WHERE pd3.PID = p.PID
                                                             GROUP BY pd3.EID
                                                             ORDER BY MAX(pr2.PrescriptionDate) DESC
                                                             LIMIT 1
                                                         ) AS DoctorDept
                        FROM bill b 
                        JOIN patient p ON b.PID = p.PID
        """)
        bills = cursor.fetchall()
        conn.close()
        return render_template('bills.html', bills=bills)
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/bills/add', methods=['GET', 'POST'])
def add_bill():
    if request.method == 'POST':
        try:
            bid = request.form['bid']
            amount = request.form['amount']
            bill_date = request.form['bill_date']
            pid = request.form['pid']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO bill (BID, Amount, BillDate, PID) VALUES (%s, %s, %s, %s)",
                (bid, amount, bill_date, pid)
            )
            conn.commit()
            conn.close()
            return redirect('/bills')
        except Exception as e:
            return f"Error adding bill: {str(e)}"
    
    # Get patients for dropdown
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT PID, FirstName, LastName FROM patient")
        patients = cursor.fetchall()
        conn.close()
        return render_template('add_bill.html', patients=patients)
    except Exception as e:
        return f"Error: {str(e)}"


@app.route('/bills/edit/<int:bid>', methods=['GET', 'POST'])
def edit_bill(bid):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if request.method == 'POST':
            amount = request.form.get('amount')
            bill_date = request.form.get('bill_date')
            pid = request.form.get('pid')
            cur.execute("UPDATE bill SET Amount=%s, BillDate=%s, PID=%s WHERE BID=%s", (amount, bill_date, pid, bid))
            conn.commit()
            conn.close()
            return redirect('/bills')

        # GET
        cur.execute("SELECT BID, Amount, BillDate, PID FROM bill WHERE BID = %s", (bid,))
        bill = cur.fetchone()
        cur.execute("SELECT PID, FirstName, LastName FROM patient")
        patients = cur.fetchall()
        conn.close()
        if not bill:
            return "Bill not found", 404
        return render_template('edit_bill.html', bill=bill, patients=patients)
    except Exception as e:
        return f"Error: {e}"

@app.route('/bills/delete/<int:bid>')
def delete_bill(bid):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM bill WHERE BID = %s", (bid,))
        conn.commit()
        conn.close()
        return redirect('/bills')
    except Exception as e:
        return f"Error deleting bill: {str(e)}"

# ==================== MEDICINE CRUD ====================
@app.route('/medicines')
def medicines():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM medicine")
        medicines = cursor.fetchall()
        conn.close()
        return render_template('medicines.html', medicines=medicines)
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/medicines/add', methods=['GET', 'POST'])
def add_medicine():
    if request.method == 'POST':
        try:
            medid = request.form['medid']
            med_name = request.form['med_name']
            expiry_date = request.form['expiry_date']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO medicine (MedID, MedName, ExpiryDate) VALUES (%s, %s, %s)",
                (medid, med_name, expiry_date)
            )
            conn.commit()
            conn.close()
            return redirect('/medicines')
        except Exception as e:
            return f"Error adding medicine: {str(e)}"
    
    return render_template('add_medicine.html')


@app.route('/medicines/edit/<int:medid>', methods=['GET', 'POST'])
def edit_medicine(medid):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if request.method == 'POST':
            med_name = request.form.get('med_name')
            expiry_date = request.form.get('expiry_date')
            cur.execute("UPDATE medicine SET MedName=%s, ExpiryDate=%s WHERE MedID=%s", (med_name, expiry_date, medid))
            conn.commit()
            conn.close()
            return redirect('/medicines')

        cur.execute("SELECT MedID, MedName, ExpiryDate FROM medicine WHERE MedID = %s", (medid,))
        med = cur.fetchone()
        conn.close()
        if not med:
            return "Medicine not found", 404
        return render_template('edit_medicine.html', med=med)
    except Exception as e:
        return f"Error: {e}"

@app.route('/medicines/delete/<int:medid>')
def delete_medicine(medid):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM medicine WHERE MedID = %s", (medid,))
        conn.commit()
        conn.close()
        return redirect('/medicines')
    except Exception as e:
        return f"Error deleting medicine: {str(e)}"

# ==================== PRESCRIPTION MANAGEMENT ====================
@app.route('/prescriptions')
def prescriptions():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT p.EID, e.FirstName as DoctorFirstName, e.LastName as DoctorLastName,
                   p.PID, pat.FirstName as PatientFirstName, pat.LastName as PatientLastName,
                   p.MedID, m.MedName, p.PrescriptionDate, p.Dosage
            FROM prescription p
            JOIN doctor d ON p.EID = d.EID
            JOIN employee e ON d.EID = e.EID
            JOIN patient pat ON p.PID = pat.PID
            JOIN medicine m ON p.MedID = m.MedID
        """)
        prescriptions = cursor.fetchall()
        conn.close()
        return render_template('prescriptions.html', prescriptions=prescriptions)
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/prescriptions/add', methods=['GET', 'POST'])
def add_prescription():
    if request.method == 'POST':
        try:
            eid = request.form['eid']
            pid = request.form['pid']
            medid = request.form['medid']
            prescription_date = request.form['prescription_date']
            dosage = request.form['dosage']
            
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO prescription (EID, PID, MedID, PrescriptionDate, Dosage) VALUES (%s, %s, %s, %s, %s)",
                (eid, pid, medid, prescription_date, dosage)
            )
            conn.commit()
            conn.close()
            return redirect('/prescriptions')
        except Exception as e:
            return f"Error adding prescription: {str(e)}"
    
    # Get doctors, patients, medicines for dropdowns
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT EID, FirstName, LastName FROM employee WHERE EID IN (SELECT EID FROM doctor)")
        doctors = cursor.fetchall()
        
        cursor.execute("SELECT PID, FirstName, LastName FROM patient")
        patients = cursor.fetchall()
        
        cursor.execute("SELECT MedID, MedName FROM medicine")
        medicines = cursor.fetchall()
        
        conn.close()
        return render_template('add_prescription.html', 
                             doctors=doctors, patients=patients, medicines=medicines)
    except Exception as e:
        return f"Error: {str(e)}"

# ==================== ROOM ASSIGNMENT ====================
@app.route('/rooms')
def rooms():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT r.R_No, r.Type, r.Capacity, 
                   ra.PID, p.FirstName, p.LastName, ra.AssignedDate
            FROM room r 
            LEFT JOIN roomassignment ra ON r.R_No = ra.R_No
            LEFT JOIN patient p ON ra.PID = p.PID
        """)
        rooms = cursor.fetchall()
        conn.close()
        return render_template('rooms.html', rooms=rooms)
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/rooms/assign', methods=['POST'])
def assign_room():
    """Assign a patient to a room and trigger check_room_capacity."""
    try:
        pid = request.form['pid']
        room_no = request.form['room_no']
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO RoomAssignment (PID, R_No)
            VALUES (%s, %s)
            """,
            (pid, room_no)
        )
        conn.commit()
        conn.close()
        return redirect(url_for('rooms'))
    except Exception as e:
        return f"Error assigning room: {str(e)}"

# ==================== ADVANCED FEATURES USING TRIGGERS/FUNCTIONS ====================
@app.route('/patient_summary/<int:pid>')
def patient_summary(pid):
    """Use the patient_summary procedure"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('patient_summary', [pid])
        results = []

        # Handle multiple result sets using nextset()
        while True:
            rows = cursor.fetchall()
            if rows:
                results.extend(rows)
            if not cursor.nextset():
                break

        conn.close()
        
        # Create a simple HTML display
        if results:
            html = f"<h2>Patient Summary for PID: {pid}</h2><table border='1'><tr>"
            # Add headers
            for key in results[0].keys():
                html += f"<th>{key}</th>"
            html += "</tr>"
            # Add data
            for row in results:
                html += "<tr>"
                for value in row.values():
                    html += f"<td>{value}</td>"
                html += "</tr>"
            html += "</table>"
            return html + '<br><a href="/patients">Back to Patients</a>'
        else:
            return f"No data found for patient {pid} <a href='/patients'>Back to Patients</a>"
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/discharge_patient/<int:pid>')
def discharge_patient(pid):
    """Use the discharge procedure"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('sp_DischargePatient', [pid])
        conn.commit()
        conn.close()
        return render_template('procedure_result.html',
                               title='Discharge Patient',
                               message=(f"✅ Patient {pid} discharged successfully! <a href='/patients'>View Patients</a>"),
                               back_url='/patients')
    except Exception as e:
        return f"Error discharging patient: {str(e)}"

@app.route('/monthly_revenue')
def monthly_revenue():
    """Show monthly revenue report"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Get current month and year
        current_month = datetime.now().month
        current_year = datetime.now().year
        
        cursor.callproc('monthly_revenue_report', [current_month, current_year])
        # fetch first available result set row
        result = None
        while True:
            rows = cursor.fetchall()
            if rows:
                result = rows[0]
                break
            if not cursor.nextset():
                break
        
        conn.close()
        
        if result:
            revenue = result['TotalRevenue'] or 0
            return render_template('procedure_result.html',
                                   title='Monthly Revenue',
                                   data={'Month': current_month, 'Year': current_year, 'Total Revenue': f"{revenue:.2f}"},
                                   back_url='/')
        else:
            return render_template('procedure_result.html',
                                   title='Monthly Revenue',
                                   message='No revenue data found',
                                   back_url='/')
    except Exception as e:
        return f"Error: {str(e)}"

@app.route('/patient_bills/<int:pid>')
def patient_bills(pid):
    """Use the patient bill summary procedure"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('sp_GetPatientBillSummary', [pid])

        # collect all result sets
        result_sets = []
        while True:
            rows = cursor.fetchall()
            result_sets.append(rows)
            if not cursor.nextset():
                break

        results = {}
        # procedure returns summary first then bills list
        if result_sets:
            if result_sets[0]:
                # first result set likely contains summary
                if 'PatientName' in result_sets[0][0]:
                    results['summary'] = result_sets[0][0]
            if len(result_sets) > 1 and result_sets[1]:
                results['bills'] = result_sets[1]
        
        conn.close()
        
        # Create HTML output
        html = f"<h2>Bill Summary for Patient {pid}</h2>"
        if 'summary' in results:
            html += f"<h3>Patient: {results['summary']['PatientName']}</h3>"
            html += f"<h3>Total Due: ${results['summary']['TotalDue']:.2f}</h3>"
        
        if 'bills' in results and results['bills']:
            html += "<h4>Bill Details:</h4><table border='1'><tr><th>Bill ID</th><th>Date</th><th>Amount</th></tr>"
            for bill in results['bills']:
                html += f"<tr><td>{bill['BID']}</td><td>{bill['BillDate']}</td><td>${bill['Amount']:.2f}</td></tr>"
            html += "</table>"
        else:
            html += "<p>No bills found for this patient.</p>"
        
        return html + '<br><a href="/patients">Back to Patients</a>'
    except Exception as e:
        return f"Error: {str(e)}"

# ==================== EMPLOYEE MANAGEMENT ====================
@app.route('/employees')
def employees():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT e.*, sup.FirstName as SupervisorFirstName, sup.LastName as SupervisorLastName
            FROM employee e 
            LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
        """)
        employees = cursor.fetchall()
        conn.close()
        
        # Render the new template
        return render_template('employees.html', rows=employees)
    except Exception as e:
        return f"Error: {str(e)}"


@app.route('/employees/add', methods=['GET', 'POST'])
def add_employee():
    if request.method == 'POST':
        eid = request.form.get('eid')
        first_name = request.form.get('first_name')
        last_name = request.form.get('last_name')
        sex = request.form.get('sex')
        emp_type = request.form.get('type')  # doctor, nurse, or ''
        dept = request.form.get('dept')
        qualification = request.form.get('qualification')
        supervisor = request.form.get('supervisor') or None

        try:
            conn = get_db_connection()
            cur = conn.cursor()
            # auto-generate EID if not provided
            if not eid:
                cur.execute("SELECT COALESCE(MAX(EID), 0) + 1 AS next_eid FROM employee")
                eid = cur.fetchone()['next_eid']

            # wrap in transaction
            cur.execute("START TRANSACTION")

            # check existing employee
            cur.execute("SELECT 1 FROM employee WHERE EID = %s", (eid,))
            exists = cur.fetchone() is not None
            if exists:
                raise Exception(f"Employee with EID {eid} already exists")

            # insert employee (include SupervisorEID if provided)
            cur.execute(
                "INSERT INTO employee (EID, FirstName, LastName, Sex, SupervisorEID) VALUES (%s, %s, %s, %s, %s)",
                (eid, first_name, last_name, sex, supervisor if supervisor else None)
            )

            if emp_type == 'doctor':
                cur.execute("INSERT INTO doctor (EID, Dept, Qualification) VALUES (%s, %s, %s)",
                            (eid, dept or None, qualification or ''))
            elif emp_type == 'nurse':
                cur.execute("INSERT INTO nurse (EID) VALUES (%s)", (eid,))

            conn.commit()
            conn.close()
            return redirect('/employees')
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            return f"Error adding employee: {e}"

    # GET - supply supervisors list
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT EID, FirstName, LastName FROM employee ORDER BY EID")
        supervisors = cur.fetchall()
        conn.close()
    except Exception:
        supervisors = []
    return render_template('add_employee.html', supervisors=supervisors)


@app.route('/employees/edit/<int:eid>', methods=['GET', 'POST'])
def edit_employee(eid):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        if request.method == 'POST':
            first_name = request.form.get('first_name')
            last_name = request.form.get('last_name')
            sex = request.form.get('sex')
            cur.execute("UPDATE employee SET FirstName=%s, LastName=%s, Sex=%s WHERE EID=%s",
                        (first_name, last_name, sex, eid))
            conn.commit()
            conn.close()
            return redirect('/employees')

        cur.execute("SELECT * FROM employee WHERE EID = %s", (eid,))
        employee = cur.fetchone()
        conn.close()
        if not employee:
            return "Employee not found", 404
        return render_template('edit_employee.html', employee=employee)
    except Exception as e:
        return f"Error: {e}"


@app.route('/employees/delete/<int:eid>')
def delete_employee(eid):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # remove subtype records first
        cur.execute("DELETE FROM prescription WHERE EID = %s", (eid,))
        cur.execute("DELETE FROM doctor WHERE EID = %s", (eid,))
        cur.execute("DELETE FROM nurse WHERE EID = %s", (eid,))
        cur.execute("DELETE FROM admin WHERE EID = %s", (eid,))
        cur.execute("DELETE FROM employee_phone WHERE EID = %s", (eid,))
        cur.execute("DELETE FROM employee WHERE EID = %s", (eid,))
        conn.commit()
        conn.close()
        return redirect('/employees')
    except Exception as e:
        return f"Error deleting employee: {e}"


@app.route('/admins')
def admins():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Join to employee to show name and supervisor information
        cur.execute("""
            SELECT a.EID,
                   e.FirstName AS FirstName, e.LastName AS LastName,
                   sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
            FROM admin a
            JOIN employee e ON a.EID = e.EID
            LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('admin.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/billaudit')
def billaudit():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM billaudit ORDER BY ChangeDate DESC")
        rows = cur.fetchall()
        conn.close()
        return render_template('billaudit.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/dependents')
def dependents():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM dependent")
        rows = cur.fetchall()
        conn.close()
        return render_template('dependent.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/employee_phones')
def employee_phones():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Join employee to show name and their supervisor
        cur.execute("""
            SELECT ep.EID,
                   e.FirstName AS EmployeeFirstName, e.LastName AS EmployeeLastName,
                   ep.PhNo,
                   sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
            FROM employee_phone ep
            JOIN employee e ON ep.EID = e.EID
            LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('employee_phone.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/nurses')
def nurses():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Show nurse info with employee name and supervisor
        cur.execute("""
            SELECT n.EID,
                   e.FirstName AS FirstName, e.LastName AS LastName,
                   sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
            FROM nurse n
            JOIN employee e ON n.EID = e.EID
            LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('nurse.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/patient_phones')
def patient_phones():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM patient_phone")
        rows = cur.fetchall()
        conn.close()
        return render_template('patient_phone.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/patient_audit')
def patient_audit():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM patientaudit ORDER BY ChangeDate DESC")
        rows = cur.fetchall()
        conn.close()
        return render_template('patientaudit.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/patientdoctor')
def patientdoctor():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Show patient-doctor assignments with patient and doctor names and doctor's supervisor
        cur.execute("""
            SELECT pd.PID,
                   pat.FirstName AS PatientFirstName, pat.LastName AS PatientLastName,
                   pd.EID,
                   CONCAT(e.FirstName, ' ', e.LastName) AS DoctorName,
                   d.Dept AS DoctorDept,
                   sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
            FROM patientdoctor pd
            LEFT JOIN patient pat ON pd.PID = pat.PID
            LEFT JOIN doctor d ON pd.EID = d.EID
            LEFT JOIN employee e ON d.EID = e.EID
            LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('patientdoctor.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/patientdoctor/add', methods=['GET', 'POST'])
def assign_doctor_route():
    """Show a simple form to assign a doctor to a patient using the
    existing stored procedure `assign_doctor(new_pid, dept_name)`.
    Only patient PID and department are required as inputs.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        if request.method == 'POST':
            pid = request.form.get('pid')
            dept = request.form.get('dept')
            if not pid or not dept:
                return "Patient and Department are required", 400

            try:
                # Call the stored procedure which will pick a doctor in the dept
                cur.callproc('assign_doctor', (int(pid), dept))
                conn.commit()
                return redirect('/patientdoctor')
            except Exception as e:
                conn.rollback()
                return f"Error assigning doctor: {e}", 500

        # GET - provide patient list and department list (distinct from doctor table)
        cur.execute("SELECT PID, FirstName, LastName FROM patient ORDER BY PID")
        patients = cur.fetchall()

        cur.execute("SELECT DISTINCT Dept FROM doctor WHERE Dept IS NOT NULL ORDER BY Dept")
        depts = [row['Dept'] for row in cur.fetchall()]

        conn.close()
        return render_template('assign_doctor.html', patients=patients, depts=depts)

    except Exception as e:
        return f"Error: {e}", 500


@app.route('/patientdoctor/delete')
def delete_patientdoctor():
    pid = request.args.get('pid')
    eid = request.args.get('eid')
    if not pid or not eid:
        return "Missing pid or eid", 400
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM patientdoctor WHERE PID = %s AND EID = %s", (pid, eid))
        conn.commit()
        conn.close()
        return redirect('/patientdoctor')
    except Exception as e:
        return f"Error deleting assignment: {e}", 500


@app.route('/records')
def records_view():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Show records with patient name and the admin employee who maintains the record (with their supervisor)
        cur.execute("""
            SELECT r.RecordNo, r.Type, r.PID,
                   p.FirstName AS PatientFirstName, p.LastName AS PatientLastName,
                   r.MaintainedBy_EID,
                   emp.FirstName AS MaintainedByFirstName, emp.LastName AS MaintainedByLastName,
                   sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName,
                   r.RecordDate
            FROM records r
            LEFT JOIN patient p ON r.PID = p.PID
            LEFT JOIN admin a ON r.MaintainedBy_EID = a.EID
            LEFT JOIN employee emp ON a.EID = emp.EID
            LEFT JOIN employee sup ON emp.SupervisorEID = sup.EID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('records.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/table/<table_name>')
def table_shortcut(table_name):
    """Serve a generic read-only view for a set of allowed tables.

    For safety we only allow a curated list of table names and run
    pre-defined SELECT statements (some include joins to show employee
    names/supervisors). This lets legacy links like /table/admin work
    while preventing arbitrary SQL execution.
    """
    name = table_name.lower()

    queries = {
        'admin': ("Admins",
                  """
                  SELECT a.EID,
                         e.FirstName AS FirstName, e.LastName AS LastName,
                         sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
                  FROM admin a
                  JOIN employee e ON a.EID = e.EID
                  LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
                  """),

        'nurse': ("Nurses",
                  """
                  SELECT n.EID,
                         e.FirstName AS FirstName, e.LastName AS LastName,
                         sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
                  FROM nurse n
                  JOIN employee e ON n.EID = e.EID
                  LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
                  """),

        'employee_phone': ("Employee Phones",
                  """
                  SELECT ep.EID,
                         e.FirstName AS EmployeeFirstName, e.LastName AS EmployeeLastName,
                         ep.PhNo,
                         sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
                  FROM employee_phone ep
                  JOIN employee e ON ep.EID = e.EID
                  LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
                  """),

        'patientdoctor': ("Patient-Doctor Assignments",
                  """
                  SELECT pd.PID,
                         pat.FirstName AS PatientFirstName, pat.LastName AS PatientLastName,
                         pd.EID,
                         e.FirstName AS DoctorFirstName, e.LastName AS DoctorLastName,
                         sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName
                  FROM patientdoctor pd
                  LEFT JOIN patient pat ON pd.PID = pat.PID
                  LEFT JOIN doctor d ON pd.EID = d.EID
                  LEFT JOIN employee e ON d.EID = e.EID
                  LEFT JOIN employee sup ON e.SupervisorEID = sup.EID
                  """),

        'records': ("Records",
                  """
                  SELECT r.RecordNo, r.Type, r.PID,
                         p.FirstName AS PatientFirstName, p.LastName AS PatientLastName,
                         r.MaintainedBy_EID,
                         emp.FirstName AS MaintainedByFirstName, emp.LastName AS MaintainedByLastName,
                         sup.EID AS SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName,
                         r.RecordDate
                  FROM records r
                  LEFT JOIN patient p ON r.PID = p.PID
                  LEFT JOIN admin a ON r.MaintainedBy_EID = a.EID
                  LEFT JOIN employee emp ON a.EID = emp.EID
                  LEFT JOIN employee sup ON emp.SupervisorEID = sup.EID
                  """),

    'patients': ("Patients", "SELECT * FROM patient"),
    'patient': ("Patients", "SELECT * FROM patient"),
    'doctors': ("Doctors",
            "SELECT e.EID, e.FirstName, e.LastName, d.Dept, d.Qualification FROM doctor d JOIN employee e ON d.EID = e.EID"),
    'doctor': ("Doctors",
           "SELECT e.EID, e.FirstName, e.LastName, d.Dept, d.Qualification FROM doctor d JOIN employee e ON d.EID = e.EID"),
    # Employees (singular/plural)
    'employees': ("Employees",
              "SELECT e.EID, e.FirstName, e.LastName, e.Sex, e.SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName FROM employee e LEFT JOIN employee sup ON e.SupervisorEID = sup.EID"),
    'employee': ("Employees",
             "SELECT e.EID, e.FirstName, e.LastName, e.Sex, e.SupervisorEID, sup.FirstName AS SupervisorFirstName, sup.LastName AS SupervisorLastName FROM employee e LEFT JOIN employee sup ON e.SupervisorEID = sup.EID"),
    'bills': ("Bills",
          "SELECT b.BID, b.Amount, b.BillDate, p.PID, p.FirstName, p.LastName FROM bill b JOIN patient p ON b.PID = p.PID"),
    'bill': ("Bills",
         "SELECT b.BID, b.Amount, b.BillDate, p.PID, p.FirstName, p.LastName FROM bill b JOIN patient p ON b.PID = p.PID"),
    'billaudit': ("Bill Audit", "SELECT * FROM billaudit ORDER BY ChangeDate DESC"),
    'dependent': ("Dependents", "SELECT * FROM dependent"),
    'medicines': ("Medicines", "SELECT * FROM medicine"),
    'medicine': ("Medicines", "SELECT * FROM medicine"),
    'employee_phone': ("Employee Phones",
          "SELECT ep.EID, e.FirstName AS EmployeeFirstName, e.LastName AS EmployeeLastName, ep.PhNo FROM employee_phone ep JOIN employee e ON ep.EID = e.EID"),
    'employeephones': ("Employee Phones",
          "SELECT ep.EID, e.FirstName AS EmployeeFirstName, e.LastName AS EmployeeLastName, ep.PhNo FROM employee_phone ep JOIN employee e ON ep.EID = e.EID"),
     'prescriptions': ("Prescriptions",
                          """
                          SELECT p.EID, e.FirstName AS DoctorFirstName, e.LastName AS DoctorLastName,
                                 p.PID, pat.FirstName AS PatientFirstName, pat.LastName AS PatientLastName,
                                 p.MedID, m.MedName, p.PrescriptionDate, p.Dosage
                          FROM prescription p
                          JOIN doctor d ON p.EID = d.EID
                          JOIN employee e ON d.EID = e.EID
                          JOIN patient pat ON p.PID = pat.PID
                          JOIN medicine m ON p.MedID = m.MedID
                          """),
     'prescription': ("Prescriptions",
                """
                SELECT p.EID, e.FirstName AS DoctorFirstName, e.LastName AS DoctorLastName,
                    p.PID, pat.FirstName AS PatientFirstName, pat.LastName AS PatientLastName,
                    p.MedID, m.MedName, p.PrescriptionDate, p.Dosage
                FROM prescription p
                JOIN doctor d ON p.EID = d.EID
                JOIN employee e ON d.EID = e.EID
                JOIN patient pat ON p.PID = pat.PID
                JOIN medicine m ON p.MedID = m.MedID
                """),
    'rooms': ("Rooms",
          "SELECT r.R_No, r.Type, r.Capacity, ra.PID, p.FirstName, p.LastName, ra.AssignedDate FROM room r LEFT JOIN roomassignment ra ON r.R_No = ra.R_No LEFT JOIN patient p ON ra.PID = p.PID"),
    'room': ("Rooms",
         "SELECT r.R_No, r.Type, r.Capacity, ra.PID, p.FirstName, p.LastName, ra.AssignedDate FROM room r LEFT JOIN roomassignment ra ON r.R_No = ra.R_No LEFT JOIN patient p ON ra.PID = p.PID"),
    'roomassignment': ("Room Assignments", "SELECT * FROM roomassignment"),
    'roomassignments': ("Room Assignments", "SELECT * FROM roomassignment"),
    'tests': ("Tests",
          "SELECT t.TestID, t.Type, t.Result, t.PID, p.FirstName as PatientFirstName, p.LastName as PatientLastName FROM test t LEFT JOIN patient p ON t.PID = p.PID ORDER BY t.TestID"),
    'test': ("Tests",
         "SELECT t.TestID, t.Type, t.Result, t.PID, p.FirstName as PatientFirstName, p.LastName as PatientLastName FROM test t LEFT JOIN patient p ON t.PID = p.PID ORDER BY t.TestID"),
    'patient_phone': ("Patient Phones", "SELECT pp.PID, pp.PhNo, p.FirstName, p.LastName FROM patient_phone pp JOIN patient p ON pp.PID = p.PID"),
    'patient_phones': ("Patient Phones", "SELECT pp.PID, pp.PhNo, p.FirstName, p.LastName FROM patient_phone pp JOIN patient p ON pp.PID = p.PID"),
    'patientaudit': ("Patient Audit", "SELECT * FROM patientaudit ORDER BY ChangeDate DESC")
    }

    if name not in queries:
        return f"No table view available for '{table_name}'", 404

    title, sql = queries[name]
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall()
        conn.close()

        # Define available actions (add/edit/delete) for known tables
        actions_map = {
            'patients': {'add': '/patients/add', 'edit_url': '/patients/edit/{id}', 'edit_field': 'PID', 'delete_url': '/patients/delete/{id}', 'delete_field': 'PID'},
            'patient': {'add': '/patients/add', 'edit_url': '/patients/edit/{id}', 'edit_field': 'PID', 'delete_url': '/patients/delete/{id}', 'delete_field': 'PID'},
            'employees': {'add': '/employees/add', 'edit_url': '/employees/edit/{id}', 'edit_field': 'EID', 'delete_url': '/employees/delete/{id}', 'delete_field': 'EID'},
            'employee': {'add': '/employees/add', 'edit_url': '/employees/edit/{id}', 'edit_field': 'EID', 'delete_url': '/employees/delete/{id}', 'delete_field': 'EID'},
            'doctors': {'add': '/doctors/add', 'delete_url': '/doctors/delete/{id}', 'delete_field': 'EID'},
            'doctor': {'add': '/doctors/add', 'delete_url': '/doctors/delete/{id}', 'delete_field': 'EID'},
            'bills': {'add': '/bills/add', 'delete_url': '/bills/delete/{id}', 'delete_field': 'BID'},
            'bill': {'add': '/bills/add', 'delete_url': '/bills/delete/{id}', 'delete_field': 'BID'},
            'medicines': {'add': '/medicines/add', 'delete_url': '/medicines/delete/{id}', 'delete_field': 'MedID'},
            'medicine': {'add': '/medicines/add', 'delete_url': '/medicines/delete/{id}', 'delete_field': 'MedID'},
            'prescriptions': {'add': '/prescriptions/add'},
            'prescription': {'add': '/prescriptions/add'},
            'tests': {'add': '/tests/add'},
            'test': {'add': '/tests/add'},
            'patientdoctor': {'add': '/patientdoctor/add'},
            'patientdoctor_assign': {'add': '/patientdoctor/add'}
        }

        actions = actions_map.get(name, {})

        return render_template('list_generic.html', title=title, rows=rows, actions=actions)
    except Exception as e:
        return f"Error fetching table '{table_name}': {e}", 500


@app.route('/roomassignments')
def room_assignments():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT * FROM roomassignment")
        rows = cur.fetchall()
        conn.close()
        return render_template('roomassignment.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/tests')
def tests_view():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        # Join with patient to show patient names if available
        cur.execute("""
            SELECT t.TestID, t.Type, t.Result, t.PID, p.FirstName as PatientFirstName, p.LastName as PatientLastName
            FROM test t
            LEFT JOIN patient p ON t.PID = p.PID
            ORDER BY t.TestID
        """)
        rows = cur.fetchall()
        conn.close()
        return render_template('test.html', rows=rows)
    except Exception as e:
        return f"Error: {e}"


@app.route('/tests/add', methods=['GET', 'POST'])
def add_test():
    if request.method == 'POST':
        try:
            testid = request.form['testid']
            ttype = request.form['type']
            result = request.form['result']
            pid = request.form.get('pid') or None

            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO test (TestID, Type, Result, PID) VALUES (%s, %s, %s, %s)",
                (testid, ttype, result, pid)
            )
            conn.commit()
            conn.close()
            return redirect('/tests')
        except Exception as e:
            return f"Error adding test: {e}"

    # GET - show form
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT PID, FirstName, LastName FROM patient")
        patients = cur.fetchall()
        conn.close()
        return render_template('add_test.html', patients=patients)
    except Exception as e:
        return f"Error: {e}"

# ==================== FUNCTION: CALCULATE AGE ====================
@app.route('/calc_age/<dob>')
def calculate_age(dob):
    """Calculate age using the calc_age function."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT calc_age(%s) AS age", (dob,))
        result = cursor.fetchone()
        conn.close()
        return render_template('procedure_result.html',
                               title=f'Calculate Age',
                               data={'DOB': dob, 'Age': result['age']},
                               back_url='/' )
    except Exception as e:
        return f"Error calculating age: {str(e)}"

# ==================== FUNCTION: PATIENT FULL NAME ====================
@app.route('/patient_full_name/<int:pid>')
def patient_full_name(pid):
    """Get full name of a patient using the patient_full_name function."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT patient_full_name(%s) AS full_name", (pid,))
        result = cursor.fetchone()
        conn.close()
        return render_template('procedure_result.html',
                               title='Patient Full Name',
                               data={'PID': pid, 'Full Name': result['full_name']},
                               back_url='/patients')
    except Exception as e:
        return f"Error fetching patient full name: {str(e)}"

# ==================== FUNCTION: GET PATIENT TOTAL BILL ====================
@app.route('/patient_total_bill/<int:pid>')
def patient_total_bill(pid):
    """Get total bill of a patient using the get_patient_total_bill function."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT get_patient_total_bill(%s) AS total_bill", (pid,))
        result = cursor.fetchone()
        conn.close()
        return render_template('procedure_result.html',
                               title='Patient Total Bill',
                               data={'PID': pid, 'Total Bill': f"{result['total_bill']:.2f}"},
                               back_url=f'/patients')
    except Exception as e:
        return f"Error fetching patient total bill: {str(e)}"

# Duplicate PROCEDURE: PATIENT SUMMARY removed.
# The active `patient_summary` route is defined earlier under
# "ADVANCED FEATURES USING TRIGGERS/FUNCTIONS" and returns an
# HTML summary. Keeping a single definition prevents Flask
# endpoint collisions.

# ==================== PROCEDURE: MONTHLY REVENUE REPORT ====================
@app.route('/monthly_revenue/<int:month>/<int:year>')
def monthly_revenue_report(month, year):
    """Get monthly revenue report using the monthly_revenue_report procedure."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('monthly_revenue_report', [month, year])
        result = cursor.fetchall()
        conn.close()
        # render nicely
        total = result[0]['TotalRevenue'] if result and len(result) > 0 else 0
        return render_template('procedure_result.html',
                               title=f'Monthly Revenue ({month}/{year})',
                               data={'Month': month, 'Year': year, 'Total Revenue': f"{(total or 0):.2f}"},
                               back_url='/')
    except Exception as e:
        return f"Error fetching monthly revenue report: {str(e)}"

# ==================== PROCEDURE: DISCHARGE SUMMARY ====================
@app.route('/discharge_summary/<int:pid>')
def discharge_summary(pid):
    """Get discharge summary of a patient using the discharge_summary procedure."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('discharge_summary', [pid])
        result = cursor.fetchall()
        conn.close()
        # render table if rows exist
        headers = result[0].keys() if result else []
        return render_template('procedure_result.html',
                               title=f'Discharge Summary for {pid}',
                               rows=result,
                               headers=headers,
                               back_url=f'/patients')
    except Exception as e:
        return f"Error fetching discharge summary: {str(e)}"

# ==================== PROCEDURE: PATIENT PRESCRIPTION HISTORY ====================
@app.route('/patient_prescription_history/<int:pid>')
def patient_prescription_history(pid):
    """Get prescription history of a patient using the patient_prescription_history procedure."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.callproc('patient_prescription_history', [pid])
        result = cursor.fetchall()
        conn.close()
        headers = result[0].keys() if result else []
        return render_template('procedure_result.html',
                               title=f'Prescription History for {pid}',
                               rows=result,
                               headers=headers,
                               back_url=f'/patients')
    except Exception as e:
        return f"Error fetching prescription history: {str(e)}"
        
# ==================== UTILITY ROUTES ====================
@app.route('/debug')
def debug():
    """Debug route to check database contents"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        results = {}
        tables = ['patient', 'employee', 'doctor', 'bill', 'medicine', 'room', 'prescription', 'roomassignment']
        
        for table in tables:
            cursor.execute(f"SELECT COUNT(*) as count FROM {table}")
            count = cursor.fetchone()['count']
            results[table] = {'count': count}
            
            if count > 0:
                cursor.execute(f"SELECT * FROM {table} LIMIT 3")
                results[table]['data'] = cursor.fetchall()
        
        conn.close()
        
        html_output = "<h1>Database Debug Info</h1>"
        for table, info in results.items():
            html_output += f"<h3>📊 {table}: {info['count']} rows</h3>"
            if info['count'] > 0 and 'data' in info:
                html_output += "<table border='1' style='border-collapse: collapse; width: 100%; margin: 10px 0;'><tr style='background-color: #f2f2f2;'>"
                if info['data']:
                    for key in info['data'][0].keys():
                        html_output += f"<th style='padding: 8px; border: 1px solid #ddd;'>{key}</th>"
                    html_output += "</tr>"
                    for row in info['data']:
                        html_output += "<tr>"
                        for value in row.values():
                            html_output += f"<td style='padding: 8px; border: 1px solid #ddd;'>{value}</td>"
                        html_output += "</tr>"
                html_output += "</table>"
            else:
                html_output += "<p>No data found</p>"
            html_output += "<hr>"
        
        return html_output
        
    except Exception as e:
        return f"❌ Database Error: {str(e)}"

@app.route('/add_complete_data')
def add_complete_data():
    """Add complete sample data"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Clear existing data
        cursor.execute("DELETE FROM prescription")
        cursor.execute("DELETE FROM patientdoctor")
        cursor.execute("DELETE FROM roomassignment")
        cursor.execute("DELETE FROM bill")
        cursor.execute("DELETE FROM dependent")
        cursor.execute("DELETE FROM patient_phone")
        cursor.execute("DELETE FROM employee_phone")
        cursor.execute("DELETE FROM test")
        cursor.execute("DELETE FROM records")
        cursor.execute("DELETE FROM patient")
        cursor.execute("DELETE FROM doctor")
        cursor.execute("DELETE FROM nurse")
        cursor.execute("DELETE FROM admin")
        cursor.execute("DELETE FROM employee")
        cursor.execute("DELETE FROM medicine")
        cursor.execute("DELETE FROM room")
        
        # Add sample employees
        employees = [
            (1, 'John', 'Smith', 'M', None),
            (2, 'Sarah', 'Johnson', 'F', 1),
            (3, 'Mike', 'Brown', 'M', 1),
            (4, 'Emily', 'Davis', 'F', 2),
            (5, 'David', 'Wilson', 'M', 2)
        ]
        
        for emp in employees:
            cursor.execute("INSERT INTO employee (EID, FirstName, LastName, Sex, SupervisorEID) VALUES (%s, %s, %s, %s, %s)", emp)
        
        # Add sample doctors
        doctors = [
            (1, 'Cardiology', 'MD'),
            (2, 'Pediatrics', 'MBBS'),
            (3, 'Neurology', 'MD, DM')
        ]
        
        for doc in doctors:
            cursor.execute("INSERT INTO doctor (EID, Dept, Qualification) VALUES (%s, %s, %s)", doc)
        
        # Add sample patients
        patients = [
            (101, 'Alice', 'Williams', '1990-05-15', 33),
            (102, 'Bob', 'Davis', '1985-08-20', 38),
            (103, 'Carol', 'Miller', '1978-12-10', 45),
            (104, 'David', 'Wilson', '1995-03-25', 28),
            (105, 'Eva', 'Garcia', '1982-07-12', 41)
        ]
        
        for patient in patients:
            cursor.execute("INSERT INTO patient (PID, FirstName, LastName, DOB, Age) VALUES (%s, %s, %s, %s, %s)", patient)
        
        # Add sample bills
        bills = [
            (1, 250.00, '2024-01-15', 101),
            (2, 180.50, '2024-01-16', 102),
            (3, 320.75, '2024-01-17', 103)
        ]
        
        for bill in bills:
            cursor.execute("INSERT INTO bill (BID, Amount, BillDate, PID) VALUES (%s, %s, %s, %s)", bill)
        
        # Add sample medicines
        medicines = [
            (1, 'Paracetamol', '2025-12-31'),
            (2, 'Amoxicillin', '2025-06-30'),
            (3, 'Ibuprofen', '2025-09-15')
        ]
        
        for med in medicines:
            cursor.execute("INSERT INTO medicine (MedID, MedName, ExpiryDate) VALUES (%s, %s, %s)", med)
        
        # Add sample rooms
        rooms = [
            (101, 'General', 2),
            (102, 'ICU', 1),
            (103, 'Private', 1)
        ]
        
        for room in rooms:
            cursor.execute("INSERT INTO room (R_No, Type, Capacity) VALUES (%s, %s, %s)", room)
        
        # Add some admins for the triggers
        cursor.execute("INSERT IGNORE INTO admin (EID) VALUES (4)")  # Emily Davis as admin
        cursor.execute("INSERT IGNORE INTO admin (EID) VALUES (5)")  # David Wilson as admin

        # Add sample tests
        tests = [
            (1, 'Blood Test', 'Normal', 101),
            (2, 'X-Ray', 'Clear', 102),
            (3, 'MRI', 'No issues', 103)
        ]
        for t in tests:
            cursor.execute("INSERT INTO test (TestID, Type, Result, PID) VALUES (%s, %s, %s, %s)", t)
        
        conn.commit()
        conn.close()
        return "✅ Complete sample data added! <a href='/debug'>Check All Data</a> | <a href='/'>Dashboard</a>"
    except Exception as e:
        return f"Error: {str(e)}"

# ==================== SEARCH FUNCTIONALITY ====================
@app.route('/search')
def search():
    query = request.args.get('q', '')
    if not query:
        return "Please enter a search term"
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Search patients
        cursor.execute("SELECT * FROM patient WHERE FirstName LIKE %s OR LastName LIKE %s", 
                      (f'%{query}%', f'%{query}%'))
        patients = cursor.fetchall()
        
        # Search doctors
        cursor.execute("""
            SELECT e.*, d.Dept, d.Qualification 
            FROM employee e 
            JOIN doctor d ON e.EID = d.EID 
            WHERE e.FirstName LIKE %s OR e.LastName LIKE %s
        """, (f'%{query}%', f'%{query}%'))
        doctors = cursor.fetchall()
        
        conn.close()
        
        html = f"<h2>Search Results for '{query}'</h2>"
        
        if patients:
            html += "<h3>Patients:</h3><ul>"
            for patient in patients:
                html += f"<li>{patient['FirstName']} {patient['LastName']} (ID: {patient['PID']})</li>"
            html += "</ul>"
        
        if doctors:
            html += "<h3>Doctors:</h3><ul>"
            for doctor in doctors:
                html += f"<li>Dr. {doctor['FirstName']} {doctor['LastName']} - {doctor['Dept']}</li>"
            html += "</ul>"
        
        if not patients and not doctors:
            html += "<p>No results found.</p>"
        
        return html + '<br><a href="/">Dashboard</a>'
    except Exception as e:
        return f"Search error: {str(e)}"

if __name__ == '__main__':
    # Try installing triggers/routines at startup (idempotent). Errors will be printed.
    try:
        res = install_triggers('triggers dbml.sql')
        if res.get('errors'):
            print('Trigger installer completed with errors:')
            for err in res['errors']:
                print(' -', err)
        else:
            print('Trigger installer ran successfully. Statements executed:', len(res.get('executed', [])))
    except Exception as e:
        print('Error running trigger installer at startup:', e)

    app.run(debug=True)