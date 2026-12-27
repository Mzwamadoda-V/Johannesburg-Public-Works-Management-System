-- Reconstructed for an empty demonstration database. Region labels follow the student form.
CREATE TABLE regions (region_id INT PRIMARY KEY, region_name VARCHAR(100) NOT NULL);
INSERT INTO regions VALUES (1,'Soweto'),(2,'Sandton'),(3,'Johannesburg CBD'),(4,'Roodepoort');
CREATE TABLE citizen (
 citizen_id INT AUTO_INCREMENT PRIMARY KEY, citizen_name VARCHAR(150) NOT NULL,
 phoneNumber VARCHAR(40), region_id INT, reported_date DATETIME,
 FOREIGN KEY (region_id) REFERENCES regions(region_id)
);
CREATE TABLE issues (
 issue_id INT AUTO_INCREMENT PRIMARY KEY, issue_type VARCHAR(40), region_id INT,
 latitude DOUBLE, longitude DOUBLE, issue_condition VARCHAR(30), last_inspected DATE,
 FOREIGN KEY (region_id) REFERENCES regions(region_id)
);
CREATE TABLE maintenance_requests (
 request_id INT AUTO_INCREMENT PRIMARY KEY, issue_id INT, priority VARCHAR(20),
 status VARCHAR(30), citizen_id INT, description TEXT, date_reported DATETIME,
 FOREIGN KEY (issue_id) REFERENCES issues(issue_id),
 FOREIGN KEY (citizen_id) REFERENCES citizen(citizen_id)
);
CREATE TABLE technicians (
 tech_id INT AUTO_INCREMENT PRIMARY KEY, tech_name VARCHAR(120) UNIQUE NOT NULL,
 password_hash VARCHAR(255) NOT NULL, active BOOLEAN DEFAULT TRUE
);
