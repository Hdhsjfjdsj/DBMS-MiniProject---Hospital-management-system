CREATE DATABASE IF NOT EXISTS Hospital;

USE Hospital;

-- Stores information for all hospital employees.
-- Contains a recursive relationship for supervisors (SupervisorEID).
CREATE TABLE `employee` (
  `EID` int NOT NULL,
  `FirstName` varchar(50) NOT NULL,
  `LastName` varchar(50) NOT NULL,
  `Sex` char(1) DEFAULT NULL,
  `SupervisorEID` int DEFAULT NULL,
  PRIMARY KEY (`EID`),
  KEY `SupervisorEID` (`SupervisorEID`),
  CONSTRAINT `employee_ibfk_1` FOREIGN KEY (`SupervisorEID`) REFERENCES `employee` (`EID`),
  CONSTRAINT `employee_chk_1` CHECK ((`Sex` in ('M','F','O')))
);

-- Stores employees who are administrators (subtype of Employee).
CREATE TABLE `admin` (
  `EID` int NOT NULL,
  PRIMARY KEY (`EID`),
  CONSTRAINT `admin_ibfk_1` FOREIGN KEY (`EID`) REFERENCES `employee` (`EID`)
);

-- Stores primary information for all patients.
CREATE TABLE `patient` (
  `PID` int NOT NULL,
  `FirstName` varchar(50) NOT NULL,
  `LastName` varchar(50) NOT NULL,
  `DOB` date DEFAULT NULL,
  `Age` int DEFAULT NULL,
  PRIMARY KEY (`PID`)
);

-- Stores billing information associated with a patient.
CREATE TABLE `bill` (
  `BID` int NOT NULL,
  `Amount` decimal(10,2) NOT NULL,
  `BillDate` date DEFAULT NULL,
  `PID` int NOT NULL,
  PRIMARY KEY (`BID`),
  KEY `PID` (`PID`),
  CONSTRAINT `bill_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`)
);

-- Audit table to log changes made to bill amounts.
CREATE TABLE `billaudit` (
  `AuditID` int NOT NULL AUTO_INCREMENT,
  `BID` int NOT NULL,
  `ChangeDate` datetime DEFAULT CURRENT_TIMESTAMP,
  `OldAmount` decimal(10,2) DEFAULT NULL,
  `NewAmount` decimal(10,2) DEFAULT NULL,
  PRIMARY KEY (`AuditID`),
  KEY `BID` (`BID`),
  CONSTRAINT `billaudit_ibfk_1` FOREIGN KEY (`BID`) REFERENCES `bill` (`BID`)
);

-- Stores dependent information for patients (e.g., family members).
CREATE TABLE `dependent` (
  `PID` int NOT NULL,
  `DependentName` varchar(100) NOT NULL,
  `Relationship` varchar(30) DEFAULT NULL,
  `DOB` date DEFAULT NULL,
  PRIMARY KEY (`PID`,`DependentName`),
  CONSTRAINT `dependent_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`) ON DELETE CASCADE
);

-- Stores employees who are doctors (subtype of Employee), with department and qualifications.
CREATE TABLE `doctor` (
  `EID` int NOT NULL,
  `Dept` varchar(50) DEFAULT NULL,
  `Qualification` varchar(100) NOT NULL,
  PRIMARY KEY (`EID`),
  CONSTRAINT `doctor_ibfk_1` FOREIGN KEY (`EID`) REFERENCES `employee` (`EID`)
);

-- Stores phone numbers for employees (a multi-valued attribute).
CREATE TABLE `employee_phone` (
  `EID` int NOT NULL,
  `PhNo` varchar(15) NOT NULL,
  PRIMARY KEY (`EID`,`PhNo`),
  CONSTRAINT `employee_phone_ibfk_1` FOREIGN KEY (`EID`) REFERENCES `employee` (`EID`) ON DELETE CASCADE
);

-- Stores details about available medicines.
CREATE TABLE `medicine` (
  `MedID` int NOT NULL,
  `MedName` varchar(100) NOT NULL,
  `ExpiryDate` date DEFAULT NULL,
  PRIMARY KEY (`MedID`),
  UNIQUE KEY `MedName` (`MedName`)
);

-- Stores employees who are nurses (subtype of Employee).
CREATE TABLE `nurse` (
  `EID` int NOT NULL,
  PRIMARY KEY (`EID`),
  CONSTRAINT `nurse_ibfk_1` FOREIGN KEY (`EID`) REFERENCES `employee` (`EID`)
);

-- Stores phone numbers for patients (a multi-valued attribute).
-- Note: A duplicate foreign key from the dump file was removed.
CREATE TABLE `patient_phone` (
  `PID` int NOT NULL,
  `PhNo` varchar(15) NOT NULL,
  PRIMARY KEY (`PID`,`PhNo`),
  CONSTRAINT `patient_phone_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`) ON DELETE CASCADE
);

-- Audit table to log changes to patient names.
CREATE TABLE `patientaudit` (
  `AuditID` int NOT NULL AUTO_INCREMENT,
  `PID` int NOT NULL,
  `ChangeDate` datetime DEFAULT CURRENT_TIMESTAMP,
  `OldFirstName` varchar(100) DEFAULT NULL,
  `OldLastName` varchar(100) DEFAULT NULL,
  `NewFirstName` varchar(100) DEFAULT NULL,
  `NewLastName` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`AuditID`),
  KEY `PID` (`PID`),
  CONSTRAINT `patientaudit_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`)
);

-- Manages the many-to-many relationship between patients and doctors.
CREATE TABLE `patientdoctor` (
  `PID` int NOT NULL,
  `EID` int NOT NULL,
  PRIMARY KEY (`PID`,`EID`),
  KEY `EID` (`EID`),
  CONSTRAINT `patientdoctor_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`) ON DELETE CASCADE,
  CONSTRAINT `patientdoctor_ibfk_2` FOREIGN KEY (`EID`) REFERENCES `doctor` (`EID`)
);

-- Manages the ternary relationship between doctors, patients, and medicines.
CREATE TABLE `prescription` (
  `EID` int NOT NULL,
  `PID` int NOT NULL,
  `MedID` int NOT NULL,
  `PrescriptionDate` date NOT NULL,
  `Dosage` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`EID`,`PID`,`MedID`,`PrescriptionDate`),
  KEY `PID` (`PID`),
  KEY `MedID` (`MedID`),
  CONSTRAINT `prescription_ibfk_1` FOREIGN KEY (`EID`) REFERENCES `doctor` (`EID`),
  CONSTRAINT `prescription_ibfk_2` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`),
  CONSTRAINT `prescription_ibfk_3` FOREIGN KEY (`MedID`) REFERENCES `medicine` (`MedID`)
);

-- Stores patient medical records, maintained by an admin employee.
CREATE TABLE `records` (
  `RecordNo` int NOT NULL,
  `Type` varchar(100) DEFAULT NULL,
  `PID` int DEFAULT NULL,
  `MaintainedBy_EID` int DEFAULT NULL,
  `RecordDate` date DEFAULT NULL,
  PRIMARY KEY (`RecordNo`),
  KEY `PID` (`PID`),
  KEY `MaintainedBy_EID` (`MaintainedBy_EID`),
  CONSTRAINT `records_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`),
  CONSTRAINT `records_ibfk_2` FOREIGN KEY (`MaintainedBy_EID`) REFERENCES `admin` (`EID`)
);

-- Stores details about hospital rooms (type, capacity).
CREATE TABLE `room` (
  `R_No` int NOT NULL,
  `Type` varchar(50) DEFAULT NULL,
  `Capacity` int DEFAULT NULL,
  PRIMARY KEY (`R_No`)
);

-- Assigns patients to rooms (a many-to-many relationship).
CREATE TABLE `roomassignment` (
  `R_No` int NOT NULL,
  `PID` int NOT NULL,
  `AssignedDate` date DEFAULT NULL,
  PRIMARY KEY (`R_No`,`PID`),
  KEY `PID` (`PID`),
  CONSTRAINT `roomassignment_ibfk_1` FOREIGN KEY (`R_No`) REFERENCES `room` (`R_No`),
  CONSTRAINT `roomassignment_ibfk_2` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`)
);

-- Stores medical test results for patients.
CREATE TABLE `test` (
  `TestID` int NOT NULL,
  `Type` varchar(100) DEFAULT NULL,
  `Result` text,
  `PID` int DEFAULT NULL,
  PRIMARY KEY (`TestID`),
  KEY `PID` (`PID`),
  CONSTRAINT `test_ibfk_1` FOREIGN KEY (`PID`) REFERENCES `patient` (`PID`)
);