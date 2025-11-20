-- ===== TRIGGERS ===== --

-- Audit trigger: records changes in Patient's FirstName and LastName on update
DELIMITER $$
CREATE TRIGGER audit_patient_update
AFTER UPDATE ON Patient
FOR EACH ROW
BEGIN
    INSERT INTO PatientAudit(PID, ChangeDate, OldFirstName, OldLastName, NewFirstName, NewLastName)
    VALUES (OLD.PID, NOW(), OLD.FirstName, OLD.LastName, NEW.FirstName, NEW.LastName);
END$$
DELIMITER ;

-- Cascade delete related records when a Patient is deleted
DELIMITER $$
CREATE TRIGGER patient_delete_cascade
AFTER DELETE ON Patient
FOR EACH ROW
BEGIN
    DELETE FROM Bill WHERE PID = OLD.PID;
    DELETE FROM Test WHERE PID = OLD.PID;
    DELETE FROM Records WHERE PID = OLD.PID;
END$$
DELIMITER ;

-- Prevent inserting RoomAssignment beyond room capacity
DELIMITER $$

CREATE TRIGGER check_room_capacity
BEFORE INSERT ON RoomAssignment
FOR EACH ROW
BEGIN
    DECLARE curr_count INT;
    DECLARE room_cap INT;

    SELECT COUNT(*) INTO curr_count FROM RoomAssignment WHERE R_No = NEW.R_No;
    SELECT Capacity INTO room_cap FROM Room WHERE R_No = NEW.R_No;

    IF curr_count >= room_cap THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Room Capacity Exceeded';
    END IF;
END $$

DELIMITER ;


-- Track updates specifically on the Bill amount field
DELIMITER $$
CREATE TRIGGER track_bill_update
AFTER UPDATE ON Bill
FOR EACH ROW
BEGIN
    IF OLD.Amount <> NEW.Amount THEN
        INSERT INTO BillAudit(BID, ChangeDate, OldAmount, NewAmount)
        VALUES (OLD.BID, NOW(), OLD.Amount, NEW.Amount);
    END IF;
END$$
DELIMITER ;

-- Prevent inserting Prescription if medicine is expired
DELIMITER $$
CREATE TRIGGER check_expired_medicine
BEFORE INSERT ON Prescription
FOR EACH ROW
BEGIN
    DECLARE med_exp DATE;
    SELECT ExpiryDate INTO med_exp FROM Medicine WHERE MedID = NEW.MedID;
    IF med_exp < CURDATE() THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Expired medicine prescribed';
    END IF;
END$$
DELIMITER ;

-- Automatically assign the least-busy Admin to new Records
DELIMITER $$
CREATE TRIGGER auto_assign_admin
BEFORE INSERT ON Records
FOR EACH ROW
BEGIN
    DECLARE receptionist INT;
    SELECT EID INTO receptionist
    FROM Admin
    ORDER BY (SELECT COUNT(*) FROM Records WHERE MaintainedBy_EID = Admin.EID) ASC
    LIMIT 1;
    SET NEW.MaintainedBy_EID = receptionist;
END$$
DELIMITER ;


-- ===== FUNCTIONS ===== --

-- Calculate age from Date of Birth for Patient
DELIMITER $$
CREATE FUNCTION calc_age(dob DATE) RETURNS INT DETERMINISTIC
BEGIN
    RETURN TIMESTAMPDIFF(YEAR, dob, CURDATE());
END$$
DELIMITER ;

-- Format billing amount with currency symbol and two decimals
DELIMITER $$

CREATE FUNCTION format_bill_amt(amount DECIMAL(10,2)) RETURNS VARCHAR(15)
DETERMINISTIC
BEGIN
    RETURN LPAD(CONCAT('₹', FORMAT(amount, 2)), 10, ' ');
END$$

DELIMITER ;

-- Get full patient name by concatenating FirstName and LastName
DELIMITER $$
CREATE FUNCTION patient_full_name(pid INT) RETURNS VARCHAR(200)
DETERMINISTIC
BEGIN
    DECLARE full_name VARCHAR(200);
    SELECT CONCAT(FirstName, ' ', LastName) INTO full_name
    FROM Patient 
    WHERE PID = pid
    LIMIT 1;
    RETURN full_name;
END$$
DELIMITER ;

-- Get direct supervisor's name for an employee, else 'None'
DELIMITER $$

CREATE FUNCTION supervisor_name(eid INT) 
RETURNS VARCHAR(100)
DETERMINISTIC
BEGIN
    DECLARE sup_id INT;
    DECLARE sup_name VARCHAR(100);

    SELECT SupervisorEID INTO sup_id FROM Employee WHERE EID = eid LIMIT 1;

    IF sup_id IS NOT NULL THEN
        SELECT CONCAT(FirstName, ' ', LastName) INTO sup_name 
        FROM Employee 
        WHERE EID = sup_id 
        LIMIT 1;

        RETURN sup_name;
    ELSE
        RETURN 'None';
    END IF;
END$$

DELIMITER ;


-- ===== PROCEDURES ===== --

-- Generates a detailed summary report for a patient
DELIMITER $$
CREATE PROCEDURE patient_summary(pid INT)
BEGIN
    SELECT 
        p.FirstName, p.LastName, p.DOB, p.Age,
        b.BillDate, b.Amount,
        r.Type AS RecordType, r.RecordDate,
        t.Type AS TestType, t.Result
    FROM Patient p
    LEFT JOIN Bill b ON p.PID = b.PID
    LEFT JOIN Records r ON p.PID = r.PID
    LEFT JOIN Test t ON p.PID = t.PID
    WHERE p.PID = pid;
END$$
DELIMITER ;

-- Summarizes monthly revenue from all bills for given month and year
DELIMITER $$
CREATE PROCEDURE monthly_revenue_report(in_month INT, in_year INT)
BEGIN
    SELECT SUM(Amount) AS TotalRevenue
    FROM Bill
    WHERE MONTH(BillDate) = in_month AND YEAR(BillDate) = in_year;
END$$
DELIMITER ;

-- Provides discharge summary report for a patient
DELIMITER $$
CREATE PROCEDURE discharge_summary(pid INT)
BEGIN
    SELECT p.FirstName, p.LastName, p.DOB, r.Type AS RecordType, r.RecordDate, b.Amount, b.BillDate
    FROM Patient p
    LEFT JOIN Records r ON p.PID = r.PID
    LEFT JOIN Bill b ON p.PID = b.PID
    WHERE p.PID = pid AND r.Type = 'Discharge';
END$$
DELIMITER ;

-- Retrieves a patient's complete prescription history in descending order by date
DELIMITER $$
CREATE PROCEDURE patient_prescription_history(pid INT)
BEGIN
    SELECT pr.PrescriptionDate, m.MedName, pr.Dosage
    FROM Prescription pr
    JOIN Medicine m ON pr.MedID = m.MedID
    WHERE pr.PID = pid
    ORDER BY pr.PrescriptionDate DESC;
END$$
DELIMITER ;

-- Assigns a doctor to a new patient automatically based on lowest workload in given department
DELIMITER $$
CREATE PROCEDURE assign_doctor(new_pid INT, dept_name VARCHAR(50))
BEGIN
    DECLARE selected_eid INT;
    SELECT d.EID INTO selected_eid
    FROM Doctor d
    WHERE d.Dept = dept_name
    ORDER BY (SELECT COUNT(*) FROM Prescription WHERE EID = d.EID) ASC
    LIMIT 1;
    INSERT INTO PatientDoctor(PID, EID) VALUES (new_pid, selected_eid);
END$$
DELIMITER ;


-- retrive employee full name
DELIMITER $$
CREATE FUNCTION get_employee_full_name(eid INT) 
RETURNS VARCHAR(100)
DETERMINISTIC
BEGIN
    DECLARE full_name VARCHAR(100);
    SELECT CONCAT(FirstName, ' ', LastName) INTO full_name
    FROM Employee 
    WHERE EID = eid
    LIMIT 1;
    RETURN full_name;
END$$
DELIMITER ;

-- medicine name
DELIMITER $$
CREATE FUNCTION get_medicine_name(p_med_id INT)
RETURNS VARCHAR(100)
DETERMINISTIC
BEGIN
    DECLARE v_med_name VARCHAR(100);
    
    SELECT MedName INTO v_med_name
    FROM Medicine
    WHERE MedID = p_med_id
    LIMIT 1; -- Ensures only one row is returned
    
    RETURN v_med_name;
END$$

DELIMITER ;

-- patient currently admitted or not
DELIMITER $$
CREATE FUNCTION is_patient_admitted(p_pid INT)
RETURNS VARCHAR(15)
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE v_count INT;
    
    SELECT COUNT(*) INTO v_count
    FROM RoomAssignment
    WHERE PID = p_pid;
    
    IF v_count > 0 THEN
        RETURN 'Admitted'; 
    ELSE
        RETURN 'Not Admitted'; 
    END IF;
END$$

DELIMITER ;

-- discharge patient

DELIMITER $$

CREATE PROCEDURE sp_DischargePatient(IN p_pid INT)
BEGIN
    DECLARE v_admin_eid INT;

    -- Find an admin to sign the record (uses LIMIT 1)
    SELECT EID INTO v_admin_eid 
    FROM Admin 
    LIMIT 1;

    -- Start transaction
    START TRANSACTION;

    -- 1. Remove patient from room
    DELETE FROM RoomAssignment 
    WHERE PID = p_pid;
    
    -- 2. Create a discharge record
    INSERT INTO Records (RecordNo, Type, PID, MaintainedBy_EID, RecordDate)
    VALUES (
        (SELECT IFNULL(MAX(RecordNo), 0) + 1 FROM Records r), -- Get next RecordNo
        'Discharge', 
        p_pid, 
        v_admin_eid, 
        CURDATE()
    );

    -- Commit all changes
    COMMIT;
END$$

DELIMITER ;

-- prevent assigning patient to more than one room
DELIMITER $$

CREATE TRIGGER tr_Patient_One_Room_Only
BEFORE INSERT ON RoomAssignment
FOR EACH ROW
BEGIN
    DECLARE v_room_count INT;

    SELECT COUNT(*) INTO v_room_count
    FROM RoomAssignment
    WHERE PID = NEW.PID;
    
    IF v_room_count > 0 THEN
        SIGNAL SQLSTATE '45000' 
        SET MESSAGE_TEXT = 'Patient is already assigned to a room.';
    END IF;
END$$

DELIMITER ;


-- doctor current patient count
DELIMITER $$

CREATE FUNCTION get_doctor_patient_count(p_eid INT)
RETURNS INT
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE v_patient_count INT;
    
    SELECT COUNT(DISTINCT PID) INTO v_patient_count
    FROM PatientDoctor
    WHERE EID = p_eid;
    
    RETURN v_patient_count;
END$$

DELIMITER ;

-- new prescription
DELIMITER $$

CREATE PROCEDURE sp_AddPrescription(
    IN p_eid INT,
    IN p_pid INT,
    IN p_med_id INT,
    IN p_date DATE,
    IN p_dosage VARCHAR(100)
)
BEGIN
    DECLARE v_med_exp DATE;
    
    -- Check for expired medicine
    SELECT ExpiryDate INTO v_med_exp 
    FROM Medicine 
    WHERE MedID = p_med_id
    LIMIT 1;

    IF v_med_exp < CURDATE() THEN
        SIGNAL SQLSTATE '45000' 
        SET MESSAGE_TEXT = 'Cannot prescribe medicine. This item is expired.';
    ELSE
        -- No errors, proceed with insertion
        INSERT INTO Prescription (EID, PID, MedID, PrescriptionDate, Dosage)
        VALUES (p_eid, p_pid, p_med_id, p_date, p_dosage);
    END IF;
END$$

DELIMITER ;


-- patient billing summary
DELIMITER $$

CREATE PROCEDURE sp_GetPatientBillSummary(IN p_pid INT)
BEGIN
    -- Select scalar values first (name and total)
    SELECT 
        patient_full_name(p_pid) AS PatientName,
        get_patient_total_bill(p_pid) AS TotalDue;
        
    -- Select itemized list of all bills
    SELECT 
        BID,
        BillDate,
        Amount
    FROM Bill
    WHERE PID = p_pid
    ORDER BY BillDate DESC;
END$$

DELIMITER ;

-- patient bill
DELIMITER $$

CREATE FUNCTION get_patient_total_bill(pid INT)
RETURNS DECIMAL(10,2)
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE total DECIMAL(10,2);
    SELECT SUM(Amount) INTO total
    FROM Bill
    WHERE PID = pid;
    RETURN IFNULL(total, 0.00);
END$$

DELIMITER ;



-- prevent employee self supervision
DELIMITER $$

CREATE TRIGGER tr_Prevent_Employee_Self_Supervision_Insert
BEFORE INSERT ON Employee
FOR EACH ROW
BEGIN
    IF NEW.EID = NEW.SupervisorEID THEN
        SIGNAL SQLSTATE '45000' 
        SET MESSAGE_TEXT = 'Employee cannot be their own supervisor.';
    END IF;
END$$

DELIMITER ;